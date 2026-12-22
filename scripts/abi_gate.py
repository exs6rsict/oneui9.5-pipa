#!/usr/bin/env python3
"""Offline ABI gate for a system_a image: resolve the effective ro.zygote and ABI lists with the init
property load order, then check the transitive DT_NEEDED closure of every zygote public library for
each active ABI against /system libs and the active APEX payloads. Exit 0 = GREEN, 1 = RED.

Spec: reports/port95/a24-boot-failure-qa.md section 4. Nothing is mounted; EROFS is read with
dump.erofs, ext4 APEX payloads with debugfs."""
import argparse
from collections import namedtuple
import hashlib
import io
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fsmeta import debugfs  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
ABI_DIR = {"arm": "lib", "arm64": "lib64"}
ABI_ELF = {"arm": (32, 40), "arm64": (64, 183)}  # (ELF class, e_machine EM_ARM / EM_AARCH64)
ZYGOTE_BIN = {"arm": "app_process32", "arm64": "app_process64"}
ALWAYS_ROOTS = ("libandroid.so", "libandroid_runtime.so")
# Order from PropertyLoadBootDefaults in /system/bin/init (bec76e42, 0x8d31ac..0x8d33a8); later file wins.
# /system_ext and /product are symlinks into /system on pipa (first stage logs "Skip mounting").
PROP_ORDER = (
    ("system", "/system/build.prop"),
    ("system", "/system/system_ext/etc/build.prop"),
    ("vendor", "/default.prop"),
    ("vendor", "/build.prop"),
    ("odm", "/etc/build.prop"),
    ("system", "/system/product/etc/build.prop"),
)
# B0 vendor_a ebe5a3ea / odm_a 96a5898d prop files, for --b0-props instead of the images.
B0_PROPS = {
    ("vendor", "/default.prop"): ("vendor/default.prop", "c1a31899f129cfa3956b44f00e10bc783ec0429d7b5f03ff9469db64d8ccfb37"),
    ("vendor", "/build.prop"): ("vendor/build.prop", "f5b6862a7d25cdc700d44da9594b8a0f078e91961061fa437f46ceb3d9553118"),
    ("odm", "/etc/build.prop"): ("odm/etc/build.prop", "6c53bb0fede9ceff3361f161474e27060281c6e741562a3a5beda190647f5d72"),
}
SHOWN_PROPS = ("ro.zygote", "ro.product.cpu.abilist", "ro.product.cpu.abilist32", "ro.product.cpu.abilist64")
PUBLIC_DIRS = ("/system/etc", "/system/system_ext/etc", "/system/product/etc")

Lib = namedtuple("Lib", "path cls machine needed")


class GateError(Exception):
    pass


def effective_props(sources, origin=None):
    """sources: [(label, text)] in load order. Later files win; an empty value is a value.
    origin, when given, receives key -> label of the winning file."""
    props = {}
    for label, text in sources:
        for line in text.splitlines():
            line = line.strip()
            if line.startswith("import "):
                raise GateError(f"{label}: prop file import is not followed by this gate: {line}")
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            props[key.strip()] = value.strip()
            if origin is not None:
                origin[key.strip()] = label
    return props


def zygote_abis(props):
    zygote = props.get("ro.zygote", "")
    abilist = [a for a in props.get("ro.product.cpu.abilist", "").split(",") if a]
    abilist32 = [a for a in props.get("ro.product.cpu.abilist32", "").split(",") if a]
    if zygote == "zygote64_32":
        if not abilist32:
            raise GateError("ro.zygote=zygote64_32 but ro.product.cpu.abilist32 is empty")
        if "arm64-v8a" not in abilist:
            raise GateError(f"ro.zygote=zygote64_32 but ro.product.cpu.abilist={','.join(abilist)} lacks arm64-v8a")
        return ["arm64", "arm"]
    if zygote == "zygote64":
        if abilist32:
            raise GateError(f"ro.zygote=zygote64 but ro.product.cpu.abilist32={','.join(abilist32)} is not empty")
        if any(a.startswith("armeabi") for a in abilist):
            raise GateError(f"ro.zygote=zygote64 but ro.product.cpu.abilist={','.join(abilist)} lists armeabi")
        return ["arm64"]
    raise GateError(f"ro.zygote={zygote!r} is missing or not supported (zygote64, zygote64_32)")


def parse_elf(data):
    """(ELF class 32/64, e_machine, [DT_NEEDED]) from the program headers."""
    if data[:4] != b"\x7fELF" or data[4] not in (1, 2) or data[5] != 1:
        raise GateError("not a little-endian ELF file")
    is64 = data[4] == 2
    if is64:
        machine, phoff = struct.unpack_from("<H", data, 18)[0], struct.unpack_from("<Q", data, 32)[0]
        phentsize, phnum = struct.unpack_from("<HH", data, 54)
    else:
        machine, phoff = struct.unpack_from("<H", data, 18)[0], struct.unpack_from("<I", data, 28)[0]
        phentsize, phnum = struct.unpack_from("<HH", data, 42)
    loads, dynamic = [], None
    for i in range(phnum):
        off = phoff + i * phentsize
        if is64:
            p_type, _f, p_off, p_vaddr, _pa, p_filesz = struct.unpack_from("<IIQQQQ", data, off)
        else:
            p_type, p_off, p_vaddr, _pa, p_filesz = struct.unpack_from("<IIIII", data, off)
        if p_type == 1:
            loads.append((p_vaddr, p_off, p_filesz))
        elif p_type == 2:
            dynamic = (p_off, p_filesz)
    needed_offs, strtab = [], None
    if dynamic:
        fmt = "<qQ" if is64 else "<iI"
        size = struct.calcsize(fmt)
        for off in range(dynamic[0], dynamic[0] + dynamic[1], size):
            tag, val = struct.unpack_from(fmt, data, off)
            if tag == 0:
                break
            if tag == 1:
                needed_offs.append(val)
            elif tag == 5:
                strtab = val
    if needed_offs and strtab is None:
        raise GateError("DT_NEEDED without DT_STRTAB")
    if strtab is not None:
        seg = [(v, o) for v, o, s in loads if v <= strtab < v + s]
        if not seg:
            raise GateError("DT_STRTAB outside PT_LOAD")
        strtab = strtab - seg[0][0] + seg[0][1]
    needed = [data[strtab + o:data.index(b"\0", strtab + o)].decode() for o in needed_offs]
    return (64 if is64 else 32), machine, needed


def public_libraries(text, abi):
    """[(soname, preload)] for one ABI from a public.libraries*.txt body."""
    out = []
    bits = "64" if abi == "arm64" else "32"
    for line in text.splitlines():
        words = line.split("#", 1)[0].split()
        if not words:
            continue
        flags = set(words[1:])
        if ({"32", "64"} & flags) and bits not in flags:
            continue
        out.append((words[0], "nopreload" not in flags))
    return out


def _owner(path):
    return path[5:].split("/", 1)[0] if path.startswith("apex:") else None


def closure(abi, roots, index, scopes=None):
    """roots: [(source, soname, preload)]. index: {abi: {soname: Lib}}; scopes: {abi: {apex: {soname: Lib}}}.
    A library from an APEX resolves its own DT_NEEDED in that APEX first."""
    scopes = scopes or {}
    want_cls, want_machine = ABI_ELF[abi]
    errors, seen = [], set()

    def hint(name):
        found = []
        for other, libs in index.items():
            if name in libs and other != abi:
                found.append(f"{other} {libs[name].path}")
        for other, apexes in scopes.items():
            for apex, libs in apexes.items():
                if name in libs and not (other == abi and found):
                    found.append(f"{other} {libs[name].path}")
        return "; ".join(sorted(set(found))) or "not in any ABI or APEX"

    for source, root, preload in sorted(roots, key=lambda r: not r[2]):
        kind = "preload" if preload else "nopreload"
        stack = [(root, None, [])]
        while stack:
            name, parent, chain = stack.pop()
            scope = scopes.get(abi, {}).get(_owner(parent.path), {}) if parent else {}
            lib = scope.get(name) or index.get(abi, {}).get(name)
            label = f"{source}({root})" + "".join("->" + c for c in chain)
            if lib is None:
                key = ("missing", name, parent.path if parent else None)
                if key not in seen:
                    seen.add(key)
                    errors.append(f"abi={abi} {kind} chain={label} missing={name} hint={hint(name)}")
                continue
            if lib.path in seen:
                continue
            seen.add(lib.path)
            if (lib.cls, lib.machine) != (want_cls, want_machine):
                errors.append(f"abi={abi} {kind} chain={label}->{name} ELF class {lib.cls}/machine {lib.machine} "
                              f"!= {want_cls}/{want_machine} at {lib.path}")
                continue
            for dep in reversed(lib.needed):
                stack.append((dep, lib, chain + [name]))
    return errors


class Erofs:
    def __init__(self, path, tool=None):
        self.path = str(path)
        local = ROOT / "work/port95/tools/root/usr/bin/dump.erofs"
        self.tool = tool or (str(local) if local.exists() else shutil.which("dump.erofs"))
        if not self.tool:
            raise GateError("dump.erofs not found")

    def _run(self, *args):
        p = subprocess.run([self.tool, *args, self.path], capture_output=True)
        # dump.erofs exits 0 on a missing path; the error only shows on stderr.
        if p.returncode != 0 or b"read inode failed" in p.stderr:
            return None
        return p.stdout

    def ls(self, path):
        out = self._run("--ls", f"--path={path}")
        if out is None:
            return []
        rows = []
        for line in out.decode(errors="surrogateescape").splitlines():
            parts = line.split(None, 2)
            if len(parts) == 3 and parts[0].isdigit() and parts[1].isdigit() and parts[2] not in (".", ".."):
                rows.append((int(parts[1]), parts[2]))
        return rows

    def cat(self, path):
        return self._run("--cat", f"--path={path}")


class LazyLibs(dict):
    """soname -> Lib; image paths are parsed the first time the closure reaches them."""

    def __init__(self, read):
        super().__init__()
        self.read = read

    def __getitem__(self, name):
        value = super().__getitem__(name)
        if isinstance(value, str):
            data = self.read(value)
            if data is None:
                raise GateError(f"cannot read {value}")
            value = Lib(value, *parse_elf(data))
            super().__setitem__(name, value)
        return value

    def get(self, name, default=None):
        return self[name] if name in self else default


def _protobuf_fields(data):
    """Top-level (field, value) pairs of a protobuf message; length-delimited values as bytes."""
    pos = 0

    def varint():
        nonlocal pos
        shift = value = 0
        while True:
            b = data[pos]
            pos += 1
            value |= (b & 0x7F) << shift
            shift += 7
            if not b & 0x80:
                return value

    while pos < len(data):
        key = varint()
        field, wire = key >> 3, key & 7
        if wire == 0:
            yield field, varint()
        elif wire == 1:
            pos += 8
        elif wire == 2:
            n = varint()
            yield field, data[pos:pos + n]
            pos += n
        elif wire == 5:
            pos += 4
        else:
            raise GateError(f"apex_manifest.pb: unsupported wire type {wire}")


def apex_manifest(data):
    """(name, provideNativeLibs) from apex_manifest.pb (fields 1 and 7 of ApexManifest)."""
    name, provides = None, []
    for field, value in _protobuf_fields(data):
        if field == 1:
            name = value.decode()
        elif field == 7:
            provides.append(value.decode())
    return name, provides


def _apex_libs(payload, tmp):
    """{abi: {relpath: bytes}} for .so files in lib*/ and lib*/bionic of an APEX payload image."""
    with open(payload, "rb") as f:
        head = f.read(2048)
    dirs = [(abi, d) for abi, base in ABI_DIR.items() for d in (base, base + "/bionic")]
    out = {abi: {} for abi in ABI_DIR}
    if struct.unpack_from("<I", head, 1024)[0] == 0xE0F5E1E2:
        img = Erofs(payload)
        for abi, d in dirs:
            for kind, name in img.ls("/" + d):
                if kind == 1 and name.endswith(".so"):
                    out[abi][f"{d}/{name}"] = img.cat(f"/{d}/{name}")
    elif struct.unpack_from("<H", head, 1080)[0] == 0xEF53:
        listing = debugfs(str(payload), [f'ls -p "/{d}"' for _a, d in dirs])
        jobs = []
        for (abi, d), lines in zip(dirs, listing):
            for line in lines:
                parts = line.split("/")
                if len(parts) >= 7 and parts[2].startswith("100") and parts[5].endswith(".so"):
                    jobs.append((abi, f"{d}/{parts[5]}", os.path.join(tmp, f"x{len(jobs)}")))
        debugfs(str(payload), [f'dump "/{rel}" "{dst}"' for _a, rel, dst in jobs])
        for abi, rel, dst in jobs:
            out[abi][rel] = Path(dst).read_bytes()
            os.unlink(dst)
    else:
        raise GateError(f"unknown APEX payload filesystem in {payload}")
    return out


def index_apexes(system, tmpdir):
    """scopes {abi: {apex: {soname: Lib}}} and provides {apex: set} for every /system/apex file."""
    scopes = {abi: {} for abi in ABI_DIR}
    provides, files = {}, {}
    for kind, fname in system.ls("/system/apex"):
        if kind != 1 or not fname.endswith((".apex", ".capex")):
            continue
        with tempfile.TemporaryDirectory(dir=tmpdir) as tmp:
            outer = zipfile.ZipFile(io.BytesIO(system.cat(f"/system/apex/{fname}")))
            # A compressed APEX (.capex, or *_compressed.apex) nests the real APEX as original_apex.
            apex = zipfile.ZipFile(io.BytesIO(outer.read("original_apex"))) if "original_apex" in outer.namelist() else outer
            name, provided = apex_manifest(apex.read("apex_manifest.pb"))
            if name in files:
                raise GateError(f"APEX module {name} declared by both {files[name]} and {fname}")
            files[name], provides[name] = fname, set(provided)
            payload = os.path.join(tmp, "apex_payload.img")
            with apex.open("apex_payload.img") as src, open(payload, "wb") as dst:
                shutil.copyfileobj(src, dst, 8 << 20)
            for abi, libs in _apex_libs(payload, tmp).items():
                for rel, data in libs.items():
                    lib = Lib(f"apex:{name}/{rel}", *parse_elf(data))
                    scopes[abi].setdefault(name, {})[rel.rsplit("/", 1)[-1]] = lib
    return scopes, provides, files


def index_system(system, scopes):
    """index {abi: LazyLibs}: /system, system_ext and product libs; /apex symlinks map to the APEX Lib.
    APEX libs fill names the system dirs lack (the default namespace links to them)."""
    index = {}
    for abi, d in ABI_DIR.items():
        libs = LazyLibs(system.cat)
        for base in (f"/system/{d}", f"/system/system_ext/{d}", f"/system/product/{d}"):
            for kind, name in system.ls(base):
                if not name.endswith(".so") or name in libs:
                    continue
                path = f"{base}/{name}"
                if kind == 1:
                    dict.__setitem__(libs, name, path)
                elif kind == 7:
                    target = system.cat(path).decode()
                    if target.startswith("/apex/"):
                        found = scopes[abi].get(target.split("/")[2], {}).get(target.rsplit("/", 1)[-1])
                        if found:
                            dict.__setitem__(libs, name, found)
                    else:
                        dict.__setitem__(libs, name, target if target.startswith("/") else f"{base}/{target}")
        for apex, apex_libs in scopes[abi].items():
            # VNDK APEXes serve the vendor namespaces only; the system default namespace never sees them.
            if apex.startswith("com.android.vndk."):
                continue
            for name, lib in apex_libs.items():
                if name not in libs:
                    dict.__setitem__(libs, name, lib)
        dict.__setitem__(libs, ZYGOTE_BIN[abi], f"/system/bin/{ZYGOTE_BIN[abi]}")
        index[abi] = libs
    return index


def read_props(system, vendor, odm, b0_props):
    sources = []
    for part, path in PROP_ORDER:
        if part == "system":
            data = system.cat(path)
        elif b0_props:
            rel, pin = B0_PROPS[(part, path)]
            data = (Path(b0_props) / rel).read_bytes()
            if hashlib.sha256(data).hexdigest() != pin:
                raise GateError(f"{rel}: SHA-256 does not match the B0 pin {pin[:8]}")
        else:
            data = (vendor if part == "vendor" else odm).cat(path)
        if data is not None:
            sources.append((f"{part}:{path}", data.decode(errors="replace")))
    return sources


def run(system_img, vendor_img=None, odm_img=None, b0_props=None, tmpdir=None):
    system = Erofs(system_img)
    vendor = Erofs(vendor_img) if vendor_img else None
    odm = Erofs(odm_img) if odm_img else None
    origin = {}
    props = effective_props(read_props(system, vendor, odm, b0_props), origin)
    for key in SHOWN_PROPS:
        print(f"prop {key}={props.get(key, '<unset>')} (from {origin.get(key, '-')})")
    abis = zygote_abis(props)
    print(f"zygote ABIs: {','.join(abis)}")
    scopes, provides, files = index_apexes(system, tmpdir)
    for apex in sorted(files):
        counts = " ".join(f"{abi}={len(scopes[abi].get(apex, {}))}" for abi in ABI_DIR)
        print(f"apex {apex} ({files[apex]}): {counts}")
    index = index_system(system, scopes)
    public = [(d, name, system.cat(f"{d}/{name}").decode(errors="replace"))
              for d in PUBLIC_DIRS for kind, name in system.ls(d)
              if kind == 1 and name.startswith("public.libraries") and name.endswith(".txt")]
    errors = []
    for abi in abis:
        roots = []
        for d, name, text in public:
            # libnativeloader preloads only /system/etc/public.libraries.txt; extensions load on demand.
            main = d == "/system/etc" and name == "public.libraries.txt"
            roots += [(name, so, pre and main) for so, pre in public_libraries(text, abi)]
        roots += [("always", name, True) for name in ALWAYS_ROOTS + (ZYGOTE_BIN[abi],)]
        abi_errors = closure(abi, roots, index, scopes)
        parsed = sum(isinstance(v, Lib) for v in dict.values(index[abi]))
        from_apex = sorted({(_owner(v.path), k) for k, v in dict.items(index[abi])
                            if isinstance(v, Lib) and _owner(v.path) and k not in provides.get(_owner(v.path), ())})
        print(f"abi {abi}: roots={len(roots)} libs_indexed={len(index[abi])} elf_parsed={parsed} "
              f"errors={len(abi_errors)} apex_libs_not_in_provideNativeLibs={len(from_apex)}")
        errors += abi_errors
    print(f"public.libraries files: {len(public)}")
    for e in errors:
        print(f"ERROR {e}")
    return errors


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("system", help="system_a.img (EROFS)")
    p.add_argument("--vendor", help="vendor_a.img (EROFS)")
    p.add_argument("--odm", help="odm_a.img (EROFS)")
    p.add_argument("--b0-props", help="dir with vendor/default.prop, vendor/build.prop, odm/etc/build.prop (B0 pins)")
    p.add_argument("--tmpdir", help="scratch dir for APEX payloads")
    args = p.parse_args(argv)
    if not args.b0_props and not (args.vendor and args.odm):
        p.error("give --vendor and --odm, or --b0-props")
    try:
        errors = run(args.system, args.vendor, args.odm, args.b0_props, args.tmpdir)
    except GateError as exc:
        print(f"ERROR {exc}")
        errors = [str(exc)]
    print("abi_gate: FAIL" if errors else "abi_gate: PASS")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
