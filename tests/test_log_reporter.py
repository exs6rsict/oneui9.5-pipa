"""OneUI95 Log Reporter: offline checks of manifest, privapp permissions, resources, sources,
build script, and the built APK when present ($LOG_REPORTER_APK, or artifacts/log-reporter/)."""
import glob, hashlib, importlib.util, os, re, shutil, stat, subprocess, tempfile, unittest, zipfile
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
        self.assertEqual(self.root.get(A + "versionCode"), "5")
        self.assertEqual(self.root.get(A + "versionName"), "2.2")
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

    def _array_block(self, name):
        m = re.search(rf"static final String\[\]\[\] {name} = \{{(.*?)\n    \}};", self.collector, re.S)
        self.assertIsNotNone(m, f"missing {name}")
        return m.group(1)

    def test_sections_in_required_order(self):
        self.assertIn("SECTIONS = ROOT_SECTIONS;", self.collector)
        self.assertIn("sectionsForMode(boolean root)", self.collector)
        for name in ("NON_ROOT_SECTIONS", "ROOT_SECTIONS"):
            with self.subTest(name=name):
                self.assertEqual(re.findall(r'\{"(\d\d_[a-z0-9_]+\.txt)"', self._array_block(name)), SECTIONS)

    def test_non_root_sections_clean_and_complete(self):
        non_root = self._array_block("NON_ROOT_SECTIONS")
        # Strip the section entry filenames ("03_dmesg.txt") before checking command text for "dmesg".
        commands_only = re.sub(r'\{"\d\d_[a-z0-9_]+\.txt",', "{", non_root)
        self.assertIsNone(re.search(r'"getprop(?:\s*\|[^"]*)?"', commands_only), "bare getprop in NON_ROOT_SECTIONS")
        for forbidden in ("getprop |", "/config/usb_gadget", "/sys/fs/pstore", "/proc/last_kmsg",
                          "/data/adb", "/sys/class/", "/data/tombstones", "/proc/mounts",
                          "dmesg", "ps -A", "service list"):
            with self.subTest(forbidden=forbidden):
                self.assertNotIn(forbidden, commands_only)

        named_props = (
            "ro.build.fingerprint", "ro.system.build.fingerprint", "ro.build.display.id",
            "ro.build.characteristics", "ro.sf.lcd_density", "ro.carrier",
            "ro.csc.sales_code", "ro.csc.countryiso_code", "ro.secure", "ro.debuggable",
            "ro.adb.secure", "sys.boot_completed", "ro.boot.slot_suffix", "ro.boottime.init",
            "sys.usb.config", "sys.usb.state", "persist.sys.usb.config",
            "persist.vendor.usb.config", "persist.traced.enable", "persist.logd.audit.rate",
            "init.svc.adbd", "init.svc.surfaceflinger", "init.svc.audioserver",
        )
        for key in named_props:
            with self.subTest(prop=key):
                self.assertIn(f"getprop {key}", non_root)

        for cmd in ("getenforce", '"id"', "uname -a", "date -u", '"date"',
                    "logcat -b all -g", "logcat -b all -d -v threadtime", "logcat -b all -G 16M",
                    "logcat -b all -d -v threadtime '*:E'", "logcat -b kernel -d -v threadtime",
                    "logcat -L -b all -d -v threadtime", "wm density", "wm size",
                    "settings get secure display_density_forced", "dumpsys display",
                    "dumpsys window displays", "dumpsys usb", "dumpsys battery",
                    "dumpsys thermalservice", "dumpsys audio", "dumpsys media.audio_flinger",
                    "dumpsys activity top", "dumpsys dropbox --print system_server_crash",
                    "dumpsys dropbox --print system_app_crash", "pm list packages -f -U",
                    "cmd overlay list", "cmd overlay dump", "dumpsys overlay",
                    "dumpsys package com.port95.pipa.privacy.rro", "[root required]"):
            with self.subTest(cmd=cmd):
                self.assertIn(cmd, non_root)

    def test_required_commands_present(self):
        root_block = self._array_block("ROOT_SECTIONS")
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
                    "dumpsys usb", "dumpsys battery", "dumpsys thermalservice", "dumpsys audio",
                    "dumpsys media.audio_flinger", "dumpsys display", "dumpsys window displays",
                    "dumpsys activity top", "uname -a", "getenforce", "ksud", "boot.?control",
                    "getprop ro.build.fingerprint", "getprop traced.relay_producer_port"):
            with self.subTest(cmd):
                self.assertIn(cmd, root_block)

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
                       "sectionsForMode(tryRoot)", "collect(tryRoot)"):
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


class HostJvmTest(unittest.TestCase):
    COLLECTOR_JAVA = os.path.join(SRC, "LogCollector.java")

    def _run_collector(self, args, extra_env=None):
        env = os.environ.copy()
        if extra_env:
            env.update(extra_env)
        return subprocess.run(
            [shutil.which("java") or "java", self.COLLECTOR_JAVA, *args],
            capture_output=True, text=True, env=env, check=True,
        )

    def _assert_clean_zip(self, zip_path):
        with zipfile.ZipFile(zip_path) as zf:
            self.assertEqual(zf.namelist(), SECTIONS)
            contents = {}
            for name in SECTIONS:
                text = zf.read(name).decode("utf-8")
                self.assertIsNone(re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", text), name)
                contents[name] = text
            return contents

    def test_selftest_passes(self):
        res = self._run_collector(["--selftest"])
        self.assertIn("selftest OK", res.stdout)

    def test_privacy_probe_suite(self):
        probes = [
            ("account-plain", "Account {name=sample-user, type=com.google}", "Account {name=<REDACTED>, type=com.google}"),
            ("account-name-comma", "Account {name=Sample, User, type=com.google}", "Account {name=<REDACTED>, type=com.google}"),
            ("bearer-standard", "Bearer synthetic-token", "Bearer <REDACTED>"),
            ("basic-standard", "Basic c2FtcGxlOnBhc3M=", "Basic <REDACTED>"),
            ("basic-short", "Basic YTpi", "Basic <REDACTED>"),
            ("jwt-standard", "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTYifQ.sig999", "<REDACTED_JWT>"),
            ("jwt-short-payload", "eyJhbGciOiJIUzI1NiJ9.e30.sig999", "<REDACTED_JWT>"),
            ("bracketed-serial", "[ro.boot.serialno]: [SAMPLE123]", "[ro.boot.serialno]: [<REDACTED>]"),
            ("bracketed-imei", "[persist.radio.imei]: [123456789012345]", "[persist.radio.imei]: [<REDACTED>]"),
            ("bracketed-meid", "[ril.meid]: [ABCDEF12345678]", "[ril.meid]: [<REDACTED>]"),
            ("bracketed-imsi", "[ril.imsi]: [123456789012345]", "[ril.imsi]: [<REDACTED>]"),
            ("bracketed-iccid", "[ril.iccid]: [12345678901234567890]", "[ril.iccid]: [<REDACTED>]"),
            ("serial-key", "serial=SAMPLE123", "serial=<REDACTED>"),
            ("dumpsys-serial", "mSerialNumber=SAMPLE123", "mSerialNumber=<REDACTED>"),
            ("imei-key", "imei=123456789012345", "imei=<REDACTED>"),
            ("meid-key", "meid=ABCDEF12345678", "meid=<REDACTED>"),
            ("imsi-key", "imsi=123456789012345", "imsi=<REDACTED>"),
            ("iccid-key", "iccid=12345678901234567890", "iccid=<REDACTED>"),
            ("serial-hyphen", "serialnumber=ABC-123-DEF", "serialnumber=<REDACTED>"),
            ("password-plain", "password=SAMPLEPASS", "password=<REDACTED>"),
            ("password-quoted", 'password="sample pass"', "password=<REDACTED>"),
            ("password-single-quoted", "password='sample pass'", "password=<REDACTED>"),
            ("password-escaped-quote", 'password="sample\\" pass"', "password=<REDACTED>"),
            ("secret-json", '{"access_token":"sample token"}', '{"access_token":<REDACTED>}'),
            ("secret-prop", "[persist.auth_token]: [sample token]", "[persist.auth_token]: [<REDACTED>]"),
            ("generic-secret", "secret=sampleSecret", "secret=<REDACTED>"),
            ("generic-token", "token=sampleToken", "token=<REDACTED>"),
            ("multi-cookie", "Cookie: sid=sample1; other=sample2", "Cookie: <REDACTED>"),
            ("multi-set-cookie", "Set-Cookie: sid=sample1; other=sample2; Secure", "Set-Cookie: <REDACTED>"),
            ("cookie-partial-marker", "Cookie: <REDACTED>; sid=sample2", "Cookie: <REDACTED>"),
            ("ssid-quoted", 'SSID="Sample Network"', "SSID=<REDACTED>"),
            ("ssid-single-quoted", "SSID='Sample Network'", "SSID=<REDACTED>"),
            ("ssid-unquoted", "SSID=Sample Network", "SSID=<REDACTED>"),
            ("email-domain-digit", "user@123example.test", "<REDACTED_EMAIL>"),
            ("email-standard", "user@example.test", "<REDACTED_EMAIL>"),
            ("email-file-tld", "user@example.so", "<REDACTED_EMAIL>"),
            ("mac-colon", "aa:bb:cc:dd:ee:ff", "<REDACTED_MAC>"),
            ("mac-hyphen", "aa-bb-cc-dd-ee-ff", "<REDACTED_MAC>"),
            ("mac-colon-key", "MAC:aa:bb:cc:dd:ee:ff", "MAC:<REDACTED_MAC>"),
            ("ipv4-private", "10.23.45.67", "<REDACTED_IP>"),
            ("ipv4-public-context", "ip=203.0.113.42", "ip=<REDACTED_IP>"),
            ("ipv4-public-standalone", "203.0.113.42", "<REDACTED_IP>"),
            ("ipv4-inet", "inet 203.0.113.42/24", "inet <REDACTED_IP>/24"),
            ("ipv4-punctuation", "remote 203.0.113.42.", "remote <REDACTED_IP>."),
            ("ipv6-link-local", "fe80::1234:5678", "<REDACTED_IP>"),
            ("ipv6-global", "2001:db8::1234", "<REDACTED_IP>"),
            ("ipv6-ula", "fd12:3456::789a", "<REDACTED_IP>"),
            ("ipv6-short", "2001:db8::", "<REDACTED_IP>"),
            ("ipv6-mapped", "::ffff:203.0.113.42", "<REDACTED_IP>"),
            ("ipv6-mapped-expanded", "0:0:0:0:0:ffff:203.0.113.42", "<REDACTED_IP>"),
            ("ipv6-expanded", "2001:db8:aa:bb:cc:dd:ee:ff", "<REDACTED_IP>"),
            ("preserve-version", "ver=12.6.50.45", "ver=12.6.50.45"),
            ("preserve-private-shaped-version", "version=10.23.45.67", "version=10.23.45.67"),
            ("preserve-hidl", "vendor.example@1.0::IFoo", "vendor.example@1.0::IFoo"),
            ("preserve-apk-suffix", "vendor_@NfcRROverlayDefault.apk", "vendor_@NfcRROverlayDefault.apk"),
            ("preserve-so-suffix", "libsample.so", "libsample.so"),
            ("preserve-bool", "password=true token=false secret=null session_id=None", "password=true token=false secret=null session_id=None"),
            ("preserve-unknown-ssid", "SSID=<unknown ssid>", "SSID=<unknown ssid>"),
            ("preserve-time", "time=12:34:56", "time=12:34:56"),
            ("stream-cap-boundary", " " * (65536 - len("password=")) + "password=sampleTail", "[TRUNCATED_OVERLONG_LINE]"),
            ("after-cap", "after_cap=ok", "after_cap=ok"),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            fake_bin = Path(tmp, "bin")
            fake_bin.mkdir()
            mock_id = fake_bin / "id"
            # Labels occupy their own lines so the cap is measured against the actual input.
            mock_id.write_text(
                "#!/bin/sh\ncat <<'EOF'\n"
                + "".join(f"PROBE {label}\n{raw}\n" for label, raw, _ in probes)
                + "EOF\n", encoding="utf-8",
            )
            mock_id.chmod(stat.S_IRWXU)
            self._run_collector([tmp], {"PATH": f"{fake_bin}:{os.environ.get('PATH', '')}"})
            summary = self._assert_clean_zip(next(Path(tmp).glob("pipa-oneui95-logs-*.zip")))["00_summary.txt"]
            lines = summary.splitlines()
            failed = []
            for label, _, expected in probes:
                actual = lines[lines.index("PROBE " + label) + 1]
                if actual != expected:
                    failed.append(label)
            print(f"Synthetic probes passed={len(probes) - len(failed)} failed={len(failed)}")
            self.assertEqual(failed, [])

    def test_collect_non_root_skips_su_and_raw_probes(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake_bin = os.path.join(tmp, "bin")
            os.mkdir(fake_bin)
            su_path = os.path.join(fake_bin, "su")
            Path(su_path).write_text("#!/bin/sh\necho SHOULD_NOT_RUN_SU >&2\nexit 99\n", encoding="utf-8")
            os.chmod(su_path, stat.S_IRWXU)
            out_dir = os.path.join(tmp, "out")
            os.mkdir(out_dir)

            res = self._run_collector([out_dir], {"PATH": f"{fake_bin}:{os.environ.get('PATH', '')}"})
            self.assertIn("tryRoot=false", res.stdout)
            zips = list(Path(out_dir).glob("pipa-oneui95-logs-*.zip"))
            self.assertEqual(len(zips), 1)
            contents = self._assert_clean_zip(zips[0])

            summary = contents["00_summary.txt"]
            self.assertIn("mode=system_privileged", summary)
            self.assertIn("su_probe_exit=skipped", summary)
            self.assertIn("su_granted=false", summary)
            self.assertIn("shell=sh -c", summary)

            self.assertNotIn("===== $ dmesg", contents["03_dmesg.txt"])
            self.assertIn("[root required]", contents["03_dmesg.txt"])
            self.assertIn("===== $ logcat -b kernel -d -v threadtime", contents["03_dmesg.txt"])
            self.assertNotIn("===== $ getprop\n", contents["06_getprop.txt"])
            self.assertIn("===== $ getprop ro.build.fingerprint", contents["06_getprop.txt"])
            self.assertIn("[root required]", contents["08_usb_battery_thermals.txt"])
            self.assertIn("===== $ dumpsys thermalservice", contents["08_usb_battery_thermals.txt"])

    def test_collect_root_fallback_and_granted(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake_bin = os.path.join(tmp, "bin")
            os.mkdir(fake_bin)
            su_path = os.path.join(fake_bin, "su")
            env = {"PATH": f"{fake_bin}:{os.environ.get('PATH', '')}"}

            # Denied su falls back to sh and NON_ROOT_SECTIONS.
            Path(su_path).write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
            os.chmod(su_path, stat.S_IRWXU)
            denied_dir = os.path.join(tmp, "denied")
            os.mkdir(denied_dir)
            self._run_collector([denied_dir, "--root"], env)
            denied_zip = next(Path(denied_dir).glob("pipa-oneui95-logs-*.zip"))
            denied_contents = self._assert_clean_zip(denied_zip)
            self.assertIn("mode=root_fallback_sh", denied_contents["00_summary.txt"])
            self.assertIn("su_granted=false", denied_contents["00_summary.txt"])
            self.assertNotIn("===== $ dmesg", denied_contents["03_dmesg.txt"])

            # Granted su selects ROOT_SECTIONS.
            Path(su_path).write_text(
                "#!/bin/sh\nif [ \"$2\" = \"id\" ]; then echo 'uid=0(root) gid=0(root)'; exit 0; fi\n"
                "exec /bin/sh \"$@\"\n",
                encoding="utf-8",
            )
            os.chmod(su_path, stat.S_IRWXU)
            root_dir = os.path.join(tmp, "granted")
            os.mkdir(root_dir)
            res = self._run_collector([root_dir, "--root"], env)
            self.assertIn("download_copy ok=", res.stdout)
            root_zip = next(Path(root_dir).glob("pipa-oneui95-logs-*.zip"))
            root_contents = self._assert_clean_zip(root_zip)
            self.assertIn("mode=root_su", root_contents["00_summary.txt"])
            self.assertIn("su_granted=true", root_contents["00_summary.txt"])
            self.assertIn("shell=su -c", root_contents["00_summary.txt"])
            self.assertIn("===== $ dmesg -T || dmesg", root_contents["03_dmesg.txt"])
            self.assertIn("===== $ getprop\n", root_contents["06_getprop.txt"])
            self.assertIn("===== $ ps -A", root_contents["09_ps_services.txt"])
            self.assertIn("===== $ service list", root_contents["09_ps_services.txt"])

    def test_streaming_redaction_scrubs_secrets_and_keeps_benign_strings(self):
        # Mock id returns real-world sensitive patterns observed on device plus benign strings that must stay intact.
        with tempfile.TemporaryDirectory() as tmp:
            fake_bin = os.path.join(tmp, "bin")
            os.mkdir(fake_bin)
            mock_id = os.path.join(fake_bin, "id")
            Path(mock_id).write_text(
                "#!/bin/sh\n"
                "cat <<'EOF'\n"
                "Account {name=alice@gmail.com, type=com.google}\n"
                "mailto=bob.smith@example.org\n"
                "Authorization: Bearer tok_secret_12345678\n"
                "jwt=eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTYifQ.sig999\n"
                "cookie=sid_secret_98765 session_id=abc123def456 password=MyPass99\n"
                "password=None session_id=0 cookie=null\n"
                "[ro.serialno]: [PIPA99887766] serialnumber=SER123456\n"
                "SSID=\"HomeWiFi_5G\" unknown=SSID=<unknown ssid>\n"
                "mac=aa:bb:cc:dd:ee:ff zero=00:00:00:00:00:00 bcast=ff:ff:ff:ff:ff:ff\n"
                "lan=192.168.1.42 addr=8.8.8.8 loop=127.0.0.1 ver=12.6.50.45 v6=fe80::1a2b:3c4d:5e6f:7080\n"
                "overlay=vendor_@NfcRROverlayDefault.apk hal=vendor@1.3-service.widevine\n"
                + " " * (65536 - len("password=")) + "password=CAP_SECRET_TAIL\n"
                + "after_overlong_line=true\n"
                + "EOF\n",
                encoding="utf-8",
            )
            os.chmod(mock_id, stat.S_IRWXU)
            out_dir = os.path.join(tmp, "out")
            os.mkdir(out_dir)

            self._run_collector([out_dir], {"PATH": f"{fake_bin}:{os.environ.get('PATH', '')}"})
            zips = list(Path(out_dir).glob("pipa-oneui95-logs-*.zip"))
            self.assertEqual(len(zips), 1)
            contents = self._assert_clean_zip(zips[0])
            summary = contents["00_summary.txt"]

            for secret in ("alice@gmail.com", "bob.smith@example.org", "tok_secret_12345678",
                           "eyJhbGciOiJIUzI1NiJ9", "sid_secret_98765", "abc123def456", "MyPass99",
                           "PIPA99887766", "SER123456", "HomeWiFi_5G", "aa:bb:cc:dd:ee:ff",
                           "192.168.1.42", "8.8.8.8", "fe80::1a2b:3c4d:5e6f:7080", "CAP_SECRET_TAIL"):
                with self.subTest(secret=secret):
                    self.assertNotIn(secret, summary)

            for kept in ("Account {name=<REDACTED>, type=com.google}", "Bearer <REDACTED>",
                         "<REDACTED_JWT>", "<REDACTED_EMAIL>", "<REDACTED_MAC>", "<REDACTED_IP>",
                         "password=None", "session_id=0", "cookie=null", "SSID=<unknown ssid>",
                         "00:00:00:00:00:00", "ff:ff:ff:ff:ff:ff", "127.0.0.1", "12.6.50.45",
                         "vendor_@NfcRROverlayDefault.apk", "vendor@1.3-service.widevine",
                         "[TRUNCATED_OVERLONG_LINE]", "after_overlong_line=true"):
                with self.subTest(kept=kept):
                    self.assertIn(kept, summary)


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

    def test_manifest_and_signer_via_apkcompat(self):
        spec = importlib.util.spec_from_file_location("apkcompat", os.path.join(ROOT, "scripts", "apkcompat.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        info = mod.apk_info(self.apk)
        self.assertEqual(info["package"], "com.pipa.port95.logreporter")
        self.assertEqual(info["versionCode"], 5)
        self.assertEqual(info["versionName"], "2.2")
        self.assertEqual(info["signing_scheme"], "v3")
        self.assertEqual(
            info["signer_sha256"],
            ["81f7e9425c257be8b0be3fe84c6c175498d188faf1567834a282a297c34493e5"],
        )

    def test_sha256sums_matches_when_present(self):
        sums = os.path.join(os.path.dirname(self.apk), "SHA256SUMS")
        self.assertTrue(os.path.isfile(sums), "missing SHA256SUMS next to APK")
        with open(sums, encoding="utf-8") as f, open(self.apk, "rb") as apk:
            self.assertEqual(f.read().split()[0], hashlib.sha256(apk.read()).hexdigest())


if __name__ == "__main__":
    unittest.main()
