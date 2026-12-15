"""OneUI95 Log Reporter: offline checks of manifest, privapp permissions, resources, sources,
build script, and the built APK when present ($LOG_REPORTER_APK, or artifacts/log-reporter/)."""
import glob, hashlib, os, re, subprocess, unittest, zipfile
from pathlib import Path
import xml.etree.ElementTree as ET

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
APP = os.path.join(ROOT, "tools", "log-reporter")
SRC = os.path.join(APP, "src", "com", "pipa", "port95", "logreporter")
RES = os.path.join(APP, "res")
A = "{http://schemas.android.com/apk/res/android}"
SECTIONS = ["00_summary.txt", "01_logcat_all.txt", "02_logcat_errors.txt", "03_dmesg.txt",
            "04_pstore_last_kmsg.txt", "05_avc_ksu_bpf_erofs.txt", "06_getprop.txt",
            "07_mounts_selinux_ksu.txt", "08_usb_battery_thermals.txt", "09_ps_services.txt",
            "10_packages_rro_display.txt", "11_dumpsys.txt"]
REQUIRED_PERMS = [
    "android.permission.READ_LOGS",
    "android.permission.DUMP",
    "android.permission.PACKAGE_USAGE_STATS",
]


def read(*parts):
    """Text of a file under tools/log-reporter/."""
    with open(os.path.join(APP, *parts), encoding="utf-8") as f:
        return f.read()


def code(text, marker):
    """Text without comment lines (those starting with marker), so comments may name what code avoids."""
    return "\n".join(l for l in text.splitlines() if not l.lstrip().startswith(marker))


def java_sources():
    """{file name: text} for every Java source of the app."""
    return {os.path.basename(p): Path(p).read_text(encoding="utf-8") for p in glob.glob(os.path.join(SRC, "*.java"))}


def find_apk():
    """Path of a built APK to check, or None when none has been pulled yet."""
    rel = os.path.join("artifacts", "log-reporter", "OneUI95-LogReporter.apk")
    res_git = subprocess.run(["git", "-C", ROOT, "rev-parse", "--path-format=absolute", "--git-common-dir"],
                             capture_output=True, text=True)
    common = res_git.stdout.strip()
    candidates = [os.environ.get("LOG_REPORTER_APK"), os.path.join(ROOT, rel),
                  common and os.path.join(os.path.dirname(common), rel)]
    return next((c for c in candidates if c and os.path.isfile(c)), None)


def contrast_ratio(fg_hex, bg_hex):
    """WCAG 2.x contrast ratio between two #RRGGBB hex colors."""
    def lum(h):
        vals = []
        for idx in (1, 3, 5):
            c = int(h[idx:idx + 2], 16) / 255.0
            vals.append(c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4)
        return 0.2126 * vals[0] + 0.7152 * vals[1] + 0.0722 * vals[2]
    l1, l2 = lum(fg_hex), lum(bg_hex)
    if l1 < l2:
        l1, l2 = l2, l1
    return (l1 + 0.05) / (l2 + 0.05)


class ManifestTest(unittest.TestCase):
    def setUp(self):
        self.root = ET.parse(os.path.join(APP, "AndroidManifest.xml")).getroot()

    def test_package_version_and_sdk_levels(self):
        self.assertEqual(self.root.get("package"), "com.pipa.port95.logreporter")
        self.assertEqual(self.root.get(A + "versionCode"), "3")
        self.assertEqual(self.root.get(A + "versionName"), "2.0")
        sdk = self.root.find("uses-sdk")
        self.assertEqual((sdk.get(A + "minSdkVersion"), sdk.get(A + "targetSdkVersion")), ("23", "29"))

    def test_privileged_permissions_and_allowlist_parity(self):
        manifest_perms = [el.get(A + "name") for el in self.root.findall("uses-permission")]
        self.assertEqual(manifest_perms, REQUIRED_PERMS)

        priv_xml = ET.parse(os.path.join(APP, "privapp-permissions-port95-logreporter.xml")).getroot()
        entry = priv_xml.find("privapp-permissions")
        self.assertIsNotNone(entry)
        self.assertEqual(entry.get("package"), "com.pipa.port95.logreporter")
        allowlisted = [el.get("name") for el in entry.findall("permission")]
        self.assertEqual(allowlisted, REQUIRED_PERMS)

    def test_application_theme_and_icon(self):
        app = self.root.find("application")
        self.assertEqual(app.get(A + "theme"), "@style/AppTheme")
        self.assertEqual(app.get(A + "icon"), "@drawable/ic_launcher")
        self.assertEqual(app.get(A + "allowBackup"), "false")

    def test_provider_is_private_with_uri_grants_and_matches_java_authority(self):
        provider = self.root.find("application/provider")
        self.assertEqual(provider.get(A + "name"), ".ZipProvider")
        self.assertEqual(provider.get(A + "exported"), "false")
        self.assertEqual(provider.get(A + "grantUriPermissions"), "true")
        self.assertIn('AUTHORITY = "%s"' % provider.get(A + "authorities"), java_sources()["ZipProvider.java"])

    def test_launcher_activity(self):
        activity = self.root.find("application/activity")
        self.assertEqual(activity.get(A + "name"), ".MainActivity")
        self.assertEqual([e.get(A + "name") for e in activity.iter() if e.tag in ("action", "category")],
                         ["android.intent.action.MAIN", "android.intent.category.LAUNCHER"])


class ResourcesTest(unittest.TestCase):
    def test_required_resource_files_exist(self):
        required = [
            "values/colors.xml", "values/styles.xml", "values/dimens.xml", "values/strings.xml",
            "values-night/colors.xml", "values-night/styles.xml", "values-in/strings.xml",
            "color/btn_primary_text.xml", "color/btn_secondary_text.xml",
            "drawable/bg_card.xml", "drawable/bg_button_primary.xml", "drawable/bg_button_secondary.xml",
            "drawable/bg_pill.xml", "drawable/bg_pill_ok.xml", "drawable/bg_console.xml",
            "drawable/progress_horizontal.xml", "drawable/ic_launcher.xml",
            "layout/activity_main.xml", "layout-sw600dp-land/activity_main.xml",
        ]
        for rel in required:
            with self.subTest(rel):
                self.assertTrue(os.path.isfile(os.path.join(RES, rel)), rel)

    def test_themes_inherit_material_light_and_dark_no_action_bar(self):
        light = ET.parse(os.path.join(RES, "values/styles.xml")).find("style[@name='AppTheme']")
        dark = ET.parse(os.path.join(RES, "values-night/styles.xml")).find("style[@name='AppTheme']")
        self.assertEqual(light.get("parent"), "@android:style/Theme.Material.Light.NoActionBar")
        self.assertEqual(dark.get("parent"), "@android:style/Theme.Material.NoActionBar")

    def test_layouts_share_required_view_ids_and_api23_safety(self):
        expected_ids = {"status_pill", "zip_status", "step_status", "progress_bar", "btn_collect",
                        "btn_share", "btn_save", "row_root_toggle", "switch_root",
                        "console_scroll", "console_text"}
        for rel in ("layout/activity_main.xml", "layout-sw600dp-land/activity_main.xml"):
            text = Path(os.path.join(RES, rel)).read_text(encoding="utf-8")
            with self.subTest(rel):
                found_ids = set(re.findall(r'@\+id/([a-z0-9_]+)', text))
                self.assertEqual(found_ids, expected_ids)
                self.assertNotIn("paddingHorizontal", text)
                self.assertNotIn("paddingVertical", text)
                self.assertNotIn("layout_marginHorizontal", text)
                self.assertNotIn("layout_marginVertical", text)

    def test_strings_en_and_in_have_exact_key_parity_and_no_em_dashes(self):
        en = {el.get("name"): el.text or "" for el in ET.parse(os.path.join(RES, "values/strings.xml")).findall("string")}
        ind = {el.get("name"): el.text or "" for el in ET.parse(os.path.join(RES, "values-in/strings.xml")).findall("string")}
        self.assertEqual(set(en.keys()), set(ind.keys()))
        self.assertGreaterEqual(len(en), 20)
        for lang, table in (("en", en), ("in", ind)):
            for k, v in table.items():
                with self.subTest(lang=lang, key=k):
                    self.assertTrue(v.strip(), f"empty string {lang}/{k}")
                    self.assertNotIn("\u2014", v)
        self.assertNotEqual(en["btn_collect"], ind["btn_collect"])
        self.assertNotEqual(en["root_toggle_title"], ind["root_toggle_title"])

    def test_light_and_dark_contrast_meets_wcag_aa(self):
        for rel in ("values/colors.xml", "values-night/colors.xml"):
            c = {el.get("name"): el.text.strip() for el in ET.parse(os.path.join(RES, rel)).findall("color")}
            pairings = [
                ("text_primary/bg_card", c["text_primary"], c["bg_card"], 4.5),
                ("text_primary/bg_window", c["text_primary"], c["bg_window"], 4.5),
                ("text_secondary/bg_card", c["text_secondary"], c["bg_card"], 4.5),
                ("text_on_primary/accent_primary", c["text_on_primary"], c["accent_primary"], 4.5),
                ("text_primary/bg_secondary_btn", c["text_primary"], c["bg_secondary_btn"], 4.5),
                ("btn_disabled_text/btn_disabled_bg", c["btn_disabled_text"], c["btn_disabled_bg"], 4.5),
                ("status_ok_fg/status_ok_bg", c["status_ok_fg"], c["status_ok_bg"], 4.5),
                ("status_warn_fg/status_warn_bg", c["status_warn_fg"], c["status_warn_bg"], 4.5),
                ("text_console/bg_console", c["text_console"], c["bg_console"], 4.5),
                ("border_card/bg_window", c["border_card"], c["bg_window"], 3.0),
                ("border_console/bg_card", c["border_console"], c["bg_card"], 3.0),
            ]
            for name, fg, bg, minimum in pairings:
                with self.subTest(theme=rel, pairing=name):
                    self.assertGreaterEqual(contrast_ratio(fg, bg), minimum)


class SourceTest(unittest.TestCase):
    def setUp(self):
        self.src = java_sources()
        self.collector = code(self.src["LogCollector.java"], "//")
        self.ui = code(self.src["MainActivity.java"], "//")

    def test_only_framework_and_jdk_imports(self):
        for name, text in self.src.items():
            for imp in re.findall(r"^import (\S+);", text, re.M):
                with self.subTest(name, imp=imp):
                    self.assertRegex(imp, r"^(android|java)\.")

    def test_collector_is_pure_java_for_host_smoke_test(self):
        self.assertNotIn("import android", self.collector)

    def test_sections_in_required_order(self):
        self.assertEqual(re.findall(r'\{"(\d\d_[a-z0-9_]+\.txt)"', self.collector), SECTIONS)

    def test_required_commands_present(self):
        for cmd in ("logcat -b all -d -v threadtime", "'*:E'", "dmesg -T || dmesg",
                    "logcat -b kernel -d -v threadtime", "/sys/fs/pstore/*",
                    "/proc/last_kmsg", "avc:|denied|sukisu|ksu|erofs|bpf|traced", '"getprop"',
                    "cat /proc/mounts", "/proc/self/attr/current",
                    "ls -la /data/adb /data/adb/ksu /data/adb/ksu/temporary-root /data/adb/modules*",
                    "/config/usb_gadget", "/sys/class/power_supply/*/*", "/sys/class/thermal/thermal_zone*/*",
                    "ps -A", "grep init.svc", "service list", "pm list packages -f -U", "cmd overlay list",
                    "wm size", "wm density", "dumpsys dropbox --print",
                    "dumpsys dropbox --print system_server_crash", "dumpsys dropbox --print system_app_crash",
                    "ls -l /data/tombstones", '"dumpsys overlay"', '"cmd overlay dump"',
                    "dumpsys package com.port95.pipa.privacy.rro", "ls -l /system/product/overlay /data/resource-cache",
                    "cat /config/usb_gadget/g1/configs/b.1/strings/0x409/configuration",
                    "ls -l /config/usb_gadget/g1/configs/b.1", "logcat -b all -G", "logcat -L",
                    "/data/local/tmp/boot", "getprop sys.boot_completed", "display_density_forced",
                    "dumpsys usb", "dumpsys battery", "dumpsys display", "dumpsys window displays",
                    "dumpsys activity top", "uname -a", "getenforce", "ksud", "boot.?control",
                    "getprop ro.build.fingerprint", "getprop traced.relay_producer_port"):
            with self.subTest(cmd):
                self.assertIn(cmd, self.collector)

    def test_invalid_activity_crashes_command_removed(self):
        self.assertNotIn("dumpsys activity crashes", self.collector)

    def test_command_output_is_sanitized_text(self):
        self.assertIn("copyText(in, out);", self.collector)
        self.assertIn('"\\\\x%02x"', self.collector)

    def test_never_reads_ksu_secrets(self):
        self.assertNotIn("state.key", self.collector)
        self.assertNotRegex(self.collector, r"(cat|head|tail|cp|tar|dd)[^\"]*/data/adb")

    def test_option_a_non_root_default_with_optional_try_root_and_typed_listener(self):
        self.assertIn("return collect(false);", self.collector)
        self.assertIn("File collect(boolean tryRoot)", self.collector)
        self.assertIn("if (tryRoot)", self.collector)
        self.assertIn("system_privileged", self.collector)
        self.assertIn('"skipped"', self.collector)
        self.assertIn('root ? "su" : "sh", "-c"', self.collector)
        self.assertIn("----- exit=$?", self.collector)
        self.assertIn("su_probe_exit=", self.collector)
        self.assertIn('ZIP_PREFIX = "pipa-oneui95-logs-"', self.collector)
        self.assertIn("yyyyMMdd-HHmmss", self.collector)
        for cb in ("onStart(", "onRootResult(", "onSection(", "onZipReady(", "onDownloadCopy("):
            with self.subTest(cb):
                self.assertIn(cb, self.collector)
                self.assertIn(cb, self.ui)
        # No hardcoded Indonesian prose inside Java sources (must come from XML resources).
        for word in ("Kumpulkan", "Bagikan", "Simpan Ke", "Cek root", "Tanpa root", "Disalin ke"):
            self.assertNotIn(word, self.collector)
            self.assertNotIn(word, self.ui)

    def test_ui_permissions_resources_and_share_flow(self):
        for symbol in ("R.layout.activity_main", "Manifest.permission.READ_LOGS", "Manifest.permission.DUMP",
                       "checkSelfPermission(", "ProgressBar", "Switch", "Intent.ACTION_SEND",
                       "FLAG_GRANT_READ_URI_PERMISSION", "ACTION_CREATE_DOCUMENT", "new Thread(",
                       "collect(tryRoot)"):
            with self.subTest(symbol):
                self.assertIn(symbol, self.ui)
        self.assertIn('MIME = "application/zip"', self.src["ZipProvider.java"])

    def test_provider_serves_only_report_names_read_only(self):
        provider = self.src["ZipProvider.java"]
        self.assertIn('\\\\d{8}-\\\\d{6}\\\\.zip"', provider)
        self.assertIn("MODE_READ_ONLY", provider)
        self.assertIn("getPathSegments().size() == 1", provider)


class BuildScriptTest(unittest.TestCase):
    def setUp(self):
        self.script = code(read("build_vps.sh"), "#")

    def test_shell_syntax(self):
        subprocess.run(["bash", "-n", os.path.join(APP, "build_vps.sh")], check=True)

    def test_toolchain_signing_and_checks(self):
        for text in ('aapt package -f -m -J "$OUT/gen"', '"$OUT/gen"',
                     "platforms/android-23/android.jar", "-source 8 -target 8", "dalvik-exchange",
                     "--min-sdk-version=23", "aapt package -f -M", "--v1-signing-enabled true",
                     "--v2-signing-enabled true", "--v3-signing-enabled true", "apksigner verify --verbose",
                     "aapt dump badging", "classes.dex AndroidManifest.xml resources.arsc",
                     "MAX_BYTES=$((1024 * 1024))", "log-reporter-build", "sha256sum", "--selftest",
                     "decode(\"utf-8\")", "mode=system_privileged", "su_probe_exit=skipped"):
            with self.subTest(text):
                self.assertIn(text, self.script)

    def test_never_touches_devices_or_other_build_trees(self):
        for word in ("adb ", "fastboot", "out-ksureboot", "oneui9.5-pipa/src", "gradle"):
            with self.subTest(word):
                self.assertNotIn(word, self.script)


@unittest.skipUnless(find_apk(), "no built APK found")
class ApkTest(unittest.TestCase):
    def setUp(self):
        self.apk = find_apk()

    def test_entries_and_size(self):
        with zipfile.ZipFile(self.apk) as zf:
            names = zf.namelist()
        for entry in ("classes.dex", "AndroidManifest.xml", "resources.arsc",
                      "res/layout/activity_main.xml"):
            with self.subTest(entry):
                self.assertIn(entry, names)
        self.assertTrue(
            any(re.match(r"res/layout-sw600dp-land(-v\d+)?/activity_main\.xml$", n) for n in names),
            f"missing sw600dp-land layout in {names}",
        )
        self.assertLess(os.path.getsize(self.apk), 1 << 20)

    def test_sha256sums_matches_when_present(self):
        sums = os.path.join(os.path.dirname(self.apk), "SHA256SUMS")
        self.assertTrue(os.path.isfile(sums), "missing SHA256SUMS next to APK")
        with open(sums, encoding="utf-8") as f, open(self.apk, "rb") as apk:
            self.assertEqual(f.read().split()[0], hashlib.sha256(apk.read()).hexdigest())


if __name__ == "__main__":
    unittest.main()
