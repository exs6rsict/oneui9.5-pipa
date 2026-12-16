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
import java.util.Date;
import java.util.Locale;
import java.util.TimeZone;
import java.util.zip.ZipEntry;
import java.util.zip.ZipOutputStream;

/**
 * Runs diagnostic commands via {@code sh -c} (default privileged mode) or optional {@code su -c}
 * and streams each section into one zip. Uses only java.* so build_vps.sh can smoke-test it on the host JVM.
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
            "id", "getenforce", "cat /proc/self/attr/current"},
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
            "dumpsys display", "dumpsys window displays", "dumpsys activity top"},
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
            "ls -la /data/adb /data/adb/ksu /data/adb/ksu/temporary-root /data/adb/modules*"},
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
            "dumpsys display", "dumpsys window displays", "dumpsys activity top"},
    };

    static final String[][] SECTIONS = ROOT_SECTIONS;

    /** Selects clean authorized probes for non-root mode or full raw probes when root is granted. */
    static String[][] sectionsForMode(boolean root) {
        return root ? ROOT_SECTIONS : NON_ROOT_SECTIONS;
    }

    private final File dir;
    private final Listener listener;

    LogCollector(File dir, Listener listener) {
        this.dir = dir;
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
    static int runOrFail(boolean root, String script, OutputStream out) throws IOException, InterruptedException {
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

    /**
     * Copies command output as clean UTF-8 text so every section stays greppable: invalid UTF-8 becomes U+FFFD
     * and control characters other than tab/newline/CR become a visible {@code \xNN}.
     */
    static void copyText(InputStream in, OutputStream out) throws IOException {
        Reader r = new InputStreamReader(in, "UTF-8");  // InputStreamReader replaces malformed input
        Writer w = new OutputStreamWriter(out, "UTF-8");
        char[] buf = new char[32 * 1024];
        StringBuilder sb = new StringBuilder(buf.length + 64);
        for (int n; (n = r.read(buf)) > 0; ) {
            sb.setLength(0);
            for (int i = 0; i < n; i++) {
                char c = buf[i];
                if ((c < 0x20 && c != '\t' && c != '\n' && c != '\r') || c == 0x7f) {
                    sb.append(String.format(Locale.US, "\\x%02x", (int) c));
                } else {
                    sb.append(c);
                }
            }
            w.write(sb.toString());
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

    /** Host smoke test used by build_vps.sh: collect into args[0] with the host's own shell. */
    public static void main(String[] args) throws Exception {
        if (args[0].equals("--selftest")) {
            ByteArrayOutputStream got = new ByteArrayOutputStream();
            runOrFail(false, "printf 'a\\000b\\001c\\377d\\te\\n'", got);
            String want = "a\\x00b\\x01c\ufffdd\te\n";
            if (!want.equals(got.toString("UTF-8"))) {
                throw new AssertionError("copyText: got [" + got.toString("UTF-8") + "] want [" + want + "]");
            }
            System.out.println("selftest OK");
            return;
        }
        boolean tryRoot = args.length > 1 && "--root".equals(args[1]);
        new LogCollector(new File(args[0]), new Listener() {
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
