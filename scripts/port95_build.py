#!/usr/bin/env python3
"""Reproducible offline recipe: donor One UI 9.5 system (ext4) + pipa integration overlay/props,
packed with the baseline's unmodified pipa vendor/odm into a sparse super image.

Only trusted host tools touch images (e2fsprogs, android-tools); nothing is mounted or executed
from the ROM. Inputs are copied, never modified. Every output is read back before it is reported."""
import hashlib
import json
import re
import os
import shutil
import struct
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sparselp  # noqa: E402

SYSTEM_FILE = "u:object_r:system_file:s0"  # /system(/.*)? catch-all in the donor plat_file_contexts
SHELL_GID = 2000                           # AID_SHELL, as the baseline ships /system/bin entries
SELINUX_MODES = ("permissive", "enforcing")
PRODUCT_SEPOLICY = "/system/product/etc/selinux/product_sepolicy.cil"
PLAT_FILE_CONTEXTS = "/system/etc/selinux/plat_file_contexts"
ION_CONTEXT_LINE = "/dev/ion\t\tu:object_r:ion_device:s0"
DEFAULT_ENFORCING_CIL = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "inventory", "port95", "sepolicy", "port95_fixes.cil",
)


def resolve_selinux_mode(mode=None):
    val = os.environ.get("SELINUX_MODE", "permissive") if mode is None else mode
    if val not in SELINUX_MODES:
        raise ValueError(f"unsupported SELINUX_MODE {val!r}; expected one of {SELINUX_MODES}")
    return val


def run(*cmd, ok=(0,), **kw):
    r = subprocess.run(cmd, capture_output=True, text=True, **kw)
    if r.returncode not in ok:
        raise RuntimeError(f"{cmd[0]} exit {r.returncode}: {r.stderr.strip()[-500:]}")
    return r.stdout


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(8 << 20):
            h.update(chunk)
    return h.hexdigest()


def overlay_files(overlay):
    for root, _dirs, files in os.walk(overlay):
        for name in sorted(files):
            full = os.path.join(root, name)
            if os.path.islink(full) or not os.path.isfile(full):
                raise ValueError(f"overlay may only hold regular files: {full}")
            yield full, "/" + os.path.relpath(full, overlay)


def debugfs_write(img, commands):
    out = run("debugfs", "-w", "-f", "-", img, input="".join(c + "\n" for c in commands))
    return out


def xattr_blocks(img, paths):
    """External xattr blocks (File ACL) whose inode loses its last link during rm: debugfs rm frees
    an inode's data but not this block, while hardlinked inodes with remaining links must keep it."""
    stats = run("debugfs", "-R", "stats", img)
    bs = int(re.search(r"Block size:\s+(\d+)", stats).group(1))
    removed_links, inode_info = {}, {}
    for p in dict.fromkeys(paths):
        stat = run("debugfs", "-R", f'stat "{p}"', img)
        if "Inode:" not in stat:
            continue
        acl = re.search(r"File ACL: (\d+)", stat)
        if not acl or acl.group(1) == "0":
            continue
        ino = int(re.search(r"Inode:\s+(\d+)", stat).group(1))
        links = int(re.search(r"Links:\s+(\d+)", stat).group(1))
        is_dir = "Type: directory" in stat
        removed_links[ino] = removed_links.get(ino, 0) + 1
        inode_info[ino] = (1 if is_dir and links <= 2 else links, int(acl.group(1)), p)
    blocks = []
    for ino, (links, blk, p) in inode_info.items():
        if removed_links[ino] < links:
            continue  # another hard link still references this inode
        with open(img, "rb") as f:
            f.seek(blk * bs)
            magic, refs = struct.unpack("<II", f.read(8))
        if magic != 0xEA020000 or refs != 1:  # shortcut: a shared block needs its refcount lowered instead; add if one shows up
            raise RuntimeError(f"{p}: xattr block {blk} is shared or invalid (magic {magic:#x}, refs {refs})")
        blocks.append(blk)
    return blocks


def free_blocks(img, blocks):
    """freeb clears only the bitmap, so the group and superblock free counts are raised to match."""
    if not blocks:
        return
    stats = run("debugfs", "-R", "stats", img)
    per = int(re.search(r"Blocks per group:\s+(\d+)", stats).group(1))
    first = int(re.search(r"First block:\s+(\d+)", stats).group(1))
    free = {int(g): int(n) for g, n in re.findall(r"Group\s+(\d+):[^\n]*\n\s+(\d+) free blocks", stats)}
    groups = [(b - first) // per for b in blocks]
    cmds = [f"freeb {b}" for b in blocks]
    cmds += [f"set_bg {g} free_blocks_count {free[g] + groups.count(g)}" for g in sorted(set(groups))]
    total = int(re.search(r"Free blocks:\s+(\d+)", stats).group(1))
    debugfs_write(img, cmds + [f"set_super_value free_blocks_count {total + len(blocks)}"])


def append_texts(props, appends, rewrites=None):
    """[(dest, text, {old line: new line})]: whole lines replaced in place, then text appended; props become a block
    at the end of /system/build.prop."""
    out = {}
    if props:
        out["/system/build.prop"] = "\n# port95: pipa integration carried over from the One UI 8 baseline\n" \
            + "".join(f"{k}={v}\n" for k, v in props.items())
    for dest, src in (appends or {}).items():
        with open(src) as f:
            out[dest] = out.get(dest, "") + f.read()
    rewrites = rewrites or {}
    return [(d, out.get(d, ""), rewrites.get(d, {})) for d in list(out) + [d for d in rewrites if d not in out]]


def rewrite_lines(text, lines, dest):
    got = text.split("\n")
    for old, new in lines.items():
        if old not in got:
            raise ValueError(f"cannot rewrite {dest}: no line {old!r}")
        got = [new if line == old else line for line in got]
    return "\n".join(got)


def append_cmds(img, dest, text, local, lines=None):
    """Rewrite dest as original (lines replaced) + text, keeping its mode, owner and SELinux label."""
    run("debugfs", "-R", f'dump -p "{dest}" "{local}"', img)
    label = local + ".label"
    run("debugfs", "-R", f'ea_get -f "{label}" "{dest}" security.selinux', img)
    stat = run("debugfs", "-R", f'stat "{dest}"', img)
    uid, gid = re.search(r"User:\s+(\d+)\s+Group:\s+(\d+)", stat).groups()
    if not os.path.exists(local) or not os.path.exists(label) or os.path.getsize(label) == 0:
        raise RuntimeError(f"cannot read {dest} or its SELinux label from the image; refusing to relabel blindly")
    mode = os.stat(local).st_mode & 0o7777
    with open(local, newline="") as f:
        body = rewrite_lines(f.read(), lines or {}, dest)
    with open(local, "w", newline="") as f:
        f.write(body + text)
    d, b = os.path.dirname(dest), os.path.basename(dest)
    return [f'rm "{dest}"', f'cd "{d}"', f'write "{local}" "{b}"',
            f'set_inode_field "{dest}" mode 0{0o100000 | mode:o}', f'set_inode_field "{dest}" uid {uid}',
            f'set_inode_field "{dest}" gid {gid}', f'ea_set -f "{label}" "{dest}" security.selinux']


def existing_meta(img, dest, tmp, tag):
    """(mode, uid, gid, label_file, label) of dest in the image, or None if it does not exist."""
    stat = run("debugfs", "-R", f'stat "{dest}"', img)
    if "Inode:" not in stat:
        return None
    label = os.path.join(tmp, f"{tag}.label")
    run("debugfs", "-R", f'ea_get -f "{label}" "{dest}" security.selinux', img)
    if not os.path.exists(label) or os.path.getsize(label) == 0:
        raise RuntimeError(f"cannot read the SELinux label of {dest}; refusing to relabel blindly")
    mode = int(re.search(r"Mode:\s+(\d+)", stat).group(1), 8)
    uid, gid = (int(x) for x in re.search(r"User:\s+(\d+)\s+Group:\s+(\d+)", stat).groups())
    with open(label, "rb") as f:
        return mode, uid, gid, label, f.read().rstrip(b"\0").decode()


def plan_overlay(img, overlay, tmp, new_dirs=(), remove=()):
    """[(src, dest, mode, uid, gid, label_file, label)]: a file the image already has keeps its own mode, owner and
    label (e.g. cgroups.json is cgroup_desc_file); a new one is system_file, root-owned, shell group if executable."""
    label = os.path.join(tmp, "label")
    with open(label, "wb") as f:
        f.write(SYSTEM_FILE.encode() + b"\0")
    kinds = {}
    for r in remove:
        stat = run("debugfs", "-R", f'stat "{r}"', img)
        kinds[r] = "rmdir" if "Type: directory" in stat else "rm"
        if "Type: regular" not in stat and kinds[r] == "rm":
            raise ValueError(f"cannot remove missing {r} (only regular files and directories emptied first are removed)")
    for d in new_dirs:
        if "Inode:" in run("debugfs", "-R", f'stat "{d}"', img):
            raise ValueError(f"new dir already exists: {d}")
    plan = []
    for i, (src, dest) in enumerate(overlay_files(overlay)):
        old = existing_meta(img, dest, tmp, f"old{i}")
        if old:
            plan.append((src, dest, *old))
        else:
            mode = os.stat(src).st_mode & 0o7777
            plan.append((src, dest, mode, 0, SHELL_GID if mode & 0o111 else 0, label, SYSTEM_FILE))
    return plan, label, kinds


def apply_overlay(img, overlay, props, tmp, appends=None, new_dirs=(), remove=(), rewrites=None):
    plan, label, kinds = plan_overlay(img, overlay, tmp, new_dirs, remove)
    cmds = [f'{kinds[r]} "{r}"' for r in remove]  # a directory is listed after its files; rmdir needs it empty
    for d in new_dirs:  # parents first, as listed
        cmds += [f'mkdir "{d}"', f'set_inode_field "{d}" mode 040755', f'set_inode_field "{d}" uid 0',
                 f'set_inode_field "{d}" gid 0', f'ea_set -f "{label}" "{d}" security.selinux']
    for src, dest, mode, uid, gid, lab, _l in plan:
        cmds += [f'rm "{dest}"', f'cd "{os.path.dirname(dest)}"',
                 f'write "{src}" "{os.path.basename(dest)}"',
                 f'set_inode_field "{dest}" mode 0{0o100000 | mode:o}',
                 f'set_inode_field "{dest}" uid {uid}',
                 f'set_inode_field "{dest}" gid {gid}',
                 f'ea_set -f "{lab}" "{dest}" security.selinux']
    texts = append_texts(props, appends, rewrites)
    for i, (dest, text, lines) in enumerate(texts):
        cmds += append_cmds(img, dest, text, os.path.join(tmp, f"append{i}"), lines)
    leaked = xattr_blocks(img, [*remove, *(dest for _s, dest, *_m in plan), *(dest for dest, _t, _l in texts)])
    debugfs_write(img, cmds)
    free_blocks(img, leaked)
    return plan


def verify_overlay(img, overlay, props, tmp, appends=None, plan=(), new_dirs=(), remove=(), rewrites=None):
    """debugfs exits 0 even if a command failed, so every write is read back and compared."""
    for r in remove:
        if "Inode:" in run("debugfs", "-R", f'stat "{r}"', img):
            raise RuntimeError(f"remove readback failed: {r} still exists")
    for d in new_dirs:
        stat = run("debugfs", "-R", f'stat "{d}"', img)
        if ("Type: directory" not in stat or "Mode:  0755" not in stat or f'"{SYSTEM_FILE}\\000"' not in stat
                or not re.search(r"User:\s+0\s+Group:\s+0\s", stat)):
            raise RuntimeError(f"new dir readback failed for {d}")
    for i, (src, dest, mode, uid, gid, _lab, label) in enumerate(plan):
        got = os.path.join(tmp, f"readback{i}")
        run("debugfs", "-R", f'dump "{dest}" "{got}"', img)
        stat = run("debugfs", "-R", f'stat "{dest}"', img)
        if (not os.path.exists(got) or sha256(got) != sha256(src) or f'"{label}\\000"' not in stat
                or f"Mode:  {mode:04o}" not in stat
                or not re.search(rf"User:\s+{uid}\s+Group:\s+{gid}\s", stat)):
            raise RuntimeError(f"overlay readback failed for {dest}")
    for i, (dest, text, lines) in enumerate(append_texts(props, appends, rewrites)):
        got = os.path.join(tmp, f"append-readback{i}")
        run("debugfs", "-R", f'dump "{dest}" "{got}"', img)
        with open(got, newline="") as f:
            body = f.read()
        if not body.endswith(text) or any(old in body.split("\n") or new not in body.split("\n")
                                          for old, new in lines.items()):
            raise RuntimeError(f"append readback failed for {dest}")


def _dump_text(img, dest, out_path):
    run("debugfs", "-R", f'dump "{dest}" "{out_path}"', img)
    with open(out_path) as f:
        return f.read()


def _prepare_enforcing_appends(img, appends, tmp, enforcing_cil):
    cil = enforcing_cil or DEFAULT_ENFORCING_CIL
    with open(cil) as f:
        if "(typepermissive" in f.read():
            raise ValueError(f"enforcing CIL must not contain typepermissive: {cil}")
    out = dict(appends or {})
    out[PRODUCT_SEPOLICY] = cil
    if not existing_meta(img, PLAT_FILE_CONTEXTS, tmp, "fc"):
        raise RuntimeError(f"enforcing mode requires {PLAT_FILE_CONTEXTS}")
    if PLAT_FILE_CONTEXTS not in out:
        fc_body = _dump_text(img, PLAT_FILE_CONTEXTS, os.path.join(tmp, "plat_fc.orig"))
        if not re.search(r"^/dev/ion\s+u:object_r:ion_device:s0\b", fc_body, re.M):
            ion_append = os.path.join(tmp, "plat_fc.ion")
            with open(ion_append, "w") as f:
                f.write(("" if fc_body.endswith("\n") else "\n") + ION_CONTEXT_LINE + "\n")
            out[PLAT_FILE_CONTEXTS] = ion_append
    return out


def _verify_enforcing_image(img, tmp):
    if "(typepermissive" in _dump_text(img, PRODUCT_SEPOLICY, os.path.join(tmp, "cil.rb")):
        raise RuntimeError(f"enforcing image still contains typepermissive in {PRODUCT_SEPOLICY}")
    fc_body = _dump_text(img, PLAT_FILE_CONTEXTS, os.path.join(tmp, "fc.rb"))
    if not re.search(r"^/dev/ion\s+u:object_r:ion_device:s0\b", fc_body, re.M):
        raise RuntimeError(f"enforcing image missing /dev/ion ion_device entry in {PLAT_FILE_CONTEXTS}")


def build(donor_system, vendor, odm, overlay, props, workdir, out_super, super_size, group, appends=None,
          new_dirs=(), remove=(), rewrites=None, selinux_mode="permissive", enforcing_cil=None,
          boot_img=None, out_boot=None):
    selinux_mode = resolve_selinux_mode(selinux_mode)
    os.makedirs(workdir, exist_ok=True)
    system = os.path.join(workdir, "system_a.img")
    shutil.copyfile(donor_system, system)
    run("e2fsck", "-fy", system, ok=(0, 1))  # resize2fs refuses an unchecked filesystem
    extra = sum(os.path.getsize(s) for s, _ in overlay_files(overlay)) + (64 << 20)
    new_size = -(-(os.path.getsize(system) + extra) // 4096) * 4096
    run("resize2fs", system, f"{new_size // 1024}K")  # growing adds block groups, hence free inodes
    with tempfile.TemporaryDirectory(dir=workdir) as tmp:
        active_appends = _prepare_enforcing_appends(system, appends, tmp, enforcing_cil) if selinux_mode == "enforcing" else appends
        plan = apply_overlay(system, overlay, props, tmp, active_appends, new_dirs, remove, rewrites)
        verify_overlay(system, overlay, props, tmp, active_appends, plan, new_dirs, remove, rewrites)
        if selinux_mode == "enforcing":
            _verify_enforcing_image(system, tmp)
    run("e2fsck", "-fn", system)  # read-only check; non-zero exit raises
    boot_meta = None
    if boot_img is not None:
        import repack_boot_selinux  # noqa: E402
        boot_meta = repack_boot_selinux.repack_boot(boot_img, out_boot or os.path.join(workdir, "boot_a.img"), selinux_mode=selinux_mode)
    parts = {"system_a": system, "vendor_a": vendor, "odm_a": odm}
    if out_super is None:  # partition image only: no LP metadata is produced
        res = {"partitions": {"system_a": {"image": system, "size": os.path.getsize(system), "sha256": sha256(system)}},
               "props": props, "appends": sorted(active_appends or {}), "overlay": [d for _, d in overlay_files(overlay)],
               "new_dirs": list(new_dirs), "removed": list(remove), "rewrites": rewrites or {}, "verified": {"e2fsck": "clean", "overlay_readback": "match"}}
        if boot_meta is not None:
            res["boot"] = boot_meta
        return res
    args = ["lpmake", "--metadata-size", "65536", "--metadata-slots", "3", "--super-name", "super",
            "--device", f"super:{super_size}", "--group", f"{group}_a:{super_size}",
            "--group", f"{group}_b:{super_size}", "--virtual-ab", "--sparse", "--output", out_super]
    for name, img in parts.items():
        args += ["--partition", f"{name}:readonly:{os.path.getsize(img)}:{group}_a", "--image", f"{name}={img}"]
    for name in parts:
        args += ["--partition", f"{name[:-2]}_b:readonly:0:{group}_b"]
    run(*args)
    with open(out_super, "rb") as f:
        layout = sparselp.lp_layout(sparselp.raw_prefix(f, 1 << 20))
    with open(out_super, "rb") as f:
        got = sparselp.hash_partitions(f, layout, list(parts))
    want = {n: sha256(p) for n, p in parts.items()}
    if got != want:
        raise RuntimeError(f"super round-trip mismatch: {got} != {want}")
    res = {"partitions": {n: {"image": p, "size": os.path.getsize(p), "sha256": want[n]} for n, p in parts.items()},
           "super": {"path": out_super, "size": os.path.getsize(out_super), "sha256": sha256(out_super),
                     "device_size": super_size, "layout": layout},
           "props": props, "appends": sorted(active_appends or {}), "overlay": [d for _, d in overlay_files(overlay)],
           "new_dirs": list(new_dirs), "removed": list(remove), "rewrites": rewrites or {}, "verified": {"e2fsck": "clean", "overlay_readback": "match", "super_roundtrip": "match"}}
    if boot_meta is not None:
        res["boot"] = boot_meta
    return res


def main(argv=None):
    cfg_path, out_json = argv if argv is not None else sys.argv[1:]
    with open(cfg_path) as f:
        cfg = json.load(f)
    mode = resolve_selinux_mode(cfg.pop("selinux_mode", None))
    manifest = build(**cfg, selinux_mode=mode)
    with open(out_json, "w") as f:
        json.dump(manifest, f, indent=2, sort_keys=True)
    print(json.dumps(manifest["verified"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
