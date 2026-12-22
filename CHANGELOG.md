# Changelog

## v2 (.p95a25), in testing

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
- New offline gate `scripts/abi_gate.py` resolves the libraries that each active zygote ABI preloads against the active APEX modules.

### Known bugs

See "Known bugs in v2 testing" in [README.md](README.md).

## v1 (.p95a21) - 2026-12-17

### System and UX

- One UI 9.5 (Android 17, SDK 37.2) system base with OneOS S26 Ultra One UI 9.5 apps, Settings, Quick Share, Good Lock / Home Up / QuickStar, Smart Suggestions, and Photo Editor (`saiv`).
- Tablet UX defaults: `280` dpi density, landscape boot animation (`2880x1800`), landscape boot progress dialog, `About tablet` localization, and Xiaomi Pad 6 About device art.
- Samsung Account login fix for Wi-Fi tablet (`config_voice_capable=false`) and CSC defaults (`XID` / `ID`).

### Kernel and security

- Kernel `4.19.246-N0-kernel+` with SukiSU Nova and kernel patches in `patches/` (`erofs_fill_symlink`, `bpf_get_netns_cookie`, C LZ4 EROFS decoder).
- Kernel 4.19 compatibility fixes for Android 17 `zygote_next` (`fork()` and `CAP_LAST_CAP=39` bounds) so Chrome and modern apps launch cleanly.
- SELinux Enforcing set from kernel cmdline (`audit_backlog_limit=8192`), updated `30.0.compat.cil`, and dedicated `port95_logreporter` domain.
- Runtime `ro.adb.secure=1` keeps USB RSA authorization active (`ro.debuggable=1`, `ro.secure=0`, and SukiSU root active for debugging; Play Integrity fails BASIC/DEVICE/STRONG).

### Audio, features, and tools

- Xiaomi `pipa` speaker acoustic tuning plus Bluetooth endpoint support in `dax-default.xml` for Dolby Atmos and SoundAlivePlus.
- Audio Eraser active on Speaker and Bluetooth A2DP (`44.1 kHz`).
- Knox / Secure Folder, Bixby Voice and Wakeup (`/system/priv-app/Bixby`), Screen Recorder (perceptual coding disabled, `queueBuffer` fixed), Face recognition (`queueBuffer` and preview rotation fixed), Video Wallpaper binder fix, Photo Editor (`PetDetector` fix), Circle to Search, and exFAT support.
- `OneUI95 Log Reporter` v2.1 preinstalled in `/system/priv-app/OneUI95LogReporter/` with non-root privileged collection and optional root toggle.

### Release package

- Single bootloader-flashable Slot A `super.img` package (`boot.img`, `vendor_boot.img`, `dtbo.img`, `vbmeta.img`, `super.img`, `SHA256SUMS`, `FlashLinux.sh`, `FlashWindows.bat`, `FlashTermux.sh`, `README.md`).
- Dynamic `super` populates `odm_a`, `product_a`, `system_a`, `system_ext_a`, and `vendor_a`, and zeroes all five dynamic `*_b` partitions. Physical `*_b`, `persist`, GPT, and modem/bootloader firmware are untouched.
