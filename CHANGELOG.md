# Changelog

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
