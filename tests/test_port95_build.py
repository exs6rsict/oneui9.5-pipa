"""End-to-end recipe on tiny fixtures: donor ext4 system + overlay + props -> sparse super; verified by readback."""
import hashlib, os, re, shutil, subprocess, sys, tempfile, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import port95_build, sparselp

NEEDED = ("mke2fs", "debugfs", "e2fsck", "resize2fs", "mkfs.erofs")
LABEL = "u:object_r:system_file:s0"


def sha(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


@unittest.skipUnless(all(shutil.which(t) for t in NEEDED), "android-tools/e2fsprogs/erofs-utils missing")
class BuildRecipeTest(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d)
        src = self.p("donor_src")
        os.makedirs(os.path.join(src, "system/bin"))
        os.makedirs(os.path.join(src, "system/etc/init"))
        with open(os.path.join(src, "system/build.prop"), "w") as f:
            f.write("ro.build.display.id=CP4A.XGSI\nro.build.version.sdk=37\n")
        os.makedirs(os.path.join(src, "system/product/etc/selinux"))
        with open(os.path.join(src, "system/product/etc/selinux/product_sepolicy.cil"), "w") as f:
            f.write("(type product_t)\n")
        with open(os.path.join(src, "system/bin/toybox"), "wb") as f:
            f.write(b"\x7fELF")
        self.donor = self.p("donor.img")
        subprocess.run(["mke2fs", "-q", "-t", "ext4", "-N", "32", "-d", src, self.donor, "4M"], check=True)
        label = self.p("label")
        with open(label, "wb") as f:
            f.write(LABEL.encode() + b"\0")
        for path in ("/system/build.prop", "/system/product/etc/selinux/product_sepolicy.cil"):
            subprocess.run(["debugfs", "-w", "-R", f"ea_set -f {label} {path} security.selinux", self.donor],
                           check=True, capture_output=True)
        self.donor_sha = sha(self.donor)
        for part in ("vendor", "odm"):
            os.makedirs(self.p(part + "_src"))
            with open(self.p(part + "_src", "build.prop"), "w") as f:
                f.write(f"ro.{part}.x=1\n")
            subprocess.run(["mkfs.erofs", "--quiet", self.p(part + ".img"), self.p(part + "_src")],
                           check=True, capture_output=True)
        ov = self.p("overlay")
        os.makedirs(os.path.join(ov, "system/bin"))
        os.makedirs(os.path.join(ov, "system/etc/init"))
        for rel, body, mode in (("system/bin/xiaomi-touch", b"\x7fELFtouch" * 300, 0o755),
                                ("system/etc/init/x.rc", b"service x /system/bin/xiaomi-touch\n", 0o644)):
            with open(os.path.join(ov, rel), "wb") as f:
                f.write(body)
            os.chmod(os.path.join(ov, rel), mode)

    def p(self, *n):
        return os.path.join(self.d, *n)

    @unittest.skipUnless(shutil.which("lpmake"), "android-tools lpmake missing")
    def test_builds_verifiable_super_with_overlay_and_props(self):
        m = port95_build.build(donor_system=self.donor, vendor=self.p("vendor.img"), odm=self.p("odm.img"),
                               overlay=self.p("overlay"), props={"ro.radio.noril": "yes"},
                               workdir=self.p("work"), out_super=self.p("super.img"),
                               super_size=128 << 20, group="qti_dynamic_partitions")
        self.assertEqual(sha(self.donor), self.donor_sha, "donor input must stay untouched")
        sysimg = m["partitions"]["system_a"]["image"]
        cat = lambda path: subprocess.run(["debugfs", "-R", f"cat {path}", sysimg], capture_output=True).stdout
        self.assertEqual(cat("/system/bin/xiaomi-touch"), b"\x7fELFtouch" * 300)
        self.assertTrue(cat("/system/build.prop").endswith(b"ro.radio.noril=yes\n"))
        stat = subprocess.run(["debugfs", "-R", "stat /system/bin/xiaomi-touch", sysimg],
                              capture_output=True, text=True).stdout
        self.assertIn("Mode:  0755", stat)
        self.assertIn("Group:  2000", stat)
        self.assertIn(f'security.selinux (26) = "{LABEL}\\000"', stat)
        with open(self.p("super.img"), "rb") as f:
            layout = sparselp.lp_layout(sparselp.raw_prefix(f, 1 << 20))
        with open(self.p("super.img"), "rb") as f:
            hashes = sparselp.hash_partitions(f, layout, ["system_a", "vendor_a", "odm_a"])
        self.assertEqual(hashes, {"system_a": sha(sysimg), "vendor_a": sha(self.p("vendor.img")),
                                  "odm_a": sha(self.p("odm.img"))})
        self.assertEqual(m["verified"], {"e2fsck": "clean", "overlay_readback": "match", "super_roundtrip": "match"})

    def test_silent_debugfs_failure_is_caught_by_readback(self):
        os.makedirs(self.p("overlay", "system", "no_such_dir"))
        with open(self.p("overlay", "system", "no_such_dir", "f"), "w") as f:
            f.write("x")
        with self.assertRaisesRegex(RuntimeError, "readback failed for /system/no_such_dir/f"):
            port95_build.build(donor_system=self.donor, vendor=self.p("vendor.img"), odm=self.p("odm.img"),
                               overlay=self.p("overlay"), props={}, workdir=self.p("work"),
                               out_super=self.p("super.img"), super_size=128 << 20, group="qti_dynamic_partitions")

    def test_appends_cil_and_can_build_partition_image_only(self):
        cil = self.p("perm.cil")
        with open(cil, "w") as f:
            f.write("(typepermissive product_t)\n")
        m = port95_build.build(donor_system=self.donor, vendor=self.p("vendor.img"), odm=self.p("odm.img"),
                               overlay=self.p("overlay"), props={}, workdir=self.p("work"), out_super=None,
                               super_size=128 << 20, group="qti_dynamic_partitions",
                               appends={"/system/product/etc/selinux/product_sepolicy.cil": cil})
        got = subprocess.run(["debugfs", "-R", "cat /system/product/etc/selinux/product_sepolicy.cil",
                              m["partitions"]["system_a"]["image"]], capture_output=True).stdout
        self.assertEqual(got, b"(type product_t)\n(typepermissive product_t)\n")
        self.assertNotIn("super", m)
        self.assertFalse(os.path.exists(self.p("super.img")))

    def test_replacing_a_file_keeps_its_label_owner_and_mode(self):
        desc = self.p("desc")
        with open(desc, "wb") as f:
            f.write(b"u:object_r:cgroup_desc_file:s0\0")
        subprocess.run(["debugfs", "-w", "-f", "-", self.donor], check=True, capture_output=True, text=True,
                       input=f"ea_set -f {desc} /system/build.prop security.selinux\n"
                             "set_inode_field /system/build.prop mode 0100600\n"
                             "set_inode_field /system/build.prop gid 1000\n")
        with open(self.p("overlay", "system", "build.prop"), "w") as f:
            f.write("ro.build.characteristics=tablet\n")
        os.chmod(self.p("overlay", "system", "build.prop"), 0o755)  # local mode must not leak into the image
        m = port95_build.build(donor_system=self.donor, vendor=self.p("vendor.img"), odm=self.p("odm.img"),
                               overlay=self.p("overlay"), props={}, workdir=self.p("work"), out_super=None,
                               super_size=128 << 20, group="qti_dynamic_partitions")
        img = m["partitions"]["system_a"]["image"]
        stat = subprocess.run(["debugfs", "-R", "stat /system/build.prop", img], capture_output=True, text=True).stdout
        self.assertIn("Mode:  0600", stat)
        self.assertIn("Group:  1000", stat)
        self.assertIn('security.selinux (31) = "u:object_r:cgroup_desc_file:s0\\000"', stat)
        got = subprocess.run(["debugfs", "-R", "cat /system/build.prop", img], capture_output=True).stdout
        self.assertEqual(got, b"ro.build.characteristics=tablet\n")

    def test_new_dirs_are_created_root_owned_0755_system_file(self):
        os.makedirs(self.p("overlay", "system", "priv-app", "SmartManager_v5"))
        with open(self.p("overlay", "system", "priv-app", "SmartManager_v5", "SmartManager_v5.apk"), "wb") as f:
            f.write(b"PK\3\4" + b"x" * 9000)
        os.chmod(self.p("overlay", "system", "priv-app", "SmartManager_v5", "SmartManager_v5.apk"), 0o644)
        m = port95_build.build(donor_system=self.donor, vendor=self.p("vendor.img"), odm=self.p("odm.img"),
                               overlay=self.p("overlay"), props={}, workdir=self.p("work"), out_super=None,
                               super_size=128 << 20, group="qti_dynamic_partitions",
                               new_dirs=["/system/priv-app", "/system/priv-app/SmartManager_v5"])
        img = m["partitions"]["system_a"]["image"]
        run = lambda c: subprocess.run(["debugfs", "-R", c, img], capture_output=True, text=True).stdout
        for d in ("/system/priv-app", "/system/priv-app/SmartManager_v5"):
            stat = run(f"stat {d}")
            self.assertIn("Type: directory", stat)
            self.assertIn("Mode:  0755", stat)
            self.assertRegex(stat, r"User:\s+0\s+Group:\s+0\s")
            self.assertIn(f'security.selinux (26) = "{LABEL}\\000"', stat)
        stat = run("stat /system/priv-app/SmartManager_v5/SmartManager_v5.apk")
        self.assertIn("Mode:  0644", stat)
        self.assertRegex(stat, r"User:\s+0\s+Group:\s+0\s")
        self.assertEqual(m["new_dirs"], ["/system/priv-app", "/system/priv-app/SmartManager_v5"])

    def test_new_dir_that_already_exists_is_refused(self):
        with self.assertRaisesRegex(ValueError, "already exists: /system/bin"):
            port95_build.build(donor_system=self.donor, vendor=self.p("vendor.img"), odm=self.p("odm.img"),
                               overlay=self.p("overlay"), props={}, workdir=self.p("work"), out_super=None,
                               super_size=128 << 20, group="qti_dynamic_partitions", new_dirs=["/system/bin"])

    def test_remove_deletes_listed_files_and_refuses_missing_ones(self):
        m = port95_build.build(donor_system=self.donor, vendor=self.p("vendor.img"), odm=self.p("odm.img"),
                               overlay=self.p("overlay"), props={}, workdir=self.p("work"), out_super=None,
                               super_size=128 << 20, group="qti_dynamic_partitions", remove=["/system/bin/toybox"])
        stat = subprocess.run(["debugfs", "-R", "stat /system/bin/toybox", m["partitions"]["system_a"]["image"]],
                              capture_output=True, text=True)
        self.assertIn("File not found", stat.stderr + stat.stdout)
        self.assertEqual(m["removed"], ["/system/bin/toybox"])
        with self.assertRaisesRegex(ValueError, "cannot remove missing /system/nope"):
            port95_build.build(donor_system=self.donor, vendor=self.p("vendor.img"), odm=self.p("odm.img"),
                               overlay=self.p("overlay"), props={}, workdir=self.p("work2"), out_super=None,
                               super_size=128 << 20, group="qti_dynamic_partitions", remove=["/system/nope"])

    def test_refuses_to_append_to_a_file_without_selinux_label(self):
        subprocess.run(["debugfs", "-w", "-R", "ea_rm /system/build.prop security.selinux", self.donor],
                       check=True, capture_output=True)
        with self.assertRaisesRegex(RuntimeError, "label"):
            port95_build.build(donor_system=self.donor, vendor=self.p("vendor.img"), odm=self.p("odm.img"),
                               overlay=self.p("overlay"), props={"a": "b"}, workdir=self.p("work"), out_super=None,
                               super_size=128 << 20, group="qti_dynamic_partitions")

    def test_rewrites_whole_lines_in_place_then_appends(self):
        m = port95_build.build(donor_system=self.donor, vendor=self.p("vendor.img"), odm=self.p("odm.img"),
                               overlay=self.p("overlay"), props={"ro.radio.noril": "yes"}, workdir=self.p("work"),
                               out_super=None, super_size=128 << 20, group="qti_dynamic_partitions",
                               rewrites={"/system/build.prop": {"ro.build.display.id=CP4A.XGSI":
                                                                "ro.build.display.id=CP4A"}})
        img = m["partitions"]["system_a"]["image"]
        got = subprocess.run(["debugfs", "-R", "cat /system/build.prop", img], capture_output=True).stdout
        self.assertEqual(got, b"ro.build.display.id=CP4A\nro.build.version.sdk=37\n"
                              b"\n# port95: pipa integration carried over from the One UI 8 baseline\nro.radio.noril=yes\n")
        stat = subprocess.run(["debugfs", "-R", "stat /system/build.prop", img], capture_output=True, text=True).stdout
        self.assertIn(f'security.selinux (26) = "{LABEL}\\000"', stat)
        self.assertEqual(m["rewrites"], {"/system/build.prop": {"ro.build.display.id=CP4A.XGSI":
                                                                "ro.build.display.id=CP4A"}})

    def test_rewrite_of_a_line_the_file_lacks_is_refused(self):
        with self.assertRaisesRegex(ValueError, "ro.build.display.id=CP4A.nope"):
            port95_build.build(donor_system=self.donor, vendor=self.p("vendor.img"), odm=self.p("odm.img"),
                               overlay=self.p("overlay"), props={}, workdir=self.p("work"), out_super=None,
                               super_size=128 << 20, group="qti_dynamic_partitions",
                               rewrites={"/system/build.prop": {"ro.build.display.id=CP4A.nope": "x=1"}})

    def test_remove_deletes_an_emptied_directory_listed_after_its_files(self):
        m = port95_build.build(donor_system=self.donor, vendor=self.p("vendor.img"), odm=self.p("odm.img"),
                               overlay=self.p("overlay"), props={}, workdir=self.p("work"), out_super=None,
                               super_size=128 << 20, group="qti_dynamic_partitions",
                               remove=["/system/product/etc/selinux/product_sepolicy.cil", "/system/product/etc/selinux"])
        stat = subprocess.run(["debugfs", "-R", "stat /system/product/etc/selinux", m["partitions"]["system_a"]["image"]],
                              capture_output=True, text=True)
        self.assertIn("File not found", stat.stderr + stat.stdout)

    def test_remove_of_a_directory_that_stays_non_empty_fails_readback(self):
        with self.assertRaisesRegex(RuntimeError, "remove readback failed: /system/product/etc/selinux"):
            port95_build.build(donor_system=self.donor, vendor=self.p("vendor.img"), odm=self.p("odm.img"),
                               overlay=self.p("overlay"), props={}, workdir=self.p("work"), out_super=None,
                               super_size=128 << 20, group="qti_dynamic_partitions", remove=["/system/product/etc/selinux"])

    def test_replacing_or_removing_a_file_with_an_external_xattr_block_leaves_no_leaked_block(self):
        # services.jar in D2 carries a 375-byte user.pa xattr that does not fit in the inode (A12 e2fsck exit 4)
        pa = self.p("pa")
        with open(pa, "wb") as f:
            f.write(b"\x30\x82" + b"p" * 373)
        subprocess.run(["debugfs", "-w", "-f", "-", self.donor], check=True, capture_output=True, text=True,
                       input=f"ea_set -f {pa} /system/build.prop user.pa\nea_set -f {pa} /system/bin/toybox user.pa\n")
        with open(self.p("overlay", "system", "build.prop"), "w") as f:
            f.write("ro.build.characteristics=tablet\n")
        m = port95_build.build(donor_system=self.donor, vendor=self.p("vendor.img"), odm=self.p("odm.img"),
                               overlay=self.p("overlay"), props={}, workdir=self.p("work"), out_super=None,
                               super_size=128 << 20, group="qti_dynamic_partitions", remove=["/system/bin/toybox"])
        img = m["partitions"]["system_a"]["image"]
        self.assertEqual(subprocess.run(["e2fsck", "-fn", img], capture_output=True).returncode, 0)
        stat = subprocess.run(["debugfs", "-R", "stat /system/build.prop", img], capture_output=True, text=True).stdout
        self.assertIn(f'security.selinux (26) = "{LABEL}\\000"', stat)
        self.assertNotIn("user.pa", stat)

    def test_a_shared_xattr_block_is_refused_rather_than_freed(self):
        pa = self.p("pa")
        with open(pa, "wb") as f:
            f.write(b"p" * 375)
        subprocess.run(["debugfs", "-w", "-f", "-", self.donor], check=True, capture_output=True, text=True,
                       input=f"ea_set -f {pa} /system/bin/toybox user.pa\n")
        acl = subprocess.run(["debugfs", "-R", "stat /system/bin/toybox", self.donor], capture_output=True, text=True).stdout
        blk = int(re.search(r"File ACL: (\d+)", acl).group(1))
        bs = int(re.search(r"Block size:\s+(\d+)", subprocess.run(["dumpe2fs", "-h", self.donor], capture_output=True,
                                                                   text=True).stdout).group(1))
        with open(self.donor, "r+b") as f:  # refcount 2, as if another inode shared the block
            f.seek(blk * bs + 4)
            f.write((2).to_bytes(4, "little"))
        with self.assertRaisesRegex(RuntimeError, "toybox.*shared"):  # build() would e2fsck -fy the forged count away
            port95_build.xattr_blocks(self.donor, ["/system/bin/toybox"])


@unittest.skipUnless(all(shutil.which(t) for t in ("mke2fs", "debugfs", "e2fsck", "resize2fs")), "e2fsprogs missing")
class Ext4XattrHardlinkTest(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d)
        src = os.path.join(self.d, "src")
        os.makedirs(os.path.join(src, "system/bin"))
        with open(os.path.join(src, "system/bin/toybox"), "wb") as f:
            f.write(b"\x7fELF")
        self.donor = os.path.join(self.d, "donor.img")
        subprocess.run(["mke2fs", "-q", "-t", "ext4", "-N", "32", "-d", src, self.donor, "4M"], check=True)
        pa = os.path.join(self.d, "pa")
        with open(pa, "wb") as f:
            f.write(b"\x30\x82" + b"p" * 373)
        subprocess.run(
            ["debugfs", "-w", "-f", "-", self.donor],
            check=True, capture_output=True, text=True,
            input=f"ea_set -f {pa} /system/bin/toybox user.pa\nln /system/bin/toybox /system/bin/toybox-link\n",
        )
        self.overlay = os.path.join(self.d, "overlay")
        os.makedirs(self.overlay)

    def test_removing_one_hardlink_keeps_its_external_xattr_block_and_removing_all_frees_it(self):
        m1 = port95_build.build(
            donor_system=self.donor, vendor="unused", odm="unused",
            overlay=self.overlay, props={}, workdir=os.path.join(self.d, "w1"),
            out_super=None, super_size=128 << 20, group="qti_dynamic_partitions",
            remove=["/system/bin/toybox"],
        )
        img1 = m1["partitions"]["system_a"]["image"]
        self.assertEqual(subprocess.run(["e2fsck", "-fn", img1], capture_output=True).returncode, 0)
        stat1 = subprocess.run(["debugfs", "-R", "stat /system/bin/toybox-link", img1], capture_output=True, text=True).stdout
        self.assertIn("user.pa", stat1)

        m2 = port95_build.build(
            donor_system=self.donor, vendor="unused", odm="unused",
            overlay=self.overlay, props={}, workdir=os.path.join(self.d, "w2"),
            out_super=None, super_size=128 << 20, group="qti_dynamic_partitions",
            remove=["/system/bin/toybox", "/system/bin/toybox-link"],
        )
        img2 = m2["partitions"]["system_a"]["image"]
        self.assertEqual(subprocess.run(["e2fsck", "-fn", img2], capture_output=True).returncode, 0)


@unittest.skipUnless(all(shutil.which(t) for t in ("mke2fs", "debugfs", "e2fsck", "resize2fs")), "e2fsprogs missing")
class SelinuxModeBuildTest(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d)
        src = os.path.join(self.d, "src")
        os.makedirs(os.path.join(src, "system/product/etc/selinux"))
        os.makedirs(os.path.join(src, "system/etc/selinux"))
        with open(os.path.join(src, "system/product/etc/selinux/product_sepolicy.cil"), "w") as f:
            f.write("(type product_t)\n")
        with open(os.path.join(src, "system/etc/selinux/plat_file_contexts"), "w") as f:
            f.write("/system(/.*)?\t\tu:object_r:system_file:s0\n")
        self.donor = os.path.join(self.d, "donor.img")
        subprocess.run(["mke2fs", "-q", "-t", "ext4", "-N", "32", "-d", src, self.donor, "4M"], check=True)
        label = os.path.join(self.d, "label")
        with open(label, "wb") as f:
            f.write(LABEL.encode() + b"\0")
        for p in ("/system/product/etc/selinux/product_sepolicy.cil", "/system/etc/selinux/plat_file_contexts"):
            subprocess.run(["debugfs", "-w", "-R", f"ea_set -f {label} {p} security.selinux", self.donor],
                           check=True, capture_output=True)
        self.overlay = os.path.join(self.d, "overlay")
        os.makedirs(self.overlay)
        self.perm_cil = os.path.join(self.d, "perm.cil")
        with open(self.perm_cil, "w") as f:
            f.write("(typepermissive product_t)\n")
        self.fix_cil = os.path.join(self.d, "fixes.cil")
        with open(self.fix_cil, "w") as f:
            f.write("(allow product_t self (file (read)))\n")

    def _make_boot(self):
        k, r, boot = os.path.join(self.d, "k"), os.path.join(self.d, "r"), os.path.join(self.d, "boot.img")
        with open(k, "wb") as f:
            f.write(b"FAKEK" + os.urandom(2048))
        with open(r, "wb") as f:
            f.write(b"FAKER" + os.urandom(1024))
        subprocess.run(["mkbootimg", "--header_version", "3", "--os_version", "13.0.0", "--os_patch_level", "2023-10",
                        "--kernel", k, "--ramdisk", r, "--cmdline", "", "--output", boot], check=True, capture_output=True)
        return boot

    def test_permissive_mode_keeps_permissive_cil_and_byte_identical_boot(self):
        boot = self._make_boot() if all(shutil.which(t) for t in ("mkbootimg", "unpack_bootimg", "avbtool")) else None
        out_boot = os.path.join(self.d, "out-perm-boot.img") if boot else None
        m = port95_build.build(
            donor_system=self.donor, vendor="unused", odm="unused",
            overlay=self.overlay, props={}, workdir=os.path.join(self.d, "wp"),
            out_super=None, super_size=128 << 20, group="qti_dynamic_partitions",
            appends={port95_build.PRODUCT_SEPOLICY: self.perm_cil},
            selinux_mode="permissive", boot_img=boot, out_boot=out_boot,
        )
        img = m["partitions"]["system_a"]["image"]
        cil = subprocess.run(["debugfs", "-R", f"cat {port95_build.PRODUCT_SEPOLICY}", img], capture_output=True).stdout
        fc = subprocess.run(["debugfs", "-R", f"cat {port95_build.PLAT_FILE_CONTEXTS}", img], capture_output=True).stdout
        self.assertIn(b"(typepermissive product_t)", cil)
        self.assertNotIn(b"/dev/ion", fc)
        if boot:
            self.assertEqual(sha(out_boot), sha(boot))

    def test_enforcing_mode_swaps_cil_adds_ion_context_and_repacks_boot(self):
        boot = self._make_boot() if all(shutil.which(t) for t in ("mkbootimg", "unpack_bootimg", "avbtool")) else None
        out_boot = os.path.join(self.d, "out-enf-boot.img") if boot else None
        m = port95_build.build(
            donor_system=self.donor, vendor="unused", odm="unused",
            overlay=self.overlay, props={}, workdir=os.path.join(self.d, "we"),
            out_super=None, super_size=128 << 20, group="qti_dynamic_partitions",
            appends={port95_build.PRODUCT_SEPOLICY: self.perm_cil},
            selinux_mode="enforcing", enforcing_cil=self.fix_cil, boot_img=boot, out_boot=out_boot,
        )
        img = m["partitions"]["system_a"]["image"]
        cil = subprocess.run(["debugfs", "-R", f"cat {port95_build.PRODUCT_SEPOLICY}", img], capture_output=True).stdout
        fc = subprocess.run(["debugfs", "-R", f"cat {port95_build.PLAT_FILE_CONTEXTS}", img], capture_output=True).stdout
        self.assertNotIn(b"(typepermissive", cil)
        self.assertIn(b"(allow product_t self (file (read)))", cil)
        self.assertIn(port95_build.ION_CONTEXT_LINE.encode(), fc)
        self.assertEqual(subprocess.run(["e2fsck", "-fn", img], capture_output=True).returncode, 0)
        if boot:
            self.assertEqual(m["boot"]["cmdline"], "enforcing=1")

    def test_enforcing_mode_refuses_typepermissive_cil_and_invalid_mode(self):
        with self.assertRaisesRegex(ValueError, "typepermissive"):
            port95_build.build(
                donor_system=self.donor, vendor="unused", odm="unused",
                overlay=self.overlay, props={}, workdir=os.path.join(self.d, "wb"),
                out_super=None, super_size=128 << 20, group="qti_dynamic_partitions",
                selinux_mode="enforcing", enforcing_cil=self.perm_cil,
            )
        with self.assertRaisesRegex(ValueError, "SELINUX_MODE"):
            port95_build.resolve_selinux_mode("disabled")
