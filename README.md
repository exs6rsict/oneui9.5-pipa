# One UI 9.5 for Xiaomi Pad 6 (`pipa`)

One UI 9.5 (Android 17, SDK 37.2) port for Xiaomi Pad 6 (`pipa`, SM8250 / SD870), Slot A, running kernel `4.19.246-N0-kernel+` with SukiSU Nova and SELinux Enforcing.

## Current release

- **Version:** `v1` (`.p95a21`)
- **Format:** Single Slot A `super.img` clean-flash archive (`boot.img`, `vendor_boot.img`, `dtbo.img`, `vbmeta.img`, `super.img`) flashed directly from bootloader mode.
- **Changes:** See [CHANGELOG.md](CHANGELOG.md).

## v2 in testing (`.p95a25`)

Boot 25 (`.p95a25`) booted on the owner's tablet after a clean flash on 2026-12-23: `zygote64` only, SELinux Enforcing, no tombstones, CSC `XID` picked by MultiCSC, and Slot A marked successful. The v2 changes are listed in [CHANGELOG.md](CHANGELOG.md).

Builds `.p95a23` and `.p95a24` do not boot. Their Tethering module has no 32-bit library, so the 32-bit zygote aborts while it preloads `libandroid.so` and init restarts both zygotes in a loop. `.p95a25` runs a 64-bit-only userspace, and `scripts/abi_gate.py` now checks every build for this class of missing library.

### Known bugs in v2 testing (`.p95a25`, fixes in progress)

- **Magnetic cover sleep:** the hall sensor reports `SW_LID`, but `lid_behavior` stays unset, so closing the folio does not turn off the screen. The seed script was left out of the build.
- **Eye comfort shield and Color filter:** the toggles change nothing. Samsung's `BLF2` color matrix never reaches SurfaceFlinger, and Color filter writes `/sys/class/mdnie/mdnie/color_lens`, which `pipa` does not have. Extra dim and Color inversion work.
- **Smart View permission page:** the permission toggle opens an empty App info page because `com.samsung.android.audiomirroring` and the `com.samsung.android.appcast.state` provider are missing.
- **Link to Windows:** pairing and sign-in work, but the connection times out. A test on a private network is still pending.
- **32-bit-only apps:** apps without `arm64-v8a` code cannot be installed. Every preinstalled app has 64-bit code.
- **Battery Protection:** the menu and the K1 kernel backend are active, but the 80 to 100% stop point has not been tested yet.

### Known bugs in v1 (`.p95a21`, fixed in v2 unless listed above)

- **Single-region CSC:** v1 defaults to `XID` / `ID`, which breaks Samsung Account login for non-Indonesian users (standalone MultiCSC module or built-in MultiCSC planned in v2).
- **Missing or broken apps and features in v1:** Quick Share (`AllShareAware`), Hotspot and USB tethering (`com.google.android.tethering` backend), `SamsungMessages` for Call & Message Continuity (CMC), magnetic cover folio sleep (`lid_behavior`), 3-app split screen, SukiSU Nova preload, and clean-flash preload installer permissions.
- **Phone identity in Play Store:** `init` overrides global `ro.product.model` / `ro.product.name` with `SM-S948B` / `m3qxxx`; full `SM-X910` / `gts9uwifixx` tablet identity with Dolby pairing is planned in v2.
- **Maximum Battery Saver crash:** toggling Maximum Battery Saver crashes `system_server` in `PDSHandler` because `SDHMS` is absent (same-size null-safe patch planned in v2).
- **Battery Protection threshold no-op:** One UI writes missing Samsung sysfs `batt_full_capacity`; a `pipa` `battery_input_suspend` backend (`80/85/90/95%`) is planned in v2.
- **USB DAC audio routing missing:** `audio_policy_configuration_sec.xml` omits `usb_audio_policy_configuration.xml` (planned in v2).
- **Gboard crash on kernel 4.19:** `libmemorybudgetmanager.so` reads missing cgroup v2 `memory.events.local` (4-byte guard planned in v2).
- **Dual-boot storage rounding:** Settings, Device Care, and My Files round `/data` + `/system` up to the next power of two, displaying unused partition gap as System on dual-boot layouts (dynamic 25% threshold patch planned in v2).
- **Link to Windows companion missing:** `LinkToWindowsService` is present, but `com.microsoft.appmanager` (`YourPhone_P1_5`) is not preloaded in v1.

## Omitted features and hardware limits

- **Cellular calls and SMS:** `pipa` is Wi-Fi-only with no modem (`noril=yes`, `config_voice_capable=false`). Use Samsung Call & Message Continuity (CMC) with a linked Samsung phone instead.
- **Screen resolution menu (hidden):** the `pipa` LCD exposes only one physical mode (`2880x1800`), so One UI's resolution switcher broke display density. Screen zoom and `280` dpi remain available.
- **Adaptive color tone (hidden):** `pipa` has no Samsung CCT sensor.
- **Quick Share offline AirDrop to iOS:** `MoseyApp` and `mosey_server` are present, but `pipa`'s B0 `qca_cld3_qca6390.ko` Wi-Fi driver lacks `ART_*` commands, Google OUI `0x001A11` vendor capability commands, and raw radiotap TX injection. Use Quick Share QR code or Samsung Cloud link sharing for iOS transfers.
- **5-app split screen:** One UI 9.5 structurally limits split screen to 3 panes (`MAIN`, `SIDE`, `CELL`). Pop-up view already allows 5 active floating windows and 20 minimized pop-ups, separate from split panes.
- **Fast Charging toggle (`AFC`):** Samsung's toggle writes missing `afc_disable` and fails silently with `ENOENT`. Hardware QC/PD fast charging continues to work normally.
- **Samsung DeX:** the Samsung DeX package is absent from this system base. Wired DP Alt Mode (AOSP display out), Smart View, Second Screen, and Widevine L1/L3 level require live hardware verification.
- **Samsung `SDHMS`:** intentionally omitted because it is tuned for S26 thermal/power hardware and is not shipped in B0 or D2.
- **Xiaomi Smart Pen Gen 2 and magnetic pogo-pin keyboard:** native B0 HALs (`ITouchFeature`, `keyboardnanoapp`) are kept without community forced-120 Hz or `dmesg -cw` modules; live pairing and input require device testing.
- **Play Integrity:** fails `BASIC`, `DEVICE`, and `STRONG` because the bootloader is unlocked and debug/root builds are active.

## Dual-boot warning

Read this before flashing:

1. Flash scripts clean flash immediately with no prompt. They erase `metadata` and format `userdata` as `f2fs`, wiping all Android apps and internal data.
2. `super.img` overwrites the dynamic `super` table (`0x220000000` bytes). It populates the five Slot A logical partitions (`odm_a`, `product_a`, `system_a`, `system_ext_a`, `vendor_a`) and sets all five dynamic Slot B partitions (`*_b` inside `super`) to `0` bytes. Any second Android ROM inside `super` Slot B will be wiped.
3. If your tablet dual-boots Linux, Windows, or another OS in dedicated partitions, verify active slot `a` (`fastboot getvar current-slot`) and confirm your partition layout keeps standard `super` and `userdata` boundaries before flashing.
4. Physical `*_b` partitions, `persist`, GPT, modem/bootloader firmware, and separate non-Android partitions are not written. Always back up first.

## Repository layout

| Path | Content |
| --- | --- |
| [CHANGELOG.md](CHANGELOG.md) | Release changelog |
| `patches/` | Kernel patches for `4.19.246-N0-kernel+` |
| `scripts/`, `tests/` | Offline image, EROFS, LP layout, SELinux repack, and verification tools |
| `tools/log-reporter/` | On-device `OneUI95 Log Reporter` diagnostic APK source and build script |

## Credits

- One UI 8.0 `pipa` port (`vendor`, `odm`, `product`, `system_ext`, `vendor_boot`, `dtbo`, `vbmeta` on HyperOS `OS2.0.13.0.UMZCNXM`) and One UI porting guidance: `@ProNoobBro` (Telegram)
- Kernel `4.19.246-N0-kernel+` (N0 kernel) with SukiSU Nova: `@CuriousNom`
- Guidance: `@Dark1638`
- One UI 9.5 system base: XGSI One UI 9.5 GSI (`SM-S948B`, `S948BXXU6ZZKN`)
- One UI 9.5 apps and Settings resources: OneOS S26 Ultra One UI 9.5
- Dolby tuning reference: Galaxy Tab S9 (`gts9wifi`) `dax-default.xml` from LineageOS

Unofficial community port with no warranty. Samsung, Xiaomi, and Qualcomm own their respective software.
