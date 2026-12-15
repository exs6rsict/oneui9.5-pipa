# OneUI95 Log Reporter

Diagnostic APK (`com.pipa.port95.logreporter`, version 2.0 / versionCode 3, minSdk 23 / targetSdk 29) that gathers diagnostic logs from the pipa One UI 9.5 port into one zip archive. Built directly with `aapt`, `javac`, `dalvik-exchange`, and `apksigner` with no Gradle and no AndroidX.

## Privileged installation and Option A mode

v2.0 uses Option A (non-root default with optional root override):

- Install the APK at `/system/priv-app/OneUI95LogReporter/OneUI95LogReporter.apk`.
- Install `privapp-permissions-port95-logreporter.xml` at `/system/etc/permissions/privapp-permissions-port95-logreporter.xml`.
- Allowlisted permissions: `android.permission.READ_LOGS`, `android.permission.DUMP`, and `android.permission.PACKAGE_USAGE_STATS`.
- Default collection runs directly via `sh -c` without probing `su`, so SukiSU never pops up a root prompt unless you turn on **Include root-only logs (su)**.
- Turning on the optional root toggle probes `su -c id` (falling back to `sh -c` if denied) to capture root-only sources such as `/sys/fs/pstore/*`, `/proc/last_kmsg`, raw `dmesg`, and `/data/adb` directory listings.

## Tablet UI and localization

- Adaptive One UI-inspired Light and Dark themes (`res/values/`, `res/values-night/`).
- Compact portrait layout (`res/layout/activity_main.xml`) and two-column landscape tablet layout (`res/layout-sw600dp-land/activity_main.xml`).
- Live permission badge showing whether `READ_LOGS` and `DUMP` are active, determinate `0..12` progress bar, primary collection button, `Share ZIP` and `Save As...` export actions, optional root switch (off by default), and selectable monospace console.
- Automatic system language localization in English (`res/values/strings.xml`) and Bahasa Indonesia (`res/values-in/strings.xml`).

## Use on the tablet

1. Open **OneUI95 Log Reporter** and tap **Collect All Logs (.zip)** (or **Kumpulkan Semua Log (.zip)** in Indonesian).
2. The zip `pipa-oneui95-logs-YYYYMMDD-HHMMSS.zip` is written to `/sdcard/Android/data/com.pipa.port95.logreporter/files/`. When root is enabled and granted, it is also copied to `/sdcard/Download/`.
3. **Share ZIP** sends the newest zip through a read-only `content://` URI. **Save As...** saves it through the system file picker without needing storage permissions.

## Zip contents

| Entry | Source |
|---|---|
| `00_summary.txt` | Mode, UTC and local time, `su` probe status, `id`, `uname -a`, `getenforce`, key props (incl. USB, `sys.boot_completed`, boot reason/times), `ksud --version`, Boot Control package/UID, density check (`wm density`/`wm size`, `display_density_forced`, `dumpsys display` density lines) |
| `01_logcat_all.txt`, `02_logcat_errors.txt` | `logcat -b all -d -v threadtime` (all, and `*:E`); `01` also prints buffer sizes and runs `logcat -b all -G 16M` |
| `03_dmesg.txt` | `dmesg -T \|\| dmesg`, plus `logcat -b kernel -d -v threadtime` for privileged non-root kernel/AVC capture |
| `04_pstore_last_kmsg.txt` | `/sys/fs/pstore/*`, `/proc/last_kmsg`, previous-boot `logcat -L`, and `/data/local/tmp/boot*.log` |
| `05_avc_ksu_bpf_erofs.txt` | `dmesg` filtered for `avc:\|denied\|sukisu\|ksu\|erofs\|bpf\|traced`, plus `logcat` AVCs |
| `06_getprop.txt` | `getprop` |
| `07_mounts_selinux_ksu.txt` | `/proc/mounts`, own SELinux context, `ls -la` of `/data/adb`, `ksu`, `temporary-root`, `modules*` (listings only, never file contents such as `state.key`) |
| `08_usb_battery_thermals.txt` | `/config/usb_gadget` tree and values, `g1/configs/b.1` links and configuration string, `/sys/class/power_supply/*`, `thermal_zone*` |
| `09_ps_services.txt` | `ps -A`, `init.svc.*` props, `service list` |
| `10_packages_rro_display.txt` | `pm list packages -f -U`, `cmd overlay list`/`dump`, `dumpsys overlay`, `dumpsys package com.port95.pipa.privacy.rro`, `ls -l /system/product/overlay /data/resource-cache`, `wm size`, `wm density` |
| `11_dumpsys.txt` | `dumpsys dropbox --print` for `system_server_crash` and `system_app_crash`, `ls -l /data/tombstones`, full dropbox, usb, battery, display, window displays, activity top |

Each command appears as `===== $ <cmd>` followed by its output and `----- exit=<code>`. Control bytes other than tab/newline/CR are escaped as `\xNN` and invalid UTF-8 as U+FFFD. Each command has a 90 s timeout (exit 124 means timeout).

## Build on pipa-jakarta-vps

```sh
rsync -a --delete tools/log-reporter/ pipa-jakarta-vps:oneui9.5-pipa/log-reporter-build/src/
ssh pipa-jakarta-vps 'flock /root/heavy.lock bash ~/oneui9.5-pipa/log-reporter-build/src/build_vps.sh'
scp pipa-jakarta-vps:oneui9.5-pipa/log-reporter-build/out/{OneUI95-LogReporter.apk,SHA256SUMS} artifacts/log-reporter/
```

The signing key and its password live under `~/oneui9.5-pipa/log-reporter-build/keystore/` on the VPS and must be preserved across updates.

Offline checks: `python3 -I -W error::ResourceWarning -m unittest discover -s tests -p "test_log_reporter.py" -v` (set `LOG_REPORTER_APK=<path>` to test a specific APK).
