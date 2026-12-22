import struct
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import abi_gate as g  # noqa: E402


def elf(cls64, needed, machine=None):
    """Minimal ELF: one PT_LOAD over the file, one PT_DYNAMIC with DT_NEEDED and DT_STRTAB."""
    machine = machine if machine is not None else (183 if cls64 else 40)
    ehsz, phsz = (64, 56) if cls64 else (52, 32)
    strtab = b"\0" + b"".join(n.encode() + b"\0" for n in needed)
    offs, o = [], 1
    for n in needed:
        offs.append(o)
        o += len(n) + 1
    dyn_off = ehsz + 2 * phsz
    word = "Q" if cls64 else "I"
    dyn = b"".join(struct.pack("<" + word * 2, 1, x) for x in offs)
    str_off = dyn_off + len(dyn) + 2 * struct.calcsize("<" + word * 2)
    dyn += struct.pack("<" + word * 2, 5, str_off) + struct.pack("<" + word * 2, 0, 0)
    total = dyn_off + len(dyn) + len(strtab)
    ident = b"\x7fELF" + bytes([2 if cls64 else 1, 1, 1]) + bytes(9)
    if cls64:
        eh = ident + struct.pack("<HHIQQQIHHHHHH", 3, machine, 1, 0, ehsz, 0, 0, ehsz, phsz, 2, 0, 0, 0)
        ph = struct.pack("<IIQQQQQQ", 1, 5, 0, 0, 0, total, total, 0x1000)
        ph += struct.pack("<IIQQQQQQ", 2, 6, dyn_off, dyn_off, dyn_off, len(dyn), len(dyn), 8)
    else:
        eh = ident + struct.pack("<HHIIIIIHHHHHH", 3, machine, 1, 0, ehsz, 0, 0, ehsz, phsz, 2, 0, 0, 0)
        ph = struct.pack("<IIIIIIII", 1, 0, 0, 0, total, total, 5, 0x1000)
        ph += struct.pack("<IIIIIIII", 2, dyn_off, dyn_off, dyn_off, len(dyn), len(dyn), 6, 4)
    return eh + ph + dyn + strtab


class PropsTest(unittest.TestCase):
    def test_later_file_wins_and_empty_value_counts(self):
        props = g.effective_props([
            ("/system/build.prop", "ro.product.cpu.abilist32=armeabi-v7a,armeabi\n"),
            ("/vendor/default.prop", "ro.zygote=zygote64_32\n# ro.zygote=zygote32\n"),
            ("/product/etc/build.prop", "ro.zygote=zygote64\nro.product.cpu.abilist32=\n"),
        ])
        self.assertEqual(props["ro.zygote"], "zygote64")
        self.assertEqual(props["ro.product.cpu.abilist32"], "")

    def test_prop_import_fails(self):
        with self.assertRaisesRegex(g.GateError, "import"):
            g.effective_props([("/vendor/build.prop", "import /vendor/odm.prop\n")])

    def test_zygote64_32_needs_both_abis(self):
        self.assertEqual(g.zygote_abis({"ro.zygote": "zygote64_32", "ro.product.cpu.abilist": "arm64-v8a,armeabi-v7a",
                                        "ro.product.cpu.abilist32": "armeabi-v7a"}), ["arm64", "arm"])
        with self.assertRaisesRegex(g.GateError, "abilist32"):
            g.zygote_abis({"ro.zygote": "zygote64_32", "ro.product.cpu.abilist": "arm64-v8a",
                           "ro.product.cpu.abilist32": ""})

    def test_zygote64_forbids_32bit_abis(self):
        self.assertEqual(g.zygote_abis({"ro.zygote": "zygote64", "ro.product.cpu.abilist": "arm64-v8a",
                                        "ro.product.cpu.abilist32": ""}), ["arm64"])
        with self.assertRaisesRegex(g.GateError, "abilist32"):
            g.zygote_abis({"ro.zygote": "zygote64", "ro.product.cpu.abilist": "arm64-v8a",
                           "ro.product.cpu.abilist32": "armeabi-v7a"})
        with self.assertRaisesRegex(g.GateError, "armeabi"):
            g.zygote_abis({"ro.zygote": "zygote64", "ro.product.cpu.abilist": "arm64-v8a,armeabi-v7a",
                           "ro.product.cpu.abilist32": ""})

    def test_missing_or_unknown_zygote_fails(self):
        for value in (None, "", "zygote99"):
            props = {} if value is None else {"ro.zygote": value}
            with self.assertRaises(g.GateError):
                g.zygote_abis(props)


class ElfTest(unittest.TestCase):
    def test_parse_64_and_32(self):
        self.assertEqual(g.parse_elf(elf(True, ["libc.so", "libfoo.so"])), (64, 183, ["libc.so", "libfoo.so"]))
        self.assertEqual(g.parse_elf(elf(False, ["libbar.so"])), (32, 40, ["libbar.so"]))

    def test_not_elf(self):
        with self.assertRaises(g.GateError):
            g.parse_elf(b"/apex/com.android.runtime/lib64/bionic/libc.so")


class PublicLibrariesTest(unittest.TestCase):
    def test_flags(self):
        text = "# c\nlibandroid.so\nlibonly64.so 64\nlibonly32.so 32\nlibnp.so nopreload\n\n"
        self.assertEqual(g.public_libraries(text, "arm"), [("libandroid.so", True), ("libonly32.so", True),
                                                          ("libnp.so", False)])
        self.assertEqual([n for n, _ in g.public_libraries(text, "arm64")], ["libandroid.so", "libonly64.so", "libnp.so"])


class ClosureTest(unittest.TestCase):
    def index(self):
        lib = g.Lib
        return {
            "arm": {
                "libandroid.so": lib("/system/lib/libandroid.so", 32, 40, ["libc.so", "libtether.so"]),
                "libc.so": lib("apex:com.android.runtime/lib/bionic/libc.so", 32, 40, []),
                "libwrong.so": lib("/system/lib/libwrong.so", 64, 183, []),
            },
            "arm64": {
                "libandroid.so": lib("/system/lib64/libandroid.so", 64, 183, ["libc.so", "libtether.so"]),
                "libc.so": lib("apex:com.android.runtime/lib64/bionic/libc.so", 64, 183, []),
                "libtether.so": lib("apex:com.android.tethering/lib64/libtether.so", 64, 183, ["libc.so"]),
            },
        }

    def test_green_when_all_resolve(self):
        self.assertEqual(g.closure("arm64", [("public.libraries.txt", "libandroid.so", True)], self.index()), [])

    def test_missing_dep_names_abi_chain_and_other_abi(self):
        errs = g.closure("arm", [("public.libraries.txt", "libandroid.so", True)], self.index())
        self.assertEqual(len(errs), 1)
        e = errs[0]
        for part in ("abi=arm", "preload", "public.libraries.txt(libandroid.so)->libandroid.so",
                     "missing=libtether.so", "arm64 apex:com.android.tethering"):
            self.assertIn(part, e)

    def test_wrong_elf_class_fails(self):
        errs = g.closure("arm", [("root", "libwrong.so", False)], self.index())
        self.assertTrue(any("ELF" in e and "libwrong.so" in e and "nopreload" in e for e in errs), errs)

    def test_missing_root(self):
        errs = g.closure("arm", [("root", "libnone.so", True)], self.index())
        self.assertTrue(errs and "missing=libnone.so" in errs[0])


if __name__ == "__main__":
    unittest.main()
