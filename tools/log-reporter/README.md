# OneUI95 Log Reporter

Diagnostic APK (`com.pipa.port95.logreporter`, version 2.2 / versionCode 5, minSdk 23 / targetSdk 29) that gathers diagnostic logs from the pipa One UI 9.5 port into one zip archive. Built directly with `aapt`, `javac`, `dalvik-exchange`, and `apksigner` with no Gradle and no AndroidX.

## Privileged installation and Option A mode

v2.2 keeps Option A (clean non-root default with optional root override) and adds streaming privacy redaction (`LogCollector.redactLine`) scrubbing account names, emails, Bearer/JWT tokens, cookies/secrets, device serial numbers, Wi-Fi SSIDs, MAC addresses, and IP addresses before writing to the zip:

- Install the APK at `/system/priv-app/OneUI95LogReporter/OneUI95LogReporter.apk`.
- Install `privapp-permissions-port95-logreporter.xml` at `/system/etc/permissions/privapp-permissions-port95-logreporter.xml`.
- Allowlisted permissions: `android.permission.READ_LOGS`, `android.permission.DUMP`, and `android.permission.PACKAGE_USAGE_STATS`.
- Default non-root mode (`NON_ROOT_SECTIONS`) runs via `sh -c` without probing `su`. It queries only authorized named properties (`getprop <key>`), `logcat` buffers (including `logcat -b kernel` and `logcat -L`), `pm`, `wm`, `settings`, `cmd overlay`, and public `dumpsys` interfaces (`usb`, `battery`, `thermalservice`, `audio`, `media.audio_flinger`, `display`, `window displays`, `activity top`, `overlay`, `dropbox` crash entries) so it causes zero SELinux denial spam under the dedicated `port95_logreporter` domain. Root-only sections emit `[root required]` status notes instead of issuing forbidden reads.
- Turning on **Include root-only logs (su)** probes `su -c id`. When granted, `ROOT_SECTIONS` runs full raw probes (`/sys/fs/pstore/*`, `/proc/last_kmsg`, raw `dmesg`, unrestricted `getprop`, `/proc/mounts`, `/data/adb` directory listings, `/config/usb_gadget`, `/sys/class/power_supply`, `/sys/class/thermal`, `/data/tombstones`, `ps -A`, `service list`) and copies the zip to `/sdcard/Download/`. If `su` is denied, it falls back to `sh -c` and `NON_ROOT_SECTIONS`.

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

| Entry | Non-root default | Optional root (`su`) |
|---|---|---|
| `00_summary.txt` | Mode, UTC/local time, `id`, `uname -a`, `getenforce`, named `getprop <key>` summary, `pm list packages -U`, density check (`wm density`/`wm size`, `display_density_forced`, `dumpsys display` density lines) | Adds `ksud --version` and `getprop` boot/traced queries |
| `01_logcat_all.txt`, `02_logcat_errors.txt` | `logcat -b all -d -v threadtime` (all, and `*:E`); `01` prints buffer sizes and sets `logcat -b all -G 16M` | Same |
| `03_dmesg.txt` | `[root required]` note plus `logcat -b kernel -d -v threadtime` | `dmesg -T \|\| dmesg` plus `logcat -b kernel -d -v threadtime` |
| `04_pstore_last_kmsg.txt` | `[root required]` note plus previous-boot `logcat -L -b all -d -v threadtime` | `/sys/fs/pstore/*`, `/proc/last_kmsg`, `logcat -L`, `/data/local/tmp/boot*.log` |
| `05_avc_ksu_bpf_erofs.txt` | `[root required]` note plus `logcat` all and kernel AVC/KSU/EROFS/BPF filters | `dmesg` and `logcat` AVC/KSU/EROFS/BPF filters |
| `06_getprop.txt` | `[root required]` note plus 23 named `getprop <key>` queries | Full `getprop` |
| `07_mounts_selinux_ksu.txt` | `[root required]` note plus `id`, `getenforce`, `/proc/self/attr/current` | `/proc/mounts`, `/proc/self/attr/current`, `ls -la` of `/data/adb` directories (listings only, never file contents such as `state.key`) |
| `08_usb_battery_thermals.txt` | `[root required]` note plus `dumpsys usb`, `dumpsys battery`, `dumpsys thermalservice` | `/config/usb_gadget` tree and values, `/sys/class/power_supply/*`, `thermal_zone*` |
| `09_ps_services.txt` | `[root required]` note plus `getprop init.svc.adbd`, `init.svc.surfaceflinger`, `init.svc.audioserver` | `ps -A`, `init.svc.*` props, `service list` |
| `10_packages_rro_display.txt` | `pm list packages -f -U`, `cmd overlay list`/`dump`, `dumpsys overlay`, `dumpsys package com.port95.pipa.privacy.rro`, `ls -l /system/product/overlay /data/resource-cache`, `wm size`, `wm density` | Same |
| `11_dumpsys.txt` | `[root required]` note plus `dumpsys dropbox --print` (`system_server_crash`, `system_app_crash`), `dumpsys audio`, `dumpsys media.audio_flinger`, `dumpsys display`, `dumpsys window displays`, `dumpsys activity top` | Adds `ls -l /data/tombstones`, full `dumpsys dropbox --print`, `usb`, `battery`, `thermalservice` |

Each command appears as `===== $ <cmd>` followed by its output and `----- exit=<code>`. Control bytes other than tab/newline/CR are escaped as `\xNN`, invalid UTF-8 as U+FFFD, and sensitive PII/session values are scrubbed in stream. Lines exceeding 65,536 characters after control-byte escaping are replaced in full with `[TRUNCATED_OVERLONG_LINE]` to prevent partial secrets from escaping at the buffer boundary. Each command has a 90 s timeout (exit 124 means timeout).

## Build on Linux host

```sh
bash tools/log-reporter/build_vps.sh
```

The signing key and its password live under `~/oneui9.5-pipa/log-reporter-build/keystore/` (local only, never committed) and must be preserved across updates.

Offline checks: `python3 -I -W error::ResourceWarning -m unittest discover -s tests -p "test_log_reporter.py" -v` (set `LOG_REPORTER_APK=<path>` to test a specific APK).
