# OneUI95 Log Reporter

Diagnostic APK (`com.pipa.port95.logreporter`, version 2.4 / versionCode 7, minSdk 23 / targetSdk 29) that gathers diagnostic logs from the pipa One UI 9.5 port into one zip archive. Built directly with `aapt`, `javac`, `dalvik-exchange`, and `apksigner` with no Gradle and no AndroidX.

## Privileged installation and Option A mode

v2.4 keeps Option A (clean non-root default with optional root override), waits for the log-access prompt before it dumps the log buffers, and no longer resizes them:

- Install the APK at `/system/priv-app/OneUI95LogReporter/OneUI95LogReporter.apk`.
- Install `privapp-permissions-port95-logreporter.xml` at `/system/etc/permissions/privapp-permissions-port95-logreporter.xml`.
- Allowlisted permissions: `android.permission.READ_LOGS`, `android.permission.DUMP`, and `android.permission.PACKAGE_USAGE_STATS`.
- Default non-root mode (`NON_ROOT_SECTIONS`) runs via `sh -c` without probing `su`. It queries only authorized named properties (`getprop <key>`), `logcat` buffers (including `logcat -b kernel` and `logcat -L`), `pm`, `wm`, `settings`, `cmd overlay`, and public `dumpsys` interfaces (`usb`, `battery`, `thermalservice`, `audio`, `media.audio_flinger`, `display`, `window displays`, `activity top`, `input`, `overlay`, `dropbox` crash entries) so it causes zero SELinux denial spam under the dedicated `port95_logreporter` domain. Root-only sections emit `[root required]` status notes instead of issuing forbidden reads.
- Turning on **Include root-only logs (su)** probes `su -c id`. When granted, `ROOT_SECTIONS` runs full raw probes (`/sys/fs/pstore/*`, `/proc/last_kmsg`, raw `dmesg`, unrestricted `getprop`, `/proc/mounts`, `/data/adb` directory listings, `/config/usb_gadget`, `/sys/class/power_supply`, `/sys/class/thermal`, `/data/tombstones`, `getevent -lpi`, the permissive domains in the shipped SELinux policy, `ps -A`, `service list`) and copies the zip to `/sdcard/Download/`. If `su` is denied, it falls back to `sh -c` and `NON_ROOT_SECTIONS`.

## Privacy

Review the zip before you share it. The app shows this reminder above **Share ZIP**, because automatic redaction can miss personal data.

`LogCollector.redactLine` rewrites every line before it reaches the zip:

| Data | Written as |
|---|---|
| This tablet's own name (`device_name`, `bluetooth_name`) in any spelling, and each personal word in it | `<DEVICE_NAME>` |
| Names of other devices: Bluetooth, Quick Share, Smart View, media routes, input devices, `X's AirPods`, `iPhone milik X` | `<DEVICE_NAME>`, unless every word is a brand, model, or device type |
| Accounts, contacts, notification and reminder text, `Bundle[...]` contents, file names | `<REDACTED>` |
| Tokens, passwords, cookies, serial numbers, chip ID, IMEI, advertising and account IDs, SSIDs, coordinates | `<REDACTED>` |
| Email addresses, phone numbers, MAC and IP addresses | `<REDACTED_EMAIL>`, `<REDACTED_PHONE>`, `<REDACTED_MAC>`, `<REDACTED_IP>` |
| Paths in shared storage, URL paths, long keys and encrypted app logs | `<REDACTED_PATH>`, `<REDACTED>`, `<REDACTED_BLOB>` |
| `dumpsys input`: unique IDs, descriptors, locations, typed keys, touch positions | `<REDACTED>`, `<KEY>`, `<XY>` |

The app never records typed keys: `getevent -lpi` lists devices and exits. It runs no command that dumps accounts, contacts, messages, notifications, the clipboard, saved Wi-Fi networks, or paired devices. If the tablet's own name cannot be read, collection stops with an error.

Limits: the zip still lists installed apps and running processes. A name that appears in free text, without a known key and not as this tablet's name, can remain.

## Tablet UI and localization

- Adaptive One UI-inspired Light and Dark themes (`res/values/`, `res/values-night/`).
- Compact portrait layout (`res/layout/activity_main.xml`) and two-column landscape tablet layout (`res/layout-sw600dp-land/activity_main.xml`).
- Live permission badge showing whether `READ_LOGS` and `DUMP` are active, determinate `0..12` progress bar, primary collection button, `Share ZIP` and `Save As...` export actions, optional root switch (off by default), selectable monospace console, and a review reminder above the export buttons.
- Automatic system language localization in English (`res/values/strings.xml`) and Bahasa Indonesia (`res/values-in/strings.xml`).

## Use on the tablet

1. Open **OneUI95 Log Reporter** and tap **Collect All Logs (.zip)** (or **Kumpulkan Semua Log (.zip)** in Indonesian).
2. Without root, Android asks whether the app may read all device logs. Keep the app open and answer within 70 seconds. After a denial or a missed prompt, `01_logcat_all.txt` shows `Unexpected EOF!` with `exit=1` and the `logcat` output stays empty. Wait a minute, then collect again.
3. The zip `pipa-oneui95-logs-YYYYMMDD-HHMMSS.zip` is written to `/sdcard/Android/data/com.pipa.port95.logreporter/files/`. When root is enabled and granted, it is also copied to `/sdcard/Download/`.
4. **Share ZIP** sends the newest zip through a read-only `content://` URI. **Save As...** saves it through the system file picker without needing storage permissions.

## Zip contents

| Entry | Non-root default | Optional root (`su`) |
|---|---|---|
| `00_summary.txt` | Mode, UTC/local time, `id`, `uname -a`, `getenforce`, named `getprop <key>` summary, `pm list packages -U`, density check (`wm density`/`wm size`, `display_density_forced`, `dumpsys display` density lines) | Adds `ksud --version` and `getprop` boot/traced queries |
| `01_logcat_all.txt`, `02_logcat_errors.txt` | `logcat -b all -d -v threadtime` (all, and `*:E`); `01` prints buffer sizes, then waits for the log-access prompt with `logcat -b main -m 1 -v brief >/dev/null` | Same, without the wait (root gets no prompt) |
| `03_dmesg.txt` | `[root required]` note plus `logcat -b kernel -d -v threadtime` | `dmesg -T \|\| dmesg` plus `logcat -b kernel -d -v threadtime` |
| `04_pstore_last_kmsg.txt` | `[root required]` note plus previous-boot `logcat -L -b all -d -v threadtime` | `/sys/fs/pstore/*`, `/proc/last_kmsg`, `logcat -L`, `/data/local/tmp/boot*.log` |
| `05_avc_ksu_bpf_erofs.txt` | `[root required]` note plus `logcat` all and kernel AVC/KSU/EROFS/BPF filters | `dmesg` and `logcat` AVC/KSU/EROFS/BPF filters |
| `06_getprop.txt` | `[root required]` note plus 23 named `getprop <key>` queries | Full `getprop` |
| `07_mounts_selinux_ksu.txt` | `[root required]` notes plus `id`, `getenforce`, `/proc/self/attr/current` | `/proc/mounts`, `/proc/self/attr/current`, `ls -la` of `/data/adb` directories (listings only, never file contents such as `state.key`), permissive domains from `/system/product/etc/selinux/product_sepolicy.cil` |
| `08_usb_battery_thermals.txt` | `[root required]` note plus `dumpsys usb`, `dumpsys battery`, `dumpsys thermalservice` | `/config/usb_gadget` tree and values, `/sys/class/power_supply/*`, `thermal_zone*` |
| `09_ps_services.txt` | `[root required]` note plus `getprop init.svc.adbd`, `init.svc.surfaceflinger`, `init.svc.audioserver` | `ps -A`, `init.svc.*` props, `service list` |
| `10_packages_rro_display.txt` | `pm list packages -f -U`, `cmd overlay list`/`dump`, `dumpsys overlay`, `dumpsys package com.port95.pipa.privacy.rro`, `ls -l /system/product/overlay /data/resource-cache`, `wm size`, `wm density` | Same |
| `11_dumpsys.txt` | `[root required]` note plus `dumpsys dropbox --print` (`system_server_crash`, `system_app_crash`), `dumpsys audio`, `dumpsys media.audio_flinger`, `dumpsys display`, `dumpsys window displays`, `dumpsys activity top`, `dumpsys input` | Adds `ls -l /data/tombstones`, full `dumpsys dropbox --print`, `usb`, `battery`, `thermalservice`, `getevent -lpi` |

Each command appears as `===== $ <cmd>` followed by its output and `----- exit=<code>`. Control bytes other than tab/newline/CR are escaped as `\xNN`, and invalid UTF-8 as U+FFFD. Lines exceeding 65,536 characters after control-byte escaping are replaced in full with `[TRUNCATED_OVERLONG_LINE]` to prevent partial secrets from escaping at the buffer boundary. Each command has a 90 s timeout (exit 124 means timeout).
