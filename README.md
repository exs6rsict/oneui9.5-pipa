# One UI 9.5 for Xiaomi Pad 6 (`pipa`)

One UI 9.5 (Android 17, SDK 37.2) port for Xiaomi Pad 6 (`pipa`, SM8250 / SD870), Slot A, running kernel `4.19.246-N0-kernel+` with SukiSU Nova and SELinux Enforcing.

## Current release

- **Version:** `v1` (`.p95a21`)
- **Format:** Single Slot A `super.img` clean-flash archive (`boot.img`, `vendor_boot.img`, `dtbo.img`, `vbmeta.img`, `super.img`) flashed directly from bootloader mode.
- **Changes:** See [CHANGELOG.md](CHANGELOG.md).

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
