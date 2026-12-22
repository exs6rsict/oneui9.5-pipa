"""Offline regression checks for the A24 same-size DEX patches."""
import io
from pathlib import Path
import struct
import subprocess
import sys
import unittest
import zipfile

OPTIONB = Path(__file__).resolve().parents[1] / "work/port95/optionb"
if not (OPTIONB / "patch_dex_a23.py").is_file():
    raise unittest.SkipTest("local Option B patch scripts are absent")
sys.path.insert(0, str(OPTIONB))
import patch_dex_a23 as dex
import patch_framework_a24 as framework
import patch_services_a24 as services
import patch_storage_apps_a24 as apps

ROOT = OPTIONB.parents[2]
IMAGE = ROOT / "artifacts/boot-attempt-23/system_a.img"
DUMP = ROOT / "work/port95/tools/root/usr/bin/dump.erofs"
PATCHED = OPTIONB / "a24/patched"


def code_item(instructions, registers=8):
    code = 112
    data = bytearray(code + 16 + len(instructions))
    data[:8] = b"dex\n039\0"
    struct.pack_into("<III", data, 32, len(data), code, 0x12345678)
    struct.pack_into("<HHHHII", data, code, registers, 0, 4, 0, 0, len(instructions)//2)
    data[code+16:] = instructions
    dex.headers(data, repair=True)
    return bytes(data), code


class WideOpcodeTest(unittest.TestCase):
    def test_new_wide_opcodes_and_register_pairs(self):
        for raw in ("1000", "18000000000000000000", "19000040", "53010000", "5a010000",
                    "8310", "8b10", "9b000204", "9c000204", "9d000204",
                    "bc20", "bd20", "c320"):
            with self.subTest(raw=raw):
                data, code = code_item(bytes.fromhex(raw))
                self.assertEqual(list(dex.code_check(data, code)), [0])
        for raw in ("1007", "18070000000000000000", "19070040", "53770000", "5a770000",
                    "8307", "8b70", "9b070204", "9c000704", "9d000207",
                    "bc70", "bd07", "c307"):
            with self.subTest(raw=raw):
                data, code = code_item(bytes.fromhex(raw))
                with self.assertRaises(AssertionError):
                    dex.code_check(data, code)

    def test_const_wide_literal_is_not_a_branch_target(self):
        data, code = code_item(bytes.fromhex("28041800123456789abcdef00e00"))
        with self.assertRaises(AssertionError):
            dex.code_check(data, code)


class ArchivePatchTest(unittest.TestCase):
    def setUp(self):
        self.original, self.code = code_item(bytes.fromhex("12100f00"))
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, "w") as archive:
            archive.writestr("classes.dex", self.original)
            archive.writestr("classes2.dex", self.original)
        unsigned = stream.getvalue()
        with zipfile.ZipFile(io.BytesIO(unsigned)) as archive:
            central = archive.start_dir
        pair = struct.pack("<QI", 8, 0x12345678) + b"test"
        block = struct.pack("<Q", len(pair)+24) + pair + struct.pack("<Q", len(pair)+24) + b"APK Sig Block 42"
        signed = bytearray(unsigned[:central]+block+unsigned[central:])
        struct.pack_into("<I", signed, signed.rindex(b"PK\x05\x06")+16, central+len(block))
        self.archive = bytes(signed)
        self.sig = dex.sha(block)
        self.methods = {self.code: dex.sha(self.original[self.code:])}
        self.edits = [(self.code+16, bytes.fromhex("1210"), bytes.fromhex("1200"))]

    def test_named_entry_and_signing_block(self):
        patched = dex.patch(self.archive, dex.sha(self.archive), dex.sha(self.original),
                            self.sig, self.methods, self.edits, entry_name="classes2.dex")
        dex.check(patched, self.sig, self.methods, self.edits, entry_name="classes2.dex")
        with zipfile.ZipFile(io.BytesIO(patched)) as archive:
            self.assertIsNone(archive.testzip())
            self.assertEqual(archive.read("classes.dex"), self.original)
            self.assertEqual(dex.signature(archive, patched), self.sig)
        self.assertEqual(len(patched), len(self.archive))

    def test_input_dex_method_and_anchor_mismatch(self):
        valid = (dex.sha(self.archive), dex.sha(self.original), self.sig, self.methods, self.edits)
        for index, bad in ((0, "0"*64), (1, "0"*64), (2, "0"*64),
                           (3, {self.code: "0"*64}), (4, [(self.code+16, b"xx", b"yy")])):
            with self.subTest(index=index):
                args = list(valid)
                args[index] = bad
                with self.assertRaises(AssertionError):
                    dex.patch(self.archive, *args)

    def test_default_entry_is_backward_compatible(self):
        patched = dex.patch(self.archive, dex.sha(self.archive), dex.sha(self.original),
                            self.sig, self.methods, self.edits)
        dex.check(patched, self.sig, self.methods, self.edits)
        with zipfile.ZipFile(io.BytesIO(patched)) as archive:
            self.assertEqual(archive.read("classes2.dex"), self.original)


def storage_result(edit, raw, registers):
    """Interpret the audited arithmetic blocks with statfs and roundStorageSize inputs."""
    units = struct.unpack(f"<{len(edit)//2}H", edit)
    regs = list(registers)
    pc = 0
    result = None
    for _ in range(500):
        word = units[pc]
        op, hi = word & 0xff, word >> 8
        a, b = hi & 0xf, hi >> 4
        if op in (0x71, 0x6e):
            method = units[pc+1]
            if method == 8544:
                result = raw - 6_510_247_936
            elif method == 8572:
                result = 6_510_247_936
            elif method == 62709:
                result = regs[units[pc+2] & 0xf]
            elif method == 8625:
                result = 1 << (regs[units[pc+2] & 0xf]-1).bit_length()
            else:
                raise AssertionError(hex(method))
            pc += 3
        elif op in (0x0b, 0x0c):
            regs[hi] = result
            pc += 1
        elif op == 0x04:
            regs[a] = regs[b]
            pc += 1
        elif op == 0x12:
            regs[a] = b if b < 8 else b-16
            pc += 1
        elif op == 0x17:
            regs[hi] = struct.unpack("<i", struct.pack("<HH", *units[pc+1:pc+3]))[0]
            pc += 3
        elif op in (0xbb, 0xc3):
            regs[a] = regs[a] + regs[b] if op == 0xbb else regs[a] << (regs[b] & 63)
            pc += 1
        elif op in (0x31, 0x9c):
            lhs, rhs = regs[units[pc+1] & 0xff], regs[units[pc+1] >> 8]
            regs[hi] = (lhs > rhs) - (lhs < rhs) if op == 0x31 else lhs-rhs
            pc += 2
        elif op in (0x3b, 0x3d):
            take = regs[hi] >= 0 if op == 0x3b else regs[hi] <= 0
            delta = struct.unpack("<h", struct.pack("<H", units[pc+1]))[0]
            pc += delta if take else 2
        elif op == 0x28:
            pc += hi if hi < 128 else hi-256
        elif op == 0x10:
            return regs[hi]
        else:
            raise AssertionError((pc, hex(op)))
    raise AssertionError("storage arithmetic did not return")


class StorageArithmeticTest(unittest.TestCase):
    def test_storage_edits_return_expected_totals(self):
        for raw, settings, app in (
            (148_451_786_752, 148_451_786_752, 148_451_786_752),
            (248_915_877_888, 274_877_906_944, 256_000_000_000),
            (122_184_982_528, 137_438_953_472, 128_000_000_000),
            (228_915_877_888, 274_877_906_944, 256_000_000_000),
            (218_915_877_888, 218_915_877_888, 256_000_000_000),
            (203_915_877_888, 203_915_877_888, 203_915_877_888),
            (204_800_000_000, 204_800_000_000, 256_000_000_000),
            (204_799_999_999, 204_799_999_999, 204_799_999_999),
        ):
            with self.subTest(raw=raw):
                self.assertEqual(storage_result(services.E1_EDITS[0][2], raw, [0]*10), settings)
                regs = [0]*10
                regs[2], regs[4] = 1_000_000_000, raw
                self.assertEqual(storage_result(apps.E2_EDITS[0][2], raw, regs), app)
                regs = [0]*10
                regs[3] = raw
                self.assertEqual(storage_result(apps.E3_EDITS[0][2], raw, regs), app)


@unittest.skipUnless(IMAGE.is_file() and DUMP.is_file(), "A23 image or EROFS reader absent")
class PinnedPatchTest(unittest.TestCase):
    def patch_archive(self, path, patch, check, input_sha, output_sha, signature):
        original = subprocess.check_output([str(DUMP), "--cat", "--path=/system/"+path, str(IMAGE)])
        self.assertEqual(dex.sha(original), input_sha)
        output = patch(original)
        self.assertEqual(dex.sha(output), output_sha)
        self.assertEqual(len(output), len(original))
        check(output)
        with zipfile.ZipFile(io.BytesIO(original)) as before, zipfile.ZipFile(io.BytesIO(output)) as after:
            self.assertIsNone(after.testzip())
            self.assertEqual(dex.signature(before, original), signature)
            self.assertEqual(dex.signature(after, output), signature)
            self.assertEqual(before.start_dir, after.start_dir)
            if signature:
                size = struct.unpack_from("<Q", original, before.start_dir-24)[0]
                start = before.start_dir-size-8
                self.assertEqual(original[start:before.start_dir], output[start:after.start_dir])
        staged = PATCHED / Path(path).name
        if staged.is_file():
            self.assertEqual(dex.sha(staged.read_bytes()), output_sha)
        return output

    def test_services_mpsm_and_e1(self):
        output = self.patch_archive("framework/services.jar", services.patch, services.check,
                                    services.IN_SHA, services.OUT_SHA, None)
        with zipfile.ZipFile(io.BytesIO(output)) as archive:
            data = archive.read("classes.dex")
            instructions = dex.code_check(data, services.MPSM_CODE)
            self.assertEqual(instructions[497], (0x71, [0]))
            self.assertEqual(instructions[500], (0x0a, [13]))
            self.assertEqual(dex.Dex(data).method(0x4b09),
                             ("Lcom/android/internal/util/CollectionUtils;", "size"))
            self.assertEqual(len(dex.code_check(archive.read("classes2.dex"), services.E1_CODE)), 47)

    def test_framework_gboard_and_null_safe_size(self):
        output = self.patch_archive("framework/framework.jar", framework.patch, framework.check,
                                    framework.IN_SHA, framework.OUT_SHA, None)
        with zipfile.ZipFile(io.BytesIO(output)) as archive:
            data = archive.read("classes.dex")
        instructions = dex.code_check(data, framework.CODE)
        self.assertEqual(instructions[0x13], (0, []))
        self.assertEqual(instructions[0x14], (0, []))
        callee = 0x1fe60d4
        dex.code_check(data, callee)
        self.assertEqual(data[callee+16:callee+34], bytes.fromhex("38000700721074e800000a000f0012000f00"))
        # Null branches directly to const/4 v0, 0 and return v0.
        self.assertEqual(struct.unpack_from("<H", data, callee+18)[0], 7)
        self.assertEqual(data[callee+30:callee+34], bytes.fromhex("12000f00"))

    def test_smartmanager_e2_signing_and_zip(self):
        self.patch_archive("priv-app/SmartManager_v5/SmartManager_v5.apk", apps.patch_smartmanager,
                           apps.check_smartmanager, apps.SMART_IN_SHA, apps.SMART_OUT_SHA, apps.SMART_SIG)

    def test_myfiles_e3_signing_and_zip(self):
        self.patch_archive("priv-app/SecMyFiles2020/SecMyFiles2020.apk", apps.patch_myfiles,
                           apps.check_myfiles, apps.FILES_IN_SHA, apps.FILES_OUT_SHA, apps.FILES_SIG)

    def test_patchers_reject_foreign_inputs(self):
        for patch in (services.patch, framework.patch, apps.patch, apps.patch_smartmanager, apps.patch_myfiles):
            with self.subTest(patch=patch.__module__+"."+patch.__name__):
                with self.assertRaises(AssertionError):
                    patch(b"wrong input")
