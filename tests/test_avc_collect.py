"""AVC denial collection: kernel audit records from dmesg and logcat, deduplicated, grouped per rule tuple."""
import os, sys, tempfile, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import avc_collect

DMESG = """\
[    2.891053] audit: type=1400 audit(62152578.743:3): avc:  denied  { mounton } for  pid=1 comm="init" path="/vendor/etc" dev="dm-3" ino=768 scontext=u:r:init:s0 tcontext=u:object_r:vendor_configs_file:s0 tclass=dir permissive=1
[    2.901601] audit: type=1400 audit(62152578.755:4): avc:  denied  { read } for  pid=568 comm="init" name="u:object_r:default_prop:s0" dev="tmpfs" ino=1196 scontext=u:r:vendor_init:s0 tcontext=u:object_r:default_prop:s0 tclass=file permissive=1
[    2.901603] audit: type=1400 audit(62152578.755:5): avc:  denied  { open getattr } for  pid=568 comm="init" path="/dev/__properties__/u:object_r:default_prop:s0" dev="tmpfs" ino=1196 scontext=u:r:vendor_init:s0 tcontext=u:object_r:default_prop:s0 tclass=file permissive=1
[    5.326050] kauditd_printk_skb: 174 callbacks suppressed
"""
# the same kernel record forwarded by logd.klogd, plus one record only logcat has
LOGCAT = """\
12-21 15:36:18.759     0     0 I audit   : type=1400 audit(62152578.755:4): avc:  denied  { read } for  pid=568 comm="init" name="u:object_r:default_prop:s0" dev="tmpfs" ino=1196 scontext=u:r:vendor_init:s0 tcontext=u:object_r:default_prop:s0 tclass=file permissive=1
12-21 15:36:30.001     0     0 I audit   : type=1400 audit(62152590.100:900): avc:  denied  { read } for  pid=900 comm="hal" name="x" dev="tmpfs" ino=5 scontext=u:r:vendor_init:s0 tcontext=u:object_r:default_prop:s0 tclass=file permissive=1
12-21 15:36:30.002  1000  1000 I chatty  : uid=1000 not an avc line
"""


class CollectTest(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(__import__("shutil").rmtree, self.d)
        self.files = []
        for name, text in (("dmesg.txt", DMESG), ("logcat.txt", LOGCAT)):
            p = os.path.join(self.d, name)
            with open(p, "w") as f:
                f.write(text)
            self.files.append(p)

    def test_groups_unique_records_per_source_target_class_with_merged_perms(self):
        r = avc_collect.collect(self.files)
        self.assertEqual(r["records"], 4)  # 5 avc lines, one is the klogd copy of serial :4
        self.assertEqual(r["suppressed"], {self.files[0]: 174})  # per file: captures overlap, a sum double-counts
        got = {(t["source"], t["target"], t["class"]): t for t in r["tuples"]}
        self.assertEqual(sorted(got), [("init", "vendor_configs_file", "dir"),
                                       ("vendor_init", "default_prop", "file")])
        prop = got[("vendor_init", "default_prop", "file")]
        self.assertEqual(prop["perms"], ["getattr", "open", "read"])
        self.assertEqual(prop["count"], 3)
        self.assertEqual(prop["comms"], ["hal", "init"])
        self.assertEqual(prop["evidence"], f"{self.files[0]}:2")  # first sighting, file:line
        self.assertEqual(prop["permissive"], [1])

    def test_unparseable_avc_line_is_reported_not_dropped(self):
        p = os.path.join(self.d, "bad.txt")
        with open(p, "w") as f:
            f.write("audit(1.0:1): avc:  denied  { read } for scontext=garbage\n")
        self.assertEqual(avc_collect.collect([p])["unparsed"], [f"{p}:1"])


if __name__ == "__main__":
    unittest.main()
