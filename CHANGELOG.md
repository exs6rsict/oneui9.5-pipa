# Changelog

## Research update (2026-12-25)

[AirDrop on `.p95a27`](AIRDROP.md): the tablet received AWDL frames in monitor mode and sent them through the normal Wi-Fi interface in separate tests. The L3c experiment combines both paths and passed offline checks. It is separate from the ROM. No file transfer has succeeded yet.

## v2 (.p95a27), booted on hardware

Booted on 2026-12-23 after a dirty flash from `.p95a26`: Slot A marked successful, no tombstones, and no app crashes. The color overlay now shows in the package list, and the enforced app domains block access as expected. Pen input, the cover fix, and the `.p95a26` features have not been retested yet.

### Added

- **Xiaomi Smart Pen (`1915:4D81`):** a small service tells the touch controller when the pen connects or disconnects over Bluetooth, which turns pen input on or off. It waits for input device events, so it does not poll and does not read the kernel log. It sends the value that is proven for this pen (25, pen id 9) and ignores other pens.
- **`OneUI95 Log Reporter` 2.3:** collects `dumpsys input`, the input device list (root), and the list of permissive SELinux domains (root). It replaces your tablet's name and the names of paired devices with `<DEVICE_NAME>`, and reminds you to review the ZIP before you share it.

### Changed

- **SELinux:** 13 app domains that were permissive are now enforced, among them `untrusted_app`, `priv_app`, `platform_app`, `system_app`, `gmscore_app`, and `isolated_app`. 172 system and vendor domains are still permissive, down from 185. The rules that Samsung apps need, for example for themes, camera filters, and accessibility settings, are added narrowly.

### Fixed from `.p95a26`

- **Cover on a sleeping screen:** closing the cover after the screen timed out no longer wakes the tablet.
- **Color table overlay:** `com.port95.pipa.color.rro` is now on the preload allowlist, so the package manager lists it. The colors were already active and do not change.

## v2 (.p95a26), booted on hardware

Booted on 2026-12-23 after a dirty flash from `.p95a25`. All four fixes below work on the device.

### Fixed from `.p95a25`

- **Magnetic cover sleep:** the boot script now changes the factory value `lid_behavior=0` to `1` once. `SettingsProvider` writes that `0` on every clean flash, and the old script only filled in a missing value. A later manual `0` stays.
- **Eye comfort shield:** a new static overlay (`com.port95.pipa.color.rro`) fills the `config_ColorMatrix_RGB_Values*` tables for 2300 K to 7000 K from the AOSP Night Light curve. The base framework ships only the 7000 K row, so Samsung's code found no color to apply.
- **Color filter:** a one-byte operand change in `framework.jar` selects Samsung's software filter instead of the `mdnie` driver node that `pipa` does not have.
- **Smart View permission page:** Nearby Service (`com.samsung.android.allshare.service.mediashare` 3.3.21.17) from the OneOS S26 Ultra build is preinstalled, so the permission switch has an app to open. Wi-Fi Display stays off.

## v2 (.p95a25), booted on hardware

Boot 25 booted on hardware on 2026-12-23. Not published yet. Builds `.p95a23` and `.p95a24` are withdrawn because they boot-loop.

### Fixed from v1

- Built-in MultiCSC picks the region CSC from timezone or locale, with `XAA` as fallback, so Samsung Account login works outside Indonesia.
- Quick Share (`AllShareAware`), Wi-Fi hotspot, and USB tethering, with a hotspot SELinux fix. Hotspot and USB tethering pass on the device.
- Tablet identity `SM-X910` / `gts9uwifixx` in About tablet and Play Store.
- Maximum Battery Saver no longer crashes `system_server` in `PDSHandler`.
- Battery Protection writes a `pipa` charging backend, with kernel patch `patches/0004-smb5-lib-pipa-nchg-guard-pre-flag.patch` so night charging does not clear the pause.
- USB DAC audio routing, a Gboard guard for missing cgroup v2 `memory.events.local`, and dual-boot storage sizes in Settings, Device Care, and My Files.
- Link to Windows companion (`YourPhone_P1_5`) preloaded.
- Samsung Messages with Call & Message Continuity, three-app split screen, SukiSU Nova manager preload, and preload installer permissions.
- USB options and MTP open without a crash.

### Changed

- 64-bit-only userspace (`ro.zygote=zygote64`, empty `ro.product.cpu.abilist32`). Apps that ship only 32-bit native code are not supported.
- The Xiaomi pen `xiaomi-touch` helper sends only touch mode 14 (double-tap wake) and no longer turns on game mode.
- `OneUI95 Log Reporter` v2.2 redacts account names, emails, tokens, serial numbers, SSIDs, MAC addresses, and IP addresses before writing the zip.
- A new offline build check resolves the libraries that each active zygote ABI preloads against the active APEX modules.

### Known bugs

See "Known bugs in v2 (`.p95a27`)" in [README.md](README.md).

## v1 (.p95a21) - 2026-12-17

### System and UX

- One UI 9.5 (Android 17, SDK 37.2) system base with OneOS S26 Ultra One UI 9.5 apps, Settings, Quick Share, Good Lock / Home Up / QuickStar, Smart Suggestions, and Photo Editor (`saiv`).
- Tablet UX defaults: `280` dpi density, landscape boot animation (`2880x1800`), landscape boot progress dialog, `About tablet` localization, and Xiaomi Pad 6 About device art.
- Samsung Account login fix for Wi-Fi tablet (`config_voice_capable=false`) and CSC defaults (`XID` / `ID`).

### Kernel and security

- Kernel `4.19.246-N0-kernel+` with SukiSU Nova and kernel patches in `patches/` (`erofs_fill_symlink`, `bpf_get_netns_cookie`, C LZ4 EROFS decoder).
- Kernel 4.19 compatibility fixes for Android 17 `zygote_next` (`fork()` and `CAP_LAST_CAP=39` bounds) so Chrome and modern apps launch cleanly.
- SELinux in Enforcing mode, set by init, with updated `30.0.compat.cil` and a dedicated `port95_logreporter` domain. Correction from 2026-12-23: the policy marks 185 domains as permissive, so it blocks far less than "Enforcing" suggests.
- Runtime `ro.adb.secure=1` keeps USB RSA authorization active (`ro.debuggable=1`, `ro.secure=0`, and SukiSU root active for debugging; Play Integrity fails BASIC/DEVICE/STRONG).

### Audio, features, and tools

- Xiaomi `pipa` speaker acoustic tuning plus Bluetooth endpoint support in `dax-default.xml` for Dolby Atmos and SoundAlivePlus.
- Audio Eraser active on Speaker and Bluetooth A2DP (`44.1 kHz`).
- Knox / Secure Folder, Bixby Voice and Wakeup (`/system/priv-app/Bixby`), Screen Recorder (perceptual coding disabled, `queueBuffer` fixed), Face recognition (`queueBuffer` and preview rotation fixed), Video Wallpaper binder fix, Photo Editor (`PetDetector` fix), Circle to Search, and exFAT support.
- `OneUI95 Log Reporter` v2.1 preinstalled in `/system/priv-app/OneUI95LogReporter/` with non-root privileged collection and optional root toggle.

### Release package

- Single bootloader-flashable Slot A `super.img` package (`boot.img`, `vendor_boot.img`, `dtbo.img`, `vbmeta.img`, `super.img`, `SHA256SUMS`, `FlashLinux.sh`, `FlashWindows.bat`, `FlashTermux.sh`, `README.md`).
- Dynamic `super` populates `odm_a`, `product_a`, `system_a`, `system_ext_a`, and `vendor_a`, and zeroes all five dynamic `*_b` partitions. Physical `*_b`, `persist`, GPT, and modem/bootloader firmware are untouched.
