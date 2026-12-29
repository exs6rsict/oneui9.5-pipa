# One UI 9.5 for Xiaomi Pad 6 (`pipa`)

One UI 9.5 (Android 17, SDK 37.2) port for Xiaomi Pad 6 (`pipa`, SM8250 / SD870), Slot A, running kernel `4.19.246-N0-kernel+` with SukiSU Nova. SELinux runs in Enforcing mode with a partly permissive policy (see [SELinux status](#selinux-status)).

## Current release

- **Version:** `v1` (`.p95a21`)
- **Format:** Single Slot A `super.img` clean-flash archive (`boot.img`, `vendor_boot.img`, `dtbo.img`, `vbmeta.img`, `super.img`) flashed directly from bootloader mode.
- **Changes:** See [CHANGELOG.md](CHANGELOG.md).

## v2 shared with testers (`.p95a27`)

v2 (`.p95a27`) went out to testers. It is not a public release yet, so `v1` stays the current release.

`.p95a27` adds Xiaomi Smart Pen input, SELinux enforcement for Android and Samsung apps, a fix for a cover that woke a sleeping screen, and Log Reporter 2.3. It booted on a Xiaomi Pad 6 on 2026-12-23 after a dirty flash from `.p95a26`, with no tombstones. Pen input, the cover fix, and the earlier features still need a retest under the new SELinux rules.

`.p95a26` booted on a Xiaomi Pad 6 on 2026-12-23 after a dirty flash from `.p95a25`. Its four fixes work on the device: magnetic cover sleep, Eye comfort shield, Color filter, and the Smart View permission page. A clean flash was last tested with `.p95a25`: `zygote64` only, no tombstones, CSC `XID` picked by MultiCSC, and Slot A marked successful. The v2 changes are listed in [CHANGELOG.md](CHANGELOG.md).

Builds `.p95a23` and `.p95a24` do not boot. Their Tethering module has no 32-bit library, so the 32-bit zygote aborts while it preloads `libandroid.so` and init restarts both zygotes in a loop. `.p95a25` runs a 64-bit-only userspace, and every build now goes through an offline check for this class of missing library.

### SELinux status

`getenforce` prints `Enforcing` in every release, but the policy marks many domains as permissive. Android logs a violation in a permissive domain and lets it through. Earlier versions of this README said "SELinux Enforcing" without that limit, which was wrong.

| Build | Permissive domains | App domains |
| --- | ---: | --- |
| `.p95a21` (v1) to `.p95a26` | 185 | mostly permissive |
| `.p95a27` | 172 | enforced, except three Qualcomm vendor app domains |

In `.p95a27`, `init`, `zygote`, `system_server`, Bluetooth, radio, the network stack, the ADB shell, and most vendor services are still permissive. Later builds will enforce them in stages.

### Known bugs in v2 (`.p95a27`)

- **Instagram Reels look blue or show colored lines:** the 2021 Adreno Vulkan driver renders the video surface with the wrong colors. With `setprop debug.hwui.renderer skiagl` (root, lost on reboot) and Instagram restarted, the colors are normal. The next build switches the UI renderer to OpenGL.
- **Animations stutter:** the ART profiles shipped with the system base no longer match `framework.jar` and `services.jar`, so most framework code runs without ahead-of-time compiled code. Compiling the launcher with `speed` cut dropped frames from 12.6% to 7.3% in one hand test. The next build fixes the profile and compiles `system_server` with `speed`. This is not tested on a tablet yet.
- **DeX and screen mirroring stay at 60 Hz:** Samsung's desktop mode holds a low refresh rate token on every display. The monitor in one test offered 1080p at 120 Hz. The next build removes the token.
- **Quick Share to Samsung phones:** Samsung devices do not appear, because the Quick Share helper asks for a Samsung Wi-Fi vendor service that the Xiaomi vendor does not have. The next build uses the standard Android Wi-Fi Direct path instead.
- **Call Sync:** calls do not reach the tablet, because the app that handles Call Sync calls is missing. The next build adds it.
- **Log Reporter 2.3:** if the log access prompt stays open for more than five seconds, `01_logcat_all.txt` can lack the full log even when the error log has entries. Check the file before sharing the ZIP. Log Reporter 2.4 in the next build waits for the prompt.
- **Smart View mirroring:** Wi-Fi Display is off (`config_enableWifiDisplay=false`), so mirroring to a TV is unproven.
- **Link to Windows:** pairing and sign-in work, but the connection times out. A test on a private network is still pending.
- **32-bit-only apps:** apps without `arm64-v8a` code cannot be installed. Every preinstalled app has 64-bit code.
- **Battery Protection:** the menu and the K1 kernel backend are active, but the 80 to 100% stop point has not been tested yet.
- **Always On Display under a closed cover:** with AOD on, closing the cover while the tablet already sleeps leaves AOD showing.
- **Bluetooth AVRCP version in Developer options (`.p95a27`):** SELinux blocks this setting, so Settings is expected to close when you pick a value. Not tested on a tablet.
- **Emergency calls over Call Sync (next build):** this tablet is not an emergency calling device. Use your phone. An emergency call from the tablet fails when:
  1. Call Sync is off, the tablet has no Wi-Fi, or the phone is not connected.
  2. Another call is in progress and the phone does not support emergency calls over Call Sync.
  3. Another outgoing call is still ringing, or one call is active while another is on hold.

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
- **AirDrop via Quick Share:** not available in the public ROM. The [L3c experiment](AIRDROP.md#l3c-offline-results) passed offline checks. We still need to test discovery and file transfers with an iPhone. For now, use a Quick Share QR code or a Samsung Cloud link.
- **5-app split screen:** One UI 9.5 structurally limits split screen to 3 panes (`MAIN`, `SIDE`, `CELL`). Pop-up view already allows 5 active floating windows and 20 minimized pop-ups, separate from split panes.
- **Fast Charging toggle (`AFC`):** Samsung's toggle writes missing `afc_disable` and fails silently with `ENOENT`. Hardware QC/PD fast charging continues to work normally.
- **Samsung DeX:** the Samsung DeX package is absent from this system base. Wired DP Alt Mode (AOSP display out), Smart View, Second Screen, and Widevine L1/L3 level require live hardware verification.
- **Samsung `SDHMS`:** intentionally omitted because it is tuned for S26 thermal/power hardware and is not shipped in B0 or D2.
- **Xiaomi Smart Pen:** `.p95a27` turns on pen input when the pen with Bluetooth ID `1915:4D81` connects. It needs a device test. Other Xiaomi pens connect but get no pen input, because their ID and touch mode value are unknown. Forced 120 Hz and button remapping are not included.
- **Magnetic pogo-pin keyboard:** the native B0 HAL (`keyboardnanoapp`) is kept. Live input needs a device test.
- **Play Integrity:** fails `BASIC`, `DEVICE`, and `STRONG` because the bootloader is unlocked and debug/root builds are active.

## Dual-boot warning

Read this before flashing:

1. Flash scripts clean flash immediately with no prompt. They erase `metadata` and format `userdata` as `f2fs`, wiping all Android apps and internal data.
2. `super.img` overwrites the dynamic `super` table (`0x220000000` bytes). It populates the five Slot A logical partitions (`odm_a`, `product_a`, `system_a`, `system_ext_a`, `vendor_a`) and sets all five dynamic Slot B partitions (`*_b` inside `super`) to `0` bytes. Any second Android ROM inside `super` Slot B will be wiped.
3. If your tablet dual-boots Linux, Windows, or another OS in dedicated partitions, verify active slot `a` (`fastboot getvar current-slot`) and confirm your partition layout keeps standard `super` and `userdata` boundaries before flashing.
4. Physical `*_b` partitions, `persist`, GPT, modem/bootloader firmware, and separate non-Android partitions are not written. Always back up first.
5. Use a clean flash when switching from One UI 8 or another ROM. We tested dirty upgrades from `.p95a25` to `.p95a26` and from `.p95a26` to `.p95a27`. One tester reported losing saved Wi-Fi networks after reboot on `.p95a27`. We have not confirmed the upgrade path or the cause.

## Repository layout

| Path | Content |
| --- | --- |
| [CHANGELOG.md](CHANGELOG.md) | Release changelog |
| [AIRDROP.md](AIRDROP.md) | AirDrop research status and radio test results |
| `patches/` | Kernel patches for `4.19.246-N0-kernel+` |
| `tools/log-reporter/` | On-device `OneUI95 Log Reporter` diagnostic APK source |

## Credits

- One UI 8.0 `pipa` port (`vendor`, `odm`, `product`, `system_ext`, `vendor_boot`, `dtbo`, `vbmeta` on HyperOS `OS2.0.13.0.UMZCNXM`) and One UI porting guidance: `@ProNoobBro` (Telegram)
- Kernel `4.19.246-N0-kernel+` (N0 kernel) with SukiSU Nova: `@CuriousNom`
- Guidance: `@Dark1638`
- One UI 9.5 system base: XGSI One UI 9.5 GSI (`SM-S948B`, `S948BXXU6ZZKN`)
- One UI 9.5 apps and Settings resources: OneOS S26 Ultra One UI 9.5
- Dolby tuning reference: Galaxy Tab S9 (`gts9wifi`) `dax-default.xml` from LineageOS

Unofficial community port with no warranty. Samsung, Xiaomi, and Qualcomm own their respective software.
