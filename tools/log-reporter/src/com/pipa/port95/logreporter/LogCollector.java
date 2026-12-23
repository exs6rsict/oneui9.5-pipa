package com.pipa.port95.logreporter;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.io.OutputStreamWriter;
import java.io.Reader;
import java.io.Writer;
import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.Date;
import java.util.List;
import java.util.Locale;
import java.util.TimeZone;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import java.util.zip.ZipEntry;
import java.util.zip.ZipOutputStream;

/**
 * Runs diagnostic commands via {@code sh -c} (default privileged mode) or optional {@code su -c}
 * and streams each section into one zip. Uses only java.* so it can also run on a desktop JVM for a smoke test.
 */
final class LogCollector {

    /** Typed lifecycle events delivered on the collector's thread for UI localization. */
    interface Listener {
        void onStart(boolean tryRoot, String dirPath);
        void onRootResult(boolean tryRoot, boolean granted, int exitCode);
        void onSection(int index, int total, String entryName);
        void onZipReady(File zip, long bytes);
        void onDownloadCopy(boolean ok, String path, int exitCode);
    }

    static final String ZIP_PREFIX = "pipa-oneui95-logs-";
    static final String DOWNLOAD_DIR = "/sdcard/Download/";
    // Bound per command so one hung dumpsys cannot stall collection.
    static final int CMD_TIMEOUT_S = 90;

    static final String[][] NON_ROOT_SECTIONS = {
        {"00_summary.txt", "date -u", "date", "id", "uname -a", "getenforce",
            "getprop ro.build.fingerprint", "getprop ro.system.build.fingerprint",
            "getprop ro.build.display.id", "getprop ro.build.characteristics",
            "getprop ro.sf.lcd_density", "getprop ro.carrier",
            "getprop ro.csc.sales_code", "getprop ro.csc.countryiso_code",
            "getprop ro.secure", "getprop ro.debuggable", "getprop ro.adb.secure",
            "getprop sys.boot_completed", "getprop ro.boot.slot_suffix", "getprop ro.boottime.init",
            "getprop sys.usb.config", "getprop sys.usb.state",
            "getprop persist.sys.usb.config", "getprop persist.vendor.usb.config",
            "getprop persist.traced.enable", "getprop persist.logd.audit.rate",
            "getprop init.svc.adbd", "getprop init.svc.surfaceflinger", "getprop init.svc.audioserver",
            "pm list packages -U | grep -iE 'boot.?control'",
            // Density check: build prop vs. what WindowManager and the display actually use (213 vs 280).
            "wm density", "wm size", "settings get secure display_density_forced",
            "dumpsys display | grep -iE 'density|mBaseDisplayInfo' | head -20",
            "echo '[root required] su binary version probe skipped in non-root mode'"},
        {"01_logcat_all.txt", "logcat -b all -g", "logcat -b all -d -v threadtime",
            // Grow the ring buffers until reboot so the next collection retains boot-time lines.
            "logcat -b all -G 16M", "logcat -b all -g"},
        {"02_logcat_errors.txt", "logcat -b all -d -v threadtime '*:E'"},
        {"03_dmesg.txt",
            "echo '[root required] raw kernel ring buffer requires root; collecting logcat kernel buffer'",
            "logcat -b kernel -d -v threadtime"},
        {"04_pstore_last_kmsg.txt",
            "echo '[root required] persistent store and last kernel log require root; collecting previous-boot logcat'",
            "logcat -L -b all -d -v threadtime"},
        {"05_avc_ksu_bpf_erofs.txt",
            "echo '[root required] raw kernel AVC filter requires root; collecting logcat AVC lines'",
            "logcat -b all -d -v threadtime | grep -iE 'avc:|denied'",
            "logcat -b kernel -d -v threadtime | grep -iE 'avc:|denied|sukisu|ksu|erofs|bpf|traced'"},
        {"06_getprop.txt",
            "echo '[root required] unrestricted property enumeration requires root; running named queries'",
            "getprop ro.build.fingerprint", "getprop ro.system.build.fingerprint",
            "getprop ro.build.display.id", "getprop ro.build.characteristics",
            "getprop ro.sf.lcd_density", "getprop ro.carrier",
            "getprop ro.csc.sales_code", "getprop ro.csc.countryiso_code",
            "getprop ro.secure", "getprop ro.debuggable", "getprop ro.adb.secure",
            "getprop sys.boot_completed", "getprop ro.boot.slot_suffix", "getprop ro.boottime.init",
            "getprop sys.usb.config", "getprop sys.usb.state",
            "getprop persist.sys.usb.config", "getprop persist.vendor.usb.config",
            "getprop persist.traced.enable", "getprop persist.logd.audit.rate",
            "getprop init.svc.adbd", "getprop init.svc.surfaceflinger", "getprop init.svc.audioserver"},
        {"07_mounts_selinux_ksu.txt",
            "echo '[root required] mount table and su state directories require root; collecting process identity and SELinux context'",
            "id", "getenforce", "cat /proc/self/attr/current",
            "echo '[root required] permissive domain list; it is fixed for each ro.system.build.fingerprint'"},
        {"08_usb_battery_thermals.txt",
            "echo '[root required] USB gadget configfs and raw power/thermal sysfs require root; collecting public dumpsys'",
            "dumpsys usb", "dumpsys battery", "dumpsys thermalservice"},
        {"09_ps_services.txt",
            "echo '[root required] full process table and binder service registry require root; querying init.svc properties'",
            "getprop init.svc.adbd", "getprop init.svc.surfaceflinger", "getprop init.svc.audioserver"},
        {"10_packages_rro_display.txt", "pm list packages -f -U", "cmd overlay list", "cmd overlay dump",
            "dumpsys overlay", "dumpsys package com.port95.pipa.privacy.rro",
            "ls -l /system/product/overlay /data/resource-cache", "wm size", "wm density"},
        {"11_dumpsys.txt",
            "echo '[root required] native tombstone directory and full dropbox dump require root; collecting crash entries and service dumps'",
            "dumpsys dropbox --print system_server_crash", "dumpsys dropbox --print system_app_crash",
            "dumpsys audio", "dumpsys media.audio_flinger",
            "dumpsys display", "dumpsys window displays", "dumpsys activity top", "dumpsys input",
            "echo '[root required] getevent needs /dev/input; dumpsys input lists the same devices'"},
    };

    static final String[][] ROOT_SECTIONS = {
        {"00_summary.txt", "date -u", "date", "id", "uname -a", "getenforce",
            "getprop ro.build.fingerprint", "getprop ro.build.characteristics", "getprop ro.sf.lcd_density",
            "getprop ro.carrier", "getprop sys.usb.config", "getprop persist.sys.usb.config",
            "getprop persist.traced.enable", "getprop traced.relay_producer_port",
            "for k in /data/adb/ksud $(command -v ksud); do [ -x \"$k\" ] && echo \"$k: $(\"$k\" --version 2>&1)\"; done",
            "pm list packages -U | grep -iE 'boot.?control'",
            "getprop sys.boot_completed", "getprop | grep -E 'bootreason|ro.boottime|boot_completed'",
            "getprop persist.vendor.usb.config", "getprop sys.usb.state",
            // Density check: build prop vs. what WindowManager and the display actually use (213 vs 280).
            "wm density", "wm size", "settings get secure display_density_forced",
            "dumpsys display | grep -iE 'density|mBaseDisplayInfo' | head -20"},
        {"01_logcat_all.txt", "logcat -b all -g", "logcat -b all -d -v threadtime",
            // Grow the ring buffers until reboot so the next collection retains boot-time lines.
            "logcat -b all -G 16M", "logcat -b all -g"},
        {"02_logcat_errors.txt", "logcat -b all -d -v threadtime '*:E'"},
        {"03_dmesg.txt", "dmesg -T || dmesg", "logcat -b kernel -d -v threadtime"},
        {"04_pstore_last_kmsg.txt", "ls -la /sys/fs/pstore", dumpFiles("/sys/fs/pstore/*", ""),
            "cat /proc/last_kmsg", "logcat -L -b all -d -v threadtime",
            "for f in /data/local/tmp/boot*.log; do [ -f \"$f\" ] && { echo \"## $f\"; cat \"$f\"; }; done"},
        {"05_avc_ksu_bpf_erofs.txt", "dmesg | grep -iE 'avc:|denied|sukisu|ksu|erofs|bpf|traced'",
            "logcat -b all -d -v threadtime | grep -iE 'avc:|denied'"},
        {"06_getprop.txt", "getprop"},
        // Directory listings only: never cat anything under /data/adb (state.key and friends are secrets).
        {"07_mounts_selinux_ksu.txt", "cat /proc/mounts", "cat /proc/self/attr/current",
            "ls -la /data/adb /data/adb/ksu /data/adb/ksu/temporary-root /data/adb/modules*",
            // Policy as shipped; a root manager can add permissive domains at runtime.
            "sed -n 's/^(typepermissive \\(.*\\))$/\\1/p' /system/product/etc/selinux/product_sepolicy.cil"},
        {"08_usb_battery_thermals.txt", "ls -laR /config/usb_gadget",
            "ls -l /config/usb_gadget/g1/configs/b.1", "cat /config/usb_gadget/g1/configs/b.1/strings/0x409/configuration",
            dumpFiles("$(find /config/usb_gadget -type f 2>/dev/null)", " | head -c 4096"),
            dumpFiles("/sys/class/power_supply/*/*", ""),
            dumpFiles("/sys/class/thermal/thermal_zone*/*", "")},
        {"09_ps_services.txt", "ps -A", "getprop | grep init.svc", "service list"},
        {"10_packages_rro_display.txt", "pm list packages -f -U", "cmd overlay list", "cmd overlay dump", "dumpsys overlay",
            "dumpsys package com.port95.pipa.privacy.rro", "ls -l /system/product/overlay /data/resource-cache",
            "wm size", "wm density"},
        {"11_dumpsys.txt", "dumpsys dropbox --print system_server_crash",
            "dumpsys dropbox --print system_app_crash", "ls -l /data/tombstones", "dumpsys dropbox --print", "dumpsys usb",
            "dumpsys battery", "dumpsys thermalservice", "dumpsys audio", "dumpsys media.audio_flinger",
            "dumpsys display", "dumpsys window displays", "dumpsys activity top", "dumpsys input",
            // -p lists devices and exits. Never drop it: without it getevent streams typed keys.
            "getevent -lpi"},
    };

    static final String[][] SECTIONS = ROOT_SECTIONS;

    /** Selects clean authorized probes for non-root mode or full raw probes when root is granted. */
    static String[][] sectionsForMode(boolean root) {
        return root ? ROOT_SECTIONS : NON_ROOT_SECTIONS;
    }

    private final File dir;
    private final Pattern ownNames;
    private final Listener listener;
    private boolean inputDump;

    /** {@code ownNames}: this device's user-set names (may hold null), removed from every section in any spelling. */
    LogCollector(File dir, String[] ownNames, Listener listener) {
        this.dir = dir;
        this.ownNames = ownNamePattern(ownNames);
        this.listener = listener;
    }

    /** Collects logs in non-root privileged mode (sh -c, skipping su probe). */
    File collect() throws IOException, InterruptedException {
        return collect(false);
    }

    /** Collects every section into a new timestamped zip in {@code dir}, probing su only when {@code tryRoot} is true. */
    File collect(boolean tryRoot) throws IOException, InterruptedException {
        Date now = new Date();
        File zip = new File(dir, ZIP_PREFIX + format("yyyyMMdd-HHmmss", now, TimeZone.getDefault()) + ".zip");
        listener.onStart(tryRoot, dir.getPath());

        boolean root = false;
        int probe = -1;
        String probeText = "skipped";
        String mode = "system_privileged";
        if (tryRoot) {
            ByteArrayOutputStream probeOut = new ByteArrayOutputStream();
            probe = runOrFail(true, "id", probeOut);
            probeText = probeOut.toString("UTF-8").trim();
            root = probe == 0 && probeText.contains("uid=0");
            mode = root ? "root_su" : "root_fallback_sh";
        }
        String shell = root ? "su" : "sh";
        listener.onRootResult(tryRoot, root, probe);

        String[][] sections = sectionsForMode(root);
        ZipOutputStream zos = new ZipOutputStream(new FileOutputStream(zip));
        try {
            for (int i = 0; i < sections.length; i++) {
                String[] section = sections[i];
                listener.onSection(i + 1, sections.length, section[0]);
                zos.putNextEntry(new ZipEntry(section[0]));
                if (i == 0) {
                    write(zos, "OneUI95 Log Reporter\n"
                        + "mode=" + mode + "\n"
                        + "collected_utc=" + format("yyyy-MM-dd HH:mm:ss 'UTC'", now, TimeZone.getTimeZone("UTC")) + "\n"
                        + "collected_local=" + format("yyyy-MM-dd HH:mm:ss zzz", now, TimeZone.getDefault()) + "\n"
                        + "su_probe_exit=" + (tryRoot ? String.valueOf(probe) : "skipped") + "\n"
                        + "su_granted=" + root + "\n"
                        + "shell=" + shell + " -c\n"
                        + "su_probe_output=" + probeText + "\n\n");
                }
                write(zos, "===== collector: shell=" + shell + " exit=" + runOrFail(root, script(section), zos) + "\n");
                zos.closeEntry();
            }
        } finally {
            zos.close();
        }
        listener.onZipReady(zip, zip.length());

        if (root) {
            int rc = runOrFail(true, "cp " + quote(zip.getPath()) + " " + DOWNLOAD_DIR, new ByteArrayOutputStream());
            listener.onDownloadCopy(rc == 0, DOWNLOAD_DIR + zip.getName(), rc);
        }
        return zip;
    }

    /** Shell loop printing {@code path=value} for every readable regular file matched by {@code glob}. */
    static String dumpFiles(String glob, String filter) {
        return "for f in " + glob + "; do [ -f \"$f\" ] && [ -r \"$f\" ] && echo \"$f=$(cat \"$f\" 2>/dev/null"
            + filter + ")\"; done";
    }

    /** One script per section: a header, the command under timeout, and its exact exit code. */
    static String script(String[] section) {
        StringBuilder s = new StringBuilder("T=; command -v timeout >/dev/null 2>&1 && T='timeout "
            + CMD_TIMEOUT_S + "'\n");
        for (int i = 1; i < section.length; i++) {
            s.append("echo ").append(quote("===== $ " + section[i])).append('\n')
                .append("$T sh -c ").append(quote(section[i])).append(" 2>&1 </dev/null\n")
                .append("echo \"----- exit=$?\"; echo\n");
        }
        return s.toString();
    }

    /** POSIX single-quote {@code s} so it reaches sh as one literal word. */
    static String quote(String s) {
        return "'" + s.replace("'", "'\\''") + "'";
    }

    /** Runs {@code script} via su or sh, copying stdout+stderr into {@code out}; -1 if the shell cannot start. */
    int runOrFail(boolean root, String script, OutputStream out) throws IOException, InterruptedException {
        Process p;
        try {
            p = new ProcessBuilder(root ? "su" : "sh", "-c", script).redirectErrorStream(true).start();
        } catch (IOException e) {
            write(out, "===== collector: cannot start " + (root ? "su" : "sh") + ": " + e + "\n");
            return -1;
        }
        p.getOutputStream().close();
        InputStream in = p.getInputStream();
        try {
            copyText(in, out);
        } finally {
            in.close();
        }
        return p.waitFor();
    }

    private static final int LINE_FLUSH_CAP = 64 * 1024;

    private static final Pattern P_ACCOUNT = Pattern.compile(
        "Account\\s*\\{name=[^}\\r\\n]+(,\\s*type=[^}\\r\\n]+\\})");
    private static final Pattern P_BEARER = Pattern.compile(
        "(?i)\\b(Bearer|Basic)\\h+[A-Za-z0-9\\-_.=+/]{4,}");
    private static final Pattern P_JWT = Pattern.compile(
        "\\beyJ[A-Za-z0-9_-]+\\.[A-Za-z0-9_-]+(?:\\.[A-Za-z0-9_-]*)?(?![A-Za-z0-9_.-])");
    private static final String SERIAL_KEYS = "m?serial(?:_?number|_?no)?|iSerial|imei|meid|imsi|iccid|cpuid";
    private static final String SECRET_KEYS = "(?:access|refresh|id|auth|push|fcm)_?token|(?<!_)token|"
        + "\\w*(?:password|passwd|passphrase)|(?:client_?)?secret|psk|\\w*shared_?key|set-cookie|cookie|authorization|session_id|api_?key";
    private static final String ID_KEYS = "guid|duid|gaid|android_?id|advertising_?id|\\w*gaia_?id";
    /** Key boundary that also accepts a prefix joined by an underscore, as in POWER_SUPPLY_SERIAL_NUMBER. */
    private static final String KEY_START = "(?i)(?<![A-Za-z0-9])";
    private static final String KV = "\\\\*[\"']?\\h*[=:]\\h*";
    private static final String KV_OR_QUOTE = "(?:" + KV + "|\\h+(?=[\"']))";
    // The last form is a quoted value inside an escaped JSON string: \"value\".
    private static final String QUOTED_VALUE = "\"(?:\\\\.|[^\"\\\\\\r\\n])*+\"?|'(?:\\\\.|[^'\\\\\\r\\n])*+'?"
        + "|\\\\+\"[^\"\\r\\n]*+\"?";
    /** Runs to the next separator or key, so a value of several words goes as a whole. */
    private static final String TEXT_VALUE = "(" + QUOTED_VALUE
        + "|[^,;\\r\\n}\\]]+?(?=\\h[\\w.-]+\\h*[=:]|[,;\\r\\n}\\]]|$))";
    private static final Pattern P_PROP_PRIVATE = Pattern.compile(
        "(?i)(\\[(?:ro\\.ril\\.oem\\.sno|[^\\]\\s]*(?:"
        + SERIAL_KEYS + "|token|"
        + SECRET_KEYS + ")[^\\]\\s]*)\\]\\h*:\\h*\\[)([^\\]\\r\\n]*)(?=\\])");
    private static final Pattern P_COOKIE_HEADER = Pattern.compile(
        "(?i)\\b((?:set-cookie|cookie)\\h*:\\h*)([^\\r\\n]*)");
    private static final Pattern P_KV_SECRET = Pattern.compile(
        KEY_START + "((?:" + SERIAL_KEYS + "|" + SECRET_KEYS + "|" + ID_KEYS + ")" + KV + ")("
        + QUOTED_VALUE + "|[^\\s,;)}\\]\"']+)");
    /** SSIDs, account, contact, and file names, phone numbers, and the text of notifications and reminders. */
    private static final Pattern P_PERSONAL_TEXT = Pattern.compile(
        KEY_START + "((?:(?!\\w*bssid)\\w*ssid|\\w*account_?name|m?_?(?:family|full|nick|user|contact|caller|sender|file|display)_?name|"
        + "\\w*phone_?number|msisdn|ticker(?:_?text)?|widget\\w*title|"
        + "android\\.(?:title|text|bigText|subText|infoText|summaryText))" + KV_OR_QUOTE + ")" + TEXT_VALUE);
    // WifiConfiguration key: the quoted SSID runs straight into the security type.
    private static final Pattern P_WIFI_KEY = Pattern.compile(
        "\"[^\"\\r\\n]{1,64}\"(?=(?:NONE|WEP|WPA|SAE|OWE|EAP|SUITE|WAPI|DPP|PASSPOINT))");
    /** App payloads such as fragment arguments and notification extras. */
    private static final Pattern P_BUNDLE = Pattern.compile("Bundle\\[\\{(?:.*\\}\\]|.*$)");
    private static final Pattern P_URL = Pattern.compile("(https?://[^/\\s\"'<>)\\]]+/)[^\\s\"'<>)\\]]+");
    private static final Pattern P_COORDINATES = Pattern.compile("(?i)(\\blocation\\[\\w+ )-?\\d+\\.\\d+,-?\\d+\\.\\d+"
        + "|(\\b(?:lat(?:itude)?|lng|lon(?:gitude)?)" + KV + ")-?\\d{1,3}\\.\\d+");
    /** Files in shared storage; the name may contain spaces, so it runs to the last extension. */
    private static final Pattern P_SHARED_FILE = Pattern.compile(
        "((?:/storage/emulated/\\d+|/storage/self/primary|/storage/[0-9A-F]{4}-[0-9A-F]{4}|/sdcard|/data/media/\\d+)/"
        + "(?:(?:DCIM|Download|Pictures|Movies|Music|Documents|Recordings|Android/(?:data|media|obb)/[\\w.]+)/)?)"
        + "(?!Android(?:/(?:data|media|obb))?(?:\\s|$))"
        + "(?:[^\\r\\n\"'<>|:;,]*\\.\\w{1,5}(?!\\w)|[^\\s\"'<>|:;,)\\]}]+)");
    /** Keys, certificates, and encrypted app logs, plus the user@host comment that ends an ADB public key. */
    private static final Pattern P_BLOB = Pattern.compile(
        "(?<![\\w+/=-])(?:[A-Za-z0-9+/]{100,}+|[\\w-]{100,}+)={0,2}(?:\\h+[\\w.-]+@[\\w.-]+)?");
    // The ADB service name holds the serial number.
    private static final Pattern P_ADB_SERVICE = Pattern.compile("\\badb-[A-Za-z0-9]+-[A-Za-z0-9]{6}\\b");
    private static final Pattern P_PHONE = Pattern.compile(
        "(?<![\\w.+-])\\+\\d{10,15}(?!\\w)|(?<=\\b(?:tel|sms|smsto|mms|mmsto):)[\\d%+()-]{5,}");
    private static final Pattern P_UNIQUE_ID = Pattern.compile(
        KEY_START + "(\\w*unique_?id(?:by\\w+)?" + KV_OR_QUOTE + "(?:(?:local|virtual|wifi|network|overlay):)?)"
        + "((?<=virtual:)[^,\\r\\n]*,\\d+,[^,\\r\\n]*,\\d+|" + TEXT_VALUE.substring(1));
    private static final Pattern P_DESCRIPTOR = Pattern.compile(
        KEY_START + "(\\w*descriptor" + KV + ")([\"']?[0-9a-f]{16,}[\"']?)");

    // Android 17 prints key codes and touch positions in "dumpsys input" when ro.debuggable=1, as on this port.
    private static final Pattern P_TYPED_KEY = Pattern.compile(
        "(?i)\\b((?:key|scan)_?code=|characters=)[^,;(){}\\h]*(?:\\(\\d+\\))?");
    private static final Pattern P_TOUCH = Pattern.compile("(\\bpointers=\\[)[^\\]]*|(\\b[xy]\\[\\d+\\]=)[-\\d.]+");

    private static final String DEVICE_NAME = "<DEVICE_NAME>";
    private static final Pattern P_WORD = Pattern.compile("[\\p{L}\\p{M}\\p{N}]+");
    /** Brand, model, and device-type words. A name with any other word may belong to a person. */
    private static final Pattern P_MODEL_WORD = Pattern.compile("(?i)(?:xiaomi|redmi|poco|mi|samsung|galaxy|google|pixel|"
        + "apple|iphone|ipad|airpods|macbook|mac|huawei|honor|oppo|vivo|oneplus|realme|nokia|motorola|moto|lenovo|"
        + "thinkpad|asus|acer|dell|hp|microsoft|surface|logitech|sony|jbl|anker|soundcore|bose|beats|sennheiser|"
        + "marshall|baseus|edifier|xbox|playstation|dualsense|dualshock|nintendo|lg|tcl|hisense|roku|chromecast|"
        + "android|windows|tab|tablet|pad|phone|laptop|notebook|desktop|pc|tv|watch|band|fit|ring|buds|earbuds|"
        + "earphones?|headphones?|headset|speaker|soundbar|mic|car|smart|pen|stylus|keyboard|touchpad|touch|mouse|"
        + "consumer|control|controller|gamepad|receiver|adapter|hub|dock|wireless|wired|bluetooth|ble|bt|usb|hid|"
        + "hdmi|dp|wifi|audio|display|screen|layar|monitor|cast|built|in|virtual|unknown|default|device|this|"
        + "pro|max|mini|plus|ultra|lite|air|note|book|se|fe|gen|series|"
        + "gpio|keys|qpnp|pon|kona|mtp|snd|card|jack|button|wakeup|nvtcapacitivetouchscreen|nvtcapacitivepen"
        + ")\\d{0,3}|[a-z]\\d{1,4}[a-z]?|\\d{1,4}(?:g|st|nd|rd|th)?|23043rp34[a-z]|pipa");
    private static final Pattern P_NAME_GLUE = Pattern.compile("(?i)milik|punya|of|de|von|van|di|da|do|del|la|el|le|the|my|and|dan");
    private static final Pattern P_COMPONENT = Pattern.compile("(?:com|android|org|net|io|vendor|sec)\\.[\\w.$/-]+");
    /** Up to eight separators between the words of a name: spaces, hyphens, or %27 and \\u0027 escapes. */
    private static final String NAME_GAP = "(?:%[0-9A-Fa-f]{2}|\\\\u[0-9A-Fa-f]{4}|[^\\p{L}\\p{N}\\r\\n]){0,8}";
    private static final String PRODUCT = "xiaomi|redmi|poco|samsung|galaxy|pixel|iphone|ipad|airpods|macbook|mac|"
        + "buds|earbuds|headphones?|headset|speaker|watch|tab|tablet|pad|phone|laptop|pc|desktop|tv|surface|"
        + "keyboard|mouse|pen|hp";

    private static final Pattern P_DEVICE_NAME = Pattern.compile(KEY_START
        + "((?:\\w*device_?(?:name|alias)|given_?name|\\w*(?:friendly|endpoint|bluetooth|peer|remote|bt)_?name)"
        + KV + ")" + TEXT_VALUE);
    private static final Pattern P_DISPLAY_NAME = Pattern.compile(
        "(Display(?:Device)?Info\\{)(\"(?:\\\\.|[^\"\\\\])*+\")");
    private static final Pattern P_PLAIN_NAME = Pattern.compile("(?i)(?<![A-Za-z0-9_])(m?name" + KV + ")" + TEXT_VALUE);
    /** A bare name= holds a device name only on Bluetooth, Quick Share, battery, and input lines. */
    private static final Pattern P_NAME_CONTEXT = Pattern.compile("(?i)bluetooth|\\bbt_|\\bble_|a2dp|quick ?share|nearby|"
        + "sharelive|settingsrepository|connected_?device|route2?info|battery_?(?:widget|info)|\\bdevice_?id=|eventhubid=|"
        + "/dev/input/|<REDACTED_MAC>|(?:XX:){4}");
    private static final Pattern P_POSSESSIVE = Pattern.compile("(?i)(?<![\\p{L}\\p{M}\\p{N}._-])"
        + "(?:(?!(?:to|from|with|for|by|of|on|in|at|as|is|and|the|an?|device|name|(?:dis)?connect(?:ed|ing)?|paired|"
        + "pairing|bonded|found|advertising|ke|dari|dengan|dan|di|untuk|terhubung)\\h)[\\p{L}\\p{M}\\p{N}._-]++\\h+){0,2}"
        + "[\\p{L}\\p{M}\\p{N}._-]+(?=['\u2019]s\\h+(?:" + PRODUCT + ")\\b)");
    private static final Pattern P_OWNED_BY = Pattern.compile("((?i:\\b(?:" + PRODUCT + ")(?:\\h+[\\p{L}\\p{N}]+){0,2}"
        + "\\h+(?:milik|punya|de|von|van|di|of))\\h+)([\\p{L}\\p{M}'\u2019-]+(?:\\h+\\p{Lu}[\\p{L}\\p{M}'\u2019-]*){0,3})");
    // "<address> [ type ] name", the paired-device list of the Bluetooth service.
    private static final Pattern P_BONDED = Pattern.compile("(?i)^(\\h*(?:<REDACTED_MAC>|(?:[0-9a-fx*]{2}:){5}[0-9a-fx*]{2})"
        + "\\h+(?:\\[[^\\]]*\\]\\h*)+)(.+)$");
    // WifiDisplay.toString(): "name (address), alias name, isAvailable ...".
    private static final Pattern P_WIFI_DISPLAY = Pattern.compile(
        "[^=\\[\\]{},]+(?= \\([^)]*\\)(?:, alias [^,]+)?, isAvailable)|(?<=, alias )[^,]+(?=, isAvailable)");
    // Device lines of "dumpsys input" ("    5: name", "  Device 5: name", "  0 name: [Name=led]") and getevent.
    private static final Pattern P_INPUT_NAME = Pattern.compile("^(\\h{2,4}(?:Device )?-?\\d+:\\h|"
        + "\\h+\\d+\\h(?=.+:\\h\\[Name=)|\\h+name:\\h+)(?!\\w+=)(.+?)(?=:\\h\\[Name=|$)");
    private static final Pattern P_INPUT_ID = Pattern.compile(
        "(?<!\\w)(?:[0-9a-f]{40}|\\d{15})(?!\\w)|(?<=^ {2}id:.{0,9})\"[^\"]+\"");
    // Lower-case text, one item of which is part of everything the guarded pattern can match.
    private static final String[] AUTH_HINTS = {"bearer", "basic", "eyj"};
    private static final String[] SECRET_HINTS = {"serial", "imei", "meid", "imsi", "iccid", "token", "passw", "passphrase",
        "secret", "psk", "shared", "cookie", "authorization", "session_id", "api_key", "apikey", "cpuid",
        "guid", "duid", "gaid", "gaia", "android_id", "androidid", "advertising", "oem.sno"};
    private static final String[] TEXT_HINTS = {"ssid", "name", "phone", "msisdn", "ticker", "title", "text"};
    private static final String[] ID_HINTS = {"unique", "descriptor"};
    private static final String[] PLACE_HINTS = {"location[", "latitude", "longitude", "lat", "lng", "lon"};
    private static final String[] FILE_HINTS = {"/storage/", "/sdcard/", "/data/media/"};
    private static final String[] SERVICE_HINTS = {"adb-", "+", "tel:", "sms", "mms"};
    private static final String[] NAME_HINTS = {"name", "alias"};
    private static final String[] OWNER_HINTS = {"'s ", "\u2019s ", " milik ", " punya ", " de ", " von ", " van ", " di ", " of "};
    private static final Pattern P_EMAIL = Pattern.compile(
        "\\b([A-Za-z0-9._%+-]+)@([A-Za-z0-9.-]+\\.[A-Za-z]{2,})\\b");
    private static final Pattern P_MAC = Pattern.compile(
        "(?i)\\b([0-9a-f]{2}([:-])[0-9a-f]{2}(?:\\2[0-9a-f]{2}){4})\\b");
    private static final String IPV4 = "\\d{1,3}(?:\\.\\d{1,3}){3}";
    private static final Pattern P_IPV4 = Pattern.compile(
        "(?i)(?<![\\w.])(ver(?:sion(?:name|code)?)?[\"']?\\h*[=:]\\h*[\"']?)?("
        + IPV4 + ")(?!\\w|\\.\\d)");
    private static final Pattern P_IPV6 = Pattern.compile(
        "(?i)(?<!\\w)(?:[0-9a-f]{0,4}:){2,7}(?:" + IPV4 + "|[0-9a-f]{0,4})(?![\\w:])");

    private static boolean isBenignSentinel(String val) {
        String s = val.trim();
        if (s.length() >= 2 && ((s.startsWith("\"") && s.endsWith("\"")) || (s.startsWith("'") && s.endsWith("'")))) {
            s = s.substring(1, s.length() - 1).trim();
        }
        String low = s.toLowerCase(Locale.US);
        return low.isEmpty() || "true".equals(low) || "false".equals(low) || "null".equals(low)
            || "none".equals(low) || "0".equals(low) || "1".equals(low) || "[]".equals(low)
            || "{}".equals(low) || "?".equals(low) || "<none>".equals(low) || "<virtual>".equals(low)
            || "<unknown ssid>".equals(low)
            || "unknown ssid".equals(low) || "bearer".equals(low) || "basic".equals(low)
            || s.matches("<REDACTED\\w*>");
    }

    private static boolean isModelName(String name) {
        if (name.contains("'s") || name.contains("\u2019s")) {
            return false;
        }
        for (Matcher m = P_WORD.matcher(name); m.find(); ) {
            if (!P_MODEL_WORD.matcher(m.group()).matches()) {
                return false;
            }
        }
        return true;
    }

    /** Matches each name in any spelling, plus its words that are not brand or model words; null if nothing is personal. */
    private static Pattern ownNamePattern(String[] names) {
        StringBuilder full = new StringBuilder();
        StringBuilder words = new StringBuilder();
        for (String name : names) {
            if (name == null || isModelName(name)) {
                continue;
            }
            StringBuilder spelling = new StringBuilder();
            int count = 0;
            for (Matcher m = P_WORD.matcher(name); m.find(); count++) {
                String w = m.group();
                spelling.append(count == 0 ? "" : NAME_GAP).append(w);
                if (w.length() > 1 && !P_NAME_GLUE.matcher(w).matches() && !isModelName(w)) {
                    words.append(words.length() == 0 ? "" : "|").append(w);
                }
            }
            // One word alone keeps its case: a lower-case match would hit ordinary log text.
            full.append(full.length() == 0 ? "" : "|").append(count > 1 ? "(?i:" : "(?:").append(spelling).append(')');
        }
        if (full.length() == 0) {
            return null;
        }
        if (words.length() > 0) {
            full.append("|(?:").append(words).append(")(?:").append(NAME_GAP).append("(?:").append(words).append("))*");
        }
        return Pattern.compile("(?<![\\p{L}\\p{N}])(?:" + full + ")(?![\\p{L}\\p{N}])");
    }

    private static boolean isValidIpv4(String ip) {
        String[] parts = ip.split("\\.");
        if (parts.length != 4) {
            return false;
        }
        for (String part : parts) {
            try {
                int v = Integer.parseInt(part);
                if (v < 0 || v > 255) {
                    return false;
                }
            } catch (NumberFormatException e) {
                return false;
            }
        }
        return !"127.0.0.1".equals(ip) && !"0.0.0.0".equals(ip);
    }

    /** Redacts names, accounts, tokens, serial numbers, SSIDs, addresses, typed keys, and IPs from one log line. */
    String redactLine(String line) {
        if (line.startsWith("===== $ ")) {
            inputDump = line.contains("dumpsys input") || line.contains("getevent");
        }
        String out = ownNames == null ? line : ownNames.matcher(line).replaceAll(DEVICE_NAME);
        // Each guard is text its pattern needs. Without them a full log buffer can hit CMD_TIMEOUT_S and be cut off.
        String low = out.toLowerCase(Locale.US);
        int colons = 0;
        int dashes = 0;
        int dots = 0;
        for (int i = 0; i < low.length(); i++) {
            char c = low.charAt(i);
            colons += c == ':' ? 1 : 0;
            dashes += c == '-' ? 1 : 0;
            dots += c == '.' ? 1 : 0;
        }
        if (low.contains("account")) {
            out = P_ACCOUNT.matcher(out).replaceAll("Account {name=<REDACTED>$1");
        }
        if (hasAny(low, AUTH_HINTS)) {
            out = P_BEARER.matcher(out).replaceAll("$1 <REDACTED>");
            out = P_JWT.matcher(out).replaceAll("<REDACTED_JWT>");
        }
        if (hasAny(low, SECRET_HINTS)) {
            out = redactValues(P_PROP_PRIVATE, out);
            out = redactValues(P_COOKIE_HEADER, out);
            out = redactValues(P_KV_SECRET, out);
        }
        if (low.length() >= 100) {
            out = P_BLOB.matcher(out).replaceAll("<REDACTED_BLOB>");
        }
        if (low.contains("bundle[{")) {
            out = P_BUNDLE.matcher(out).replaceAll("Bundle[<REDACTED>]");
        }
        if (hasAny(low, TEXT_HINTS)) {
            out = redactValues(P_PERSONAL_TEXT, out);
        }
        if (hasAny(low, ID_HINTS)) {
            out = redactValues(P_UNIQUE_ID, out);
            out = redactValues(P_DESCRIPTOR, out);
        }
        if (low.contains("://")) {
            out = P_URL.matcher(out).replaceAll("$1<REDACTED>");
        }
        if (hasAny(low, PLACE_HINTS)) {
            out = P_COORDINATES.matcher(out).replaceAll("$1$2<REDACTED>");
        }
        if (hasAny(low, FILE_HINTS)) {
            out = P_SHARED_FILE.matcher(out).replaceAll("$1<REDACTED_PATH>");
        }
        if (low.contains("\"")) {
            out = P_WIFI_KEY.matcher(out).replaceAll("\"<REDACTED>\"");
        }
        if (hasAny(low, SERVICE_HINTS)) {
            out = P_ADB_SERVICE.matcher(out).replaceAll("adb-<REDACTED>");
            out = P_PHONE.matcher(out).replaceAll("<REDACTED_PHONE>");
        }
        if (low.contains("keyevent")) {
            out = P_TYPED_KEY.matcher(out).replaceAll("$1<KEY>");
        }
        if (low.contains("motionevent")) {
            out = P_TOUCH.matcher(out).replaceAll("$1$2<XY>");
        }
        if (inputDump) {
            out = P_INPUT_ID.matcher(out).replaceAll("<REDACTED>");
        }

        StringBuffer sb = new StringBuffer();
        if (low.contains("@")) {
            Matcher m = P_EMAIL.matcher(out);
            while (m.find()) {
                String domain = m.group(2);
                // Android overlay filenames and versioned HAL library/service names can contain @.
                if (!(m.group(1).endsWith("_") && domain.matches("[A-Z][A-Za-z0-9_]*\\.apk"))
                        && !domain.matches("\\d+\\.\\d+(?:-service(?:[.-].*)?|\\.so)")) {
                    m.appendReplacement(sb, "<REDACTED_EMAIL>");
                }
            }
            m.appendTail(sb);
            out = sb.toString();
        }
        if (colons >= 6 || low.contains("::")) {
            sb.setLength(0);
            Matcher m = P_IPV6.matcher(out);
            while (m.find()) {
                String ip = m.group();
                // Avoid treating timestamps and uncompressed MACs as IPv6.
                int groups = ip.split(":", -1).length;
                if (!"::".equals(ip) && (ip.contains("::") || groups == 8
                        || (groups == 7 && ip.contains(".")))) {
                    m.appendReplacement(sb, "<REDACTED_IP>");
                }
            }
            m.appendTail(sb);
            out = sb.toString();
        }
        if (colons >= 5 || dashes >= 5) {
            sb.setLength(0);
            Matcher m = P_MAC.matcher(out);
            while (m.find()) {
                String mac = m.group(1).toLowerCase(Locale.US).replace('-', ':');
                if (!"00:00:00:00:00:00".equals(mac) && !"ff:ff:ff:ff:ff:ff".equals(mac)) {
                    m.appendReplacement(sb, "<REDACTED_MAC>");
                }
            }
            m.appendTail(sb);
            out = sb.toString();
        }
        if (dots >= 3) {
            sb.setLength(0);
            Matcher m = P_IPV4.matcher(out);
            while (m.find()) {
                if (m.group(1) == null && isValidIpv4(m.group(2))) {
                    m.appendReplacement(sb, "<REDACTED_IP>");
                }
            }
            m.appendTail(sb);
            out = sb.toString();
        }
        return redactNames(out, low);
    }

    /** Replaces device names that may hold a person's name; runs after MAC redaction, whose marker is a context hint. */
    private String redactNames(String line, String low) {
        String out = line;
        if (hasAny(low, NAME_HINTS)) {
            out = redactValues(P_DEVICE_NAME, out, true);
            if (P_NAME_CONTEXT.matcher(out).find()) {
                out = redactValues(P_PLAIN_NAME, out, true);
            }
        }
        if (low.contains("info{\"")) {
            out = redactValues(P_DISPLAY_NAME, out, true);
        }
        if (inputDump) {
            out = redactValues(P_INPUT_NAME, out, true);
        }
        if (low.contains("] ")) {
            out = redactValues(P_BONDED, out, true);
        }
        if (low.contains(", isavailable")) {
            out = P_WIFI_DISPLAY.matcher(out).replaceAll(DEVICE_NAME);
        }
        if (hasAny(low, OWNER_HINTS)) {
            out = P_POSSESSIVE.matcher(out).replaceAll(DEVICE_NAME);
            out = P_OWNED_BY.matcher(out).replaceAll("$1" + DEVICE_NAME);
        }
        return out;
    }

    private static boolean hasAny(String low, String[] hints) {
        for (String hint : hints) {
            if (low.contains(hint)) {
                return true;
            }
        }
        return false;
    }

    private static String redactValues(Pattern pattern, String line) {
        return redactValues(pattern, line, false);
    }

    /** Replaces group 2 of every match, except empty or placeholder values and, for names, plain model names. */
    private static String redactValues(Pattern pattern, String line, boolean name) {
        StringBuffer sb = new StringBuffer();
        Matcher m = pattern.matcher(line);
        while (m.find()) {
            String value = m.group(2);
            if (!isBenignSentinel(value)
                    && !(name && (isModelName(value) || P_COMPONENT.matcher(value.trim()).matches()))) {
                m.appendReplacement(sb, Matcher.quoteReplacement(m.group(1) + (name ? DEVICE_NAME : "<REDACTED>")));
            }
        }
        m.appendTail(sb);
        return sb.toString();
    }

    /**
     * Copies command output line-by-line as clean, redacted UTF-8 text: invalid UTF-8 becomes U+FFFD,
     * control characters other than tab/newline/CR become a visible {@code \xNN}, and PII/secrets are scrubbed.
     */
    void copyText(InputStream in, OutputStream out) throws IOException {
        Reader r = new InputStreamReader(in, "UTF-8");  // InputStreamReader replaces malformed input
        Writer w = new OutputStreamWriter(out, "UTF-8");
        char[] buf = new char[32 * 1024];
        StringBuilder lineBuf = new StringBuilder(256);
        boolean overlong = false;
        for (int n; (n = r.read(buf)) > 0; ) {
            for (int i = 0; i < n; i++) {
                char c = buf[i];
                if (c == '\n') {
                    w.write(overlong ? "[TRUNCATED_OVERLONG_LINE]" : redactLine(lineBuf.toString()));
                    w.write('\n');
                    lineBuf.setLength(0);
                    overlong = false;
                    continue;
                }
                if (overlong) {
                    continue;
                }
                if ((c < 0x20 && c != '\t' && c != '\n' && c != '\r') || c == 0x7f) {
                    lineBuf.append(String.format(Locale.US, "\\x%02x", (int) c));
                } else {
                    lineBuf.append(c);
                }
                if (lineBuf.length() > LINE_FLUSH_CAP) {
                    // A partial line can contain an unrecognizable fragment of a secret.
                    lineBuf.setLength(0);
                    overlong = true;
                }
            }
        }
        if (overlong) {
            w.write("[TRUNCATED_OVERLONG_LINE]");
        } else if (lineBuf.length() > 0) {
            w.write(redactLine(lineBuf.toString()));
        }
        w.flush();
    }

    /** Copies {@code in} to {@code out} without closing either. */
    static void copy(InputStream in, OutputStream out) throws IOException {
        byte[] buf = new byte[64 * 1024];
        for (int n; (n = in.read(buf)) > 0; ) {
            out.write(buf, 0, n);
        }
    }

    private static void write(OutputStream out, String text) throws IOException {
        out.write(text.getBytes("UTF-8"));
    }

    private static String format(String pattern, Date date, TimeZone zone) {
        SimpleDateFormat f = new SimpleDateFormat(pattern, Locale.US);
        f.setTimeZone(zone);
        return f.format(date);
    }

    /** Desktop JVM smoke test: collect into args[0] with the local shell. */
    public static void main(String[] args) throws Exception {
        if (args[0].equals("--selftest")) {
            LogCollector self = new LogCollector(null, new String[0], null);
            ByteArrayOutputStream got = new ByteArrayOutputStream();
            self.runOrFail(false, "printf 'a\\000b\\001c\\377d\\te\\n'", got);
            String want = "a\\x00b\\x01c\ufffdd\te\n";
            if (!want.equals(got.toString("UTF-8"))) {
                throw new AssertionError("copyText: got [" + got.toString("UTF-8") + "] want [" + want + "]");
            }
            String sample = "Account {name=user@gmail.com, type=com.google} [ro.serialno]: [ABC123DEF9] "
                + "SSID=MyHomeNet ip=192.168.1.42 aa:bb:cc:dd:ee:ff vendor_@NfcRROverlayDefault.apk password=None";
            String red = self.redactLine(sample);
            if (red.contains("user@gmail.com") || red.contains("ABC123DEF9") || red.contains("MyHomeNet")
                    || red.contains("192.168.1.42") || red.contains("aa:bb:cc:dd:ee:ff")
                    || !red.contains("vendor_@NfcRROverlayDefault.apk") || !red.contains("password=None")) {
                throw new AssertionError("redactLine failed: " + red);
            }
            System.out.println("selftest OK");
            return;
        }
        boolean tryRoot = false;
        List<String> names = new ArrayList<>();
        for (int i = 1; i < args.length; i++) {
            if ("--name".equals(args[i])) {
                names.add(args[++i]);
            } else {
                tryRoot |= "--root".equals(args[i]);
            }
        }
        new LogCollector(new File(args[0]), names.toArray(new String[0]), new Listener() {
            @Override
            public void onStart(boolean tryRoot, String dirPath) {
                System.out.println("collect dir=" + dirPath + " tryRoot=" + tryRoot);
            }

            @Override
            public void onRootResult(boolean tryRoot, boolean granted, int exitCode) {
                System.out.println("shell tryRoot=" + tryRoot + " granted=" + granted + " exit=" + exitCode);
            }

            @Override
            public void onSection(int index, int total, String entryName) {
                System.out.println("[" + index + "/" + total + "] " + entryName);
            }

            @Override
            public void onZipReady(File zip, long bytes) {
                System.out.println("zip=" + zip + " bytes=" + bytes);
            }

            @Override
            public void onDownloadCopy(boolean ok, String path, int exitCode) {
                System.out.println("download_copy ok=" + ok + " path=" + path + " exit=" + exitCode);
            }
        }).collect(tryRoot);
    }
}
