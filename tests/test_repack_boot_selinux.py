"""Tests for standalone boot.img SELinux cmdline repack helper."""
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import repack_boot_selinux as rbs  # noqa: E402


def _make_boot_img(tmp, cmdline="", with_avb=False, part_size=4 << 20,
                   rollback_index=0, flags=0, hash_algorithm="sha256"):
    kernel = os.path.join(tmp, "kernel")
    ramdisk = os.path.join(tmp, "ramdisk")
    img = os.path.join(tmp, "boot.img")
    with open(kernel, "wb") as f:
        f.write(b"FAKEKERNEL" + os.urandom(4096))
    with open(ramdisk, "wb") as f:
        f.write(b"FAKERAMDISK" + os.urandom(2048))
    subprocess.run([
        "mkbootimg", "--header_version", "3", "--os_version", "13.0.0",
        "--os_patch_level", "2023-10", "--kernel", kernel, "--ramdisk", ramdisk,
        "--cmdline", cmdline, "--output", img,
    ], check=True, capture_output=True)
    if with_avb:
        subprocess.run([
            "avbtool", "add_hash_footer", "--image", img,
            "--partition_size", str(part_size), "--partition_name", "boot",
            "--algorithm", "NONE", "--hash_algorithm", hash_algorithm,
            "--rollback_index", str(rollback_index), "--flags", str(flags),
            "--salt", "0123456789abcdef",
        ], check=True, capture_output=True)
    return img, kernel, ramdisk


class CmdlineForModeTest(unittest.TestCase):
    def test_permissive_keeps_empty_and_nonempty_cmdline_unchanged(self):
        self.assertEqual(rbs.cmdline_for_mode("", "permissive"), "")
        self.assertEqual(rbs.cmdline_for_mode("console=tty0 quiet", "permissive"), "console=tty0 quiet")

    def test_enforcing_appends_enforcing_1(self):
        self.assertEqual(rbs.cmdline_for_mode("", "enforcing"), "enforcing=1")
        self.assertEqual(rbs.cmdline_for_mode("console=tty0", "enforcing"), "console=tty0 enforcing=1")
        self.assertEqual(rbs.cmdline_for_mode("enforcing=0 console=tty0", "enforcing"), "console=tty0 enforcing=1")

    def test_invalid_mode_raises(self):
        with self.assertRaises(ValueError):
            rbs.cmdline_for_mode("", "disabled")


@unittest.skipUnless(all(shutil.which(t) for t in ("mkbootimg", "unpack_bootimg", "avbtool")), "boot tools missing")
class RepackBootSelinuxTest(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d)

    def test_permissive_mode_produces_byte_identical_boot_img(self):
        src, _k, _r = _make_boot_img(self.d, cmdline="", with_avb=True)
        out = os.path.join(self.d, "out-perm.img")
        res = rbs.repack_boot(src, out, selinux_mode="permissive")
        self.assertEqual(res["cmdline"], "")
        with open(src, "rb") as f1, open(out, "rb") as f2:
            self.assertEqual(hashlib.sha256(f1.read()).hexdigest(), hashlib.sha256(f2.read()).hexdigest())

    def test_enforcing_mode_sets_cmdline_and_preserves_kernel_ramdisk_and_avb(self):
        src, kernel, ramdisk = _make_boot_img(self.d, cmdline="", with_avb=True)
        out = os.path.join(self.d, "out-enf.img")
        res = rbs.repack_boot(src, out, selinux_mode="enforcing")
        self.assertEqual(res["base_cmdline"], "")
        self.assertEqual(res["cmdline"], "enforcing=1")
        self.assertEqual(os.path.getsize(out), os.path.getsize(src))

        unpacked = os.path.join(self.d, "unpacked")
        args_raw = subprocess.run(
            ["unpack_bootimg", "--boot_img", out, "--out", unpacked, "--format=mkbootimg", "-0"],
            check=True, capture_output=True,
        ).stdout.split(b"\0")
        args = [a.decode() for a in args_raw if a]
        self.assertEqual(args[args.index("--cmdline") + 1], "enforcing=1")
        with open(kernel, "rb") as fk, open(os.path.join(unpacked, "kernel"), "rb") as fuk:
            self.assertEqual(fk.read(), fuk.read())
        with open(ramdisk, "rb") as fr, open(os.path.join(unpacked, "ramdisk"), "rb") as fur:
            self.assertEqual(fr.read(), fur.read())

        avb = subprocess.run(["avbtool", "info_image", "--image", out], check=True, capture_output=True, text=True).stdout
        self.assertIn("Partition Name:        boot", avb)
        self.assertIn("0123456789abcdef", avb)

    def test_permissive_cli_sets_only_backlog_and_preserves_payloads_and_avb(self):
        src, kernel, ramdisk = _make_boot_img(self.d, cmdline="audit_backlog_limit=64", with_avb=True)
        out = os.path.join(self.d, "out-backlog.img")
        result = subprocess.run(
            [sys.executable, rbs.__file__, "--input", src, "--output", out,
             "--mode", "permissive", "--audit-backlog-limit", "8192"],
            capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        unpacked = os.path.join(self.d, "unpacked-backlog")
        args = rbs._unpack_args(out, unpacked)
        self.assertEqual(args[args.index("--cmdline") + 1], "audit_backlog_limit=8192")
        for source in (kernel, ramdisk):
            with open(source, "rb") as before, open(os.path.join(unpacked, os.path.basename(source)), "rb") as after:
                self.assertEqual(before.read(), after.read())
        self.assertEqual(rbs._avb_footer(src), rbs._avb_footer(out))
        alias_dir = os.path.join(self.d, "avb")
        os.mkdir(alias_dir)
        alias = os.path.join(alias_dir, "boot.img")
        os.symlink(out, alias)
        subprocess.run(["avbtool", "verify_image", "--image", alias], check=True, capture_output=True)

    def test_enforcing_mode_preserves_non_default_avb_metadata(self):
        src, _k, _r = _make_boot_img(
            self.d, cmdline="", with_avb=True, rollback_index=12, flags=2, hash_algorithm="sha512",
        )
        out = os.path.join(self.d, "out-avb.img")
        res = rbs.repack_boot(src, out, selinux_mode="enforcing")
        self.assertEqual(res["cmdline"], "enforcing=1")
        avb = subprocess.run(["avbtool", "info_image", "--image", out], check=True, capture_output=True, text=True).stdout
        self.assertIn("Rollback Index:           12", avb)
        self.assertIn("Flags:                    2", avb)
        self.assertIn("Hash Algorithm:        sha512", avb)

    def test_cli_honors_selinux_mode_env(self):
        src, _k, _r = _make_boot_img(self.d, cmdline="", with_avb=False)
        out = os.path.join(self.d, "out-cli.img")
        env = {**os.environ, "SELINUX_MODE": "enforcing"}
        r = subprocess.run(
            [sys.executable, os.path.join(os.path.dirname(__file__), "..", "scripts", "repack_boot_selinux.py"),
             "--input", src, "--output", out],
            env=env, capture_output=True, text=True,
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('"cmdline": "enforcing=1"', r.stdout)
