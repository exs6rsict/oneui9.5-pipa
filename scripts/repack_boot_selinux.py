#!/usr/bin/env python3
"""Standalone boot.img cmdline repack helper for SELINUX_MODE=permissive|enforcing.

Keeps permissive mode byte-identical unless the audit queue limit is overridden.
Preserves the unpacked kernel, ramdisk, header fields, and AVB hash footer metadata."""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

VALID_MODES = ("permissive", "enforcing")


def cmdline_for_mode(base_cmdline, selinux_mode, audit_backlog_limit=None):
    if selinux_mode not in VALID_MODES:
        raise ValueError(f"unsupported SELINUX_MODE {selinux_mode!r}; expected one of {VALID_MODES}")
    if audit_backlog_limit is not None and audit_backlog_limit <= 0:
        raise ValueError("audit_backlog_limit requires a positive value")
    if selinux_mode == "permissive" and audit_backlog_limit is None:
        return base_cmdline
    tokens = base_cmdline.split()
    if selinux_mode == "enforcing":
        tokens = [tok for tok in tokens if not tok.startswith("enforcing=")]
        tokens.append("enforcing=1")
    if audit_backlog_limit is not None:
        tokens = [tok for tok in tokens if not tok.startswith("audit_backlog_limit=")]
        tokens.append(f"audit_backlog_limit={audit_backlog_limit}")
    return " ".join(tokens)


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def _unpack_args(boot_img, out_dir):
    r = subprocess.run(
        ["unpack_bootimg", "--boot_img", boot_img, "--out", out_dir, "--format=mkbootimg", "-0"],
        capture_output=True, check=True,
    )
    parts = [p.decode() for p in r.stdout.split(b"\0")]
    if parts and parts[-1] == "":
        parts.pop()
    return parts


def _avb_footer(boot_img):
    r = subprocess.run(["avbtool", "info_image", "--image", boot_img], capture_output=True, text=True)
    if r.returncode != 0:
        return None
    text = r.stdout
    size = re.search(r"^Image size:\s+(\d+)\s+bytes", text, re.M)
    alg = re.search(r"^Algorithm:\s+(\S+)", text, re.M)
    rollback = re.search(r"^Rollback Index:\s+(\d+)", text, re.M)
    flags = re.search(r"^Flags:\s+(\d+)", text, re.M)
    hash_alg = re.search(r"^\s+Hash Algorithm:\s+(\S+)", text, re.M)
    name = re.search(r"^\s+Partition Name:\s+(\S+)", text, re.M)
    salt = re.search(r"^\s+Salt:\s+([0-9a-fA-F]+)", text, re.M)
    if not (size and alg and rollback and flags and hash_alg and name and salt):
        raise RuntimeError("unrecognized avbtool info_image output")
    return {"partition_size": size.group(1), "algorithm": alg.group(1),
            "hash_algorithm": hash_alg.group(1), "partition_name": name.group(1),
            "rollback_index": rollback.group(1), "flags": flags.group(1), "salt": salt.group(1)}


def _replace_arg(args, flag, value):
    out = list(args)
    if flag in out:
        idx = out.index(flag)
        out[idx + 1] = value
        return out
    return out + [flag, value]


def repack_boot(boot_img, out_img, selinux_mode="permissive", audit_backlog_limit=None):
    with tempfile.TemporaryDirectory() as tmp:
        unpack_in = os.path.join(tmp, "in")
        args = _unpack_args(boot_img, unpack_in)
        if "--cmdline" not in args:
            raise RuntimeError("unpack_bootimg output missing --cmdline")
        base_cmdline = args[args.index("--cmdline") + 1]
        new_cmdline = cmdline_for_mode(base_cmdline, selinux_mode, audit_backlog_limit)
        os.makedirs(os.path.dirname(os.path.abspath(out_img)), exist_ok=True)
        avb = _avb_footer(boot_img)
        if new_cmdline == base_cmdline:
            shutil.copyfile(boot_img, out_img)
        else:
            cmd = _replace_arg(args, "--cmdline", new_cmdline) + ["--output", out_img]
            subprocess.run(["mkbootimg", *cmd], check=True, capture_output=True, text=True)
            if avb:
                subprocess.run([
                    "avbtool", "add_hash_footer", "--image", out_img,
                    "--partition_size", avb["partition_size"],
                    "--partition_name", avb["partition_name"],
                    "--algorithm", avb["algorithm"],
                    "--hash_algorithm", avb["hash_algorithm"],
                    "--rollback_index", avb["rollback_index"],
                    "--flags", avb["flags"],
                    "--salt", avb["salt"],
                ], check=True, capture_output=True, text=True)
        unpack_out = os.path.join(tmp, "out")
        out_args = _unpack_args(out_img, unpack_out)
        got_cmdline = out_args[out_args.index("--cmdline") + 1]
        if got_cmdline != new_cmdline:
            raise RuntimeError(f"cmdline readback mismatch: {got_cmdline!r} != {new_cmdline!r}")
        for part in ("kernel", "ramdisk"):
            p_in, p_out = os.path.join(unpack_in, part), os.path.join(unpack_out, part)
            if os.path.exists(p_in) and _sha256(p_in) != _sha256(p_out):
                raise RuntimeError(f"{part} readback mismatch after repack")
        if avb and _avb_footer(out_img) != avb:
            raise RuntimeError("AVB footer metadata mismatch after repack")
    return {"mode": selinux_mode, "base_cmdline": base_cmdline, "cmdline": new_cmdline,
            "output": out_img, "size": os.path.getsize(out_img), "sha256": _sha256(out_img)}


def main(argv=None):
    ap = argparse.ArgumentParser(description="Repack boot.img cmdline for SELINUX_MODE.")
    ap.add_argument("--input", required=True, help="Input boot.img path")
    ap.add_argument("--output", required=True, help="Output boot.img path")
    ap.add_argument("--mode", default=os.environ.get("SELINUX_MODE", "permissive"),
                    choices=VALID_MODES, help="SELinux mode (default: SELINUX_MODE env or permissive)")
    ap.add_argument("--audit-backlog-limit", type=int, help="Override the audit queue limit")
    ns = ap.parse_args(argv)
    res = repack_boot(ns.input, ns.output, selinux_mode=ns.mode, audit_backlog_limit=ns.audit_backlog_limit)
    print(json.dumps(res, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
