# Roadmap: Audit and Port One UI 9.5 to Xiaomi Pad 6 (`pipa`)

## Goal and Constraints

Compare an existing working One UI port on `pipa` (`B0`) against One UI 9.5 donor candidates, then execute a clean, verifiable port preserving dual-boot Linux.

- **Target device:** Xiaomi Pad 6, codename `pipa` (Slot A only; preserve `/dev/sda35` Linux and Slot B untouched).
- **Target version:** One UI 9.5 (Android 17 / SDK 37.2). One UI 9.0 is neither the target nor a fallback; `9.0` donors are configuration references only.
- **Baseline:** A verified working One UI `pipa` port (`B0`), cross-checked directly from binary images rather than distributor claims alone.
- **Separation of concerns:** Offline audit, extraction, image modification, and device flashing are strictly separate stages.
- **Evidence over assumptions:** Version labels, chipsets, or cross-device reports do not count as boot proof.

## Current Status (2026-12-15)

- [x] Set `pipa` (Slot A dual-boot safe) as target.
- [x] Gathered initial baseline & donor candidates.
- [x] Verified `B0` baseline package (`inputs/baseline-pipa/`).
- [x] Verified `D2` donor package (`inputs/donors/XGSI_SM-S948B_S948BXXU6ZZKN_arm64.zip`).
- [x] Audited binary metadata from `B0` and `D2` (`reports/port95/README.md`, [reports/CHECKPOINT.md](reports/CHECKPOINT.md)).
- [x] Captured live `pipa` GPT & LP `super` layout backups (`reports/port95/dualboot/live-backup/`).
- [x] Completed Gate 5 offline image assembly & manifest (`reports/port95/GATE5-REPORT.md`, local only).
- [x] Prepared Gate 6 Slot A bundle: `boot_a`/`vendor_boot_a`/`dtbo_a` backups, LP re-layout validator `scripts/lprelayout.py`.
- [x] Executed Gate 6 Boot Attempt 1 & diagnosed `pstore`: kernel + `init` booted, halted on `erofs_fill_symlink` bug (`nid 767` `/system_ext`).
- [x] Fixed `erofs_fill_symlink` ([0001](patches/0001-port95-erofs-fill_symlink-read-inline-data-from-next-block.patch)) and rebuilt `boot_a.img` (`7a179ab1...`) on VPS.
- [x] Executed Gate 6 Boot Attempt 2 & diagnosed `console-ramoops-0`: `erofs_fill_symlink` fixed; halted on `netbpfload` (`netd.o` helper `#122` `bpf_get_netns_cookie`) and EROFS `lz4armv8` `-3901` (`4096→4492`).
- [x] Applied patches [0002](patches/0002-port95-bpf-allow-bpf_get_netns_cookie-in-sock_ops-and-cgroup_sockopt.patch) & [0003](patches/0003-port95-erofs-use-C-LZ4-decoder-instead-of-lz4armv8-inplace.patch), built `gate6fix` kernel on VPS, passed arm64 QEMU (`bpfloader` Stage 1–3 `rc=0` / `bpf.progs_loaded=1` + EROFS `system_a` verification), packaged `boot_a.img` (`6fb3aba4...`).
- [x] **Gate 6 Boot Attempt 3 PASSED to One UI 9.5 UI (`M1–M3` verified on hardware)**: `sys.boot_completed=1`, `bpf.progs_loaded=1`, `0` EROFS errors in `dmesg-boot3.txt`, `Permissive`, `/data` f2fs mounted `rw`, Wireless ADB (`uid=0`), Wi-Fi `wlan0`, quad Awinic audio, touch/pen switch, and `sensors@1.0-service` active.
- [x] Staged Option B offline (NOT YET FLASHED): v1 Attempt 4 `system_a.img` (no longer on disk: `artifacts/boot-attempt-4/` was removed, `4,700,540,928` B, `b555d6a9...`, EROFS `metadata+content identical`) + SukiSU test module `artifacts/option-b-test-module/port95_optionb-v1-test.zip` (`2655bcd8...`).
- [x] Boot Attempt 5 (flashed; cleared phase 500, then `SemImsManager` `SecurityException`): `artifacts/boot-attempt-5/` — Option B v2 `system_a.img` (`4,700,553,216` B, `b33939cf...`) with privacy-brightness RRO `fc6665dd...` + `floating_feature.xml` `3c0e94b5...`, `boot_a.img` `39247cd7...`.
- [x] Staged Boot Attempt 6 (NOT YET FLASHED; superseded by A7–A9, `artifacts/boot-attempt-6/` removed 2026-12-04) — Option B v3 `system_a.img` (`4,707,250,176` B, `0e7d7e03...`, resize `4708106240`): restores D2 `imsservice` (protected broadcast `com.sec.ims.imsmanager.RESTART`) and sets `persist.{sys,vendor}.usb.config=adb` for wired ADB; RRO `fc6665dd...` + `floating_feature.xml` `3c0e94b5...` unchanged.
- [x] Boot Attempt 7 (flashed; SystemUI NPE crash-loop from the removed fingerprint XML + stale package cache; `artifacts/boot-attempt-7/` removed after Attempt 8 passed): `system_a.img` (`4,681,883,648` B, `35413dc8...`, resize `4681891840`): lock-screen clock fix (B0 ClockPack dropped), native 280 dpi, IMS tablet category, DrmBigdata/DigitalKey + 4 absent-hardware XMLs removed, curated `floating_feature.xml`, SystemUI QS 560dp RRO, preload allowlist, One UI 9.5 Gallery/Device care/Calculator + LogReporter 1.1 in `/system`, Aperture dropped; GCam/Clock/Calendar/Notes as `/data` apps (`apks/install-apks.sh`).
- [x] Boot Attempt 8 (flashed and booted; working rollback, all-in-one `/system`): `artifacts/boot-attempt-8/` — `system_a.img` (`5,434,839,040` B, `8bb4c92d...`, resize `5435817984`): restores D2 fingerprint XML (SystemUI NPE), per-attempt `ro.system.build.fingerprint` `...p95a8` (drops stale package cache), sysui RRO kept mutable; Clock/Notes/Calendar/Weather/Reminder/Voice Recorder/Galaxy Store/Google Camera baked into `/system` with original signatures (Calendar + GCam libs extracted); `verify_a8.py` rc=0.
- [x] Boot Attempt 9 (flashed 2026-12-03, booted (`sys.boot_completed=1`), SystemUI stable, Samsung Account login works, 15 volume steps and landscape boot animation confirmed; open on hardware: screen recorder native crash (`FORTIFY: fread` in `libstagefright`), Dolby toggles but no effect chain loads, taskbar does not appear on a short swipe (`task_bar` key missing); Galaxy Store login not yet confirmed; current rollback): `artifacts/boot-attempt-9/` — `system_a.img` (`6,086,369,280` B, `3ffbfc0d...`, resize `6086983680`): Samsung Account IMEI gate fixed (`config_voice_capable=false` in privacy RRO v3), media volume 15 steps, sysui RRO dropped (stock 9.5 QS), landscape boot animation (patched D2 `bootanimation` + B0 QMGs), `...p95a9`, Good Lock/Home Up/QuickStar and the OneOS One UI 9.5 app + `/system/saiv` cherry-pick (no Bixby/Samsung Cloud/GameTools/Quick Share); `verify_a9.py` rc=0.
- [x] Boot Attempt 10 (booted on Slot A on 2026-12-04, offline-verified): `artifacts/boot-attempt-10/` = `system_a.img` (`6,086,369,280` B, `1d50620f491aa94db37683239e9c8955a2f2c4588eb51671540d25a0ec466179`; EROFS lz4hc `metadata+content identical`, `fsck.erofs rc=0`, `work/port95/optionb/verify_a10.py` rc=0; flash needs `resize-logical-partition system_a 6086983680` (5805 MiB, same as A9), Slot A total `8,530,522,112` B ≤ `9,126,805,504` B, margin `596,283,392` B) + `boot_a.img` `39247cd7...` (hardlink of Attempt 9). Changes over A9: `/system/etc/init/port95-taskbar-default.rc` (`d3cec54f...`) sets `task_bar=1` and 4 sibling keys only when null; D2 `libstagefright.so` patched at `0xf2234` (`fread` length 512 → 254, `7b929268...`) for the screen recorder crash; `ro.audio.ignore_effects=false` in `/system/product/etc/build.prop` (Dolby Phase 1: generic effects; Dolby on music may still need Phase 2); D2 `vold` patched at `0x10c4ec` (`67716ea7...`) to omit the mount option rejected by the 4.19 exFAT driver; fingerprint `...p95a10`. Not included: NTFS, Secure Folder, Dolby Phase 2. Rollback: Attempt 9.
- [x] Root-caused SukiSU Manager App Profile failure (N0 `kernel/reboot.c` lacked the `ksu_handle_sys_reboot` hook that `libksud.so` uses to fetch the `[ksu_driver]` FD), built `ksureboot` kernel on VPS (`0` errors, no new warnings), and repacked candidate `boot_a-n0-sukisu-bpf-vgate-ksureboot.img` (`39247cd7...`, offline-verified, NOT YET FLASHED).
- [x] Built standalone Android log collector app `tools/log-reporter/` (`com.pipa.port95.logreporter` v2.0 → `artifacts/log-reporter/OneUI95-LogReporter.apk`, `42,286` B, `e4ec7c6d...`, v1+v2+v3 signed; non-root privileged collection default via `READ_LOGS`/`DUMP`/`PACKAGE_USAGE_STATS`, responsive Light/Dark tablet UI, EN/ID system language, optional root `pstore` toggle OFF by default).
- [ ] **Phase 7 (`M4–M6`) hardware & tablet UX bugfixing**: fix phone→tablet UX (`ro.build.characteristics=tablet`, `lcd_density=280`, lockscreen rotation, Quick Settings/Notification width, `floating_feature`), restore stripped Samsung components (`com.samsung.android.lool` Device Care for `Device care`/`Battery`/`Storage`), stop `traced` 5s crash-loop, clean `vold`/RIL/lazy-AIDL noise, and fix USB ADB (`host_connected=false`).

- [x] Prepare the English Attempt 10 tester bundle for a verified Attempt 9 Slot A baseline.
- [x] Verify the Attempt 11 kernel and boot image with `CONFIG_AUDIT` enabled.
- [x] Finish Attempt 11 system image verification, then validate the build on hardware (booted on Slot A; traced SmartSuggestions search gap, PetDetector crash, Screen Recorder / Face HAL `-22`, Writing Assist error `1100`, GCam upgrade data loss, and taskbar rc trigger).
- [x] Compare the OneOS and Attempt 10 SystemUI and AOD packages for media wave behavior and user-visible branding.
- [x] Build, offline-verify (`verify_a12 rc=0`), and stage Attempt 12 (`system_a.img` `6,230,114,304` B, `c04008a7...`, not yet flashed): 64-bit/32-bit `libgui.so` H2B V1 decoder fixes, `services.jar` face crash containment (C4) and KMx escrow thread fix (C2), `ro.csc.countryiso_code=ID`, OneOS `SamsungSmartSuggestions` + `Bixby` preload + `GCam` preload, named taskbar service, `.p95a12` fingerprint suffix.
- [x] Prepare SELinux enforcing S1/S3 offline tooling (`scripts/avc_collect.py`, `scripts/repack_boot_selinux.py`, `scripts/port95_build.py` `SELINUX_MODE=permissive|enforcing` switch and `/dev/ion` `plat_file_contexts` enforcement; runtime enforcing remains unverified and awaits a non-ratelimited permissive capture boot).
- [x] Test Attempt 13 on Slot A (2026-12-08): booted and marked successful, Face without `queueBuffer -22`, Photo Editor without the `PetDetector` abort, Circle to Search working. Open: Chrome (`clone3()` is missing on kernel 4.19), 120 Hz jank, Face preview rotation, `/vendor` overlay, and the AI eraser model.
- [x] Build and verify Attempt 14 offline (`system_a.img` `0b9f602b...`, independent review passed on the third round, not flashed). The AI eraser is excluded because no `hs_segmenter` model source exists.
- [x] Audit the Attempt 13 SELinux log: after attribute expansion `port95_fixes.cil` covers 75.55% of 3,436 denials, 4.5% by `allow` and 71% by `dontaudit`. Attempt 14 stays permissive; Attempt 15 enforces wave 1 after a second capture.
- [x] Tested Attempt 14 on hardware (cleared kernel `clone3` path, then hit `zygote_next` `CAP_LAST_CAP=39` `SIGABRT` in `cap_within_bound`).
- [x] Built, offline-verified (`verify_a15 rc=0`), and booted Attempt 15 on Slot A (`system_a.img` `9cb3644f...`): 4-byte `libcap_rust.dylib.so` fix resolved the `zygote_next` abort, moved `Chrome64.apk` to `/system/preload`, and enabled Chrome/app launches; hardware logs exposed audit rate-limiting (`audit_rate_limit=5`), video wallpaper crashes, screen recorder `2.73 Mbps` bitrate collapse, sideways boot animation flip, and missing Audio Eraser / Dolby effects.
- [x] Built and independently verified Attempt 16 Rebuild 3 offline (`system_a.img` `b9bc2f02...`, `6,431,371,264` B, Codex `PASS FOR OWNER FLASH APPROVAL`, not yet flashed): Audio Eraser + Dolby Atmos PCM, screen recorder props, Knox/SF/KmxService ROM integration (6-byte P1 + P2), `libandroid_runtime.so` video wallpaper fix, landscape boot animation prop, unthrottled audit capture, and B0 `30.0.compat.cil` (strict neverallows 358 -> 270).
- [x] Flashed and verified Attempt 16 Rebuild 3 on Slot A (`b9bc2f02...` + `ce07130e...`, 2026-12-11): confirmed Knox/SF/KmxService in ROM, Audio Eraser QS/Gallery, video wallpaper stability, smoother screen recording, and unthrottled SELinux capture (`audit_lost=0`, 2,465 AVCs); identified `deep-buffer` HAL crash loop, missing BT A2DP include, missing `dax-default.xml`, Bixby XID prop, PVC encoder branch, 8 s boot dialog portrait flip, and Play Integrity failures.
- [x] Built, packaged, and independently verified Attempt 17 offline (`PASS FOR OWNER FLASH APPROVAL`, 2026-12-14): `system_a.img` (`3d2b94ca...`, `6,431,711,232` B, margin `251,301,888` B) + Enforcing `boot_a.img` (`fc5881be...`, AVB verified, `enforcing=1`).
- [x] Flashed and tested Attempt 17 on Slot A (2026-12-14, first SELinux Enforcing boot): `getenforce=Enforcing`, `logcat -b crash` empty over 34 min, only 2 enforced denials (`vendor_location_app`), ADB USB root + SukiSU + `ksud` `rc=0`, landscape bootanim (no 8 s portrait flip), Speaker + BT A2DP Dolby Atmos audio with `0` HAL crashes, Speaker Audio Eraser active, Screen Recorder PVC off (`~6.0 Mbps`, `88.4%` <=17 ms, `53.9 fps`), Xiaomi Pad 6 About art rendered cleanly, and Bixby CSC `XID` registration succeeding.
- [x] Research, build, and independently verify Attempt 18 offline (`PASS FOR OWNER FLASH APPROVAL`, not yet flashed): `system_a.img` (`6,510,243,840` B, `61b4da37...`, resize `6510608384`, margin `172,658,688` B) + Enforcing `boot_a.img` (`560675d6...`, `enforcing=1 audit_backlog_limit=8192`) with Xiaomi `pipa` DAX + `bluetooth` endpoint tuning (`cf7638ed...`), BT A2DP Audio Eraser (`44.1 kHz`, `a40bf977...`), SELinux Enforcing Wave 2 (`501/689` enforced / `188/689` permissive, 270 strict neverallows identical to A17), OneOS `BixbyWakeup.apk` (`d7d05fdd...`), `"About tablet"` / `"Tentang tablet"` RRO (`ef489de2...`), and `OneUI95 Log Reporter` v2.0 in `/system/priv-app/OneUI95LogReporter/` (`e4ec7c6d...`).
- [ ] Execute owner-approved Boot Attempt 18 hardware testing on Slot A, evaluate SELinux Wave 3 denials, and investigate `MEETS_BASIC_INTEGRITY` options.

## Initial Candidates

| ID | Candidate | Source | Role |
| --- | --- | --- | --- |
| B0 | Working One UI 8.0 port for `pipa` | https://t.me/XiaomiPad6Global/394100 | Reference for hardware integration, boot chain, and `pipa` patches |
| D1 | Tab S9+ `SM-X810`, KOO, `X810XXU6FZK2` | https://samfw.com/firmware/SM-X810/KOO/X810XXU6FZK2 | Raw tablet firmware reference (One UI 9.0, not 9.5) |
| D2 | XGSI One UI 9.5 `64_32`, `SM-S948B` / `m3q`, `S948BXXU6ZZKN` | https://t.me/xgsiupdates/233 | **Selected GSI 9.5 system base** (Android 17 / SDK 37.2) |
| D3 | XGSI One UI 9.0 `64_32`, Tab S12 Ultra `SM-X946N`, board `mt6993` | https://t.me/xgsiupdates/209 | Tablet configuration reference only (not 9.5; different platform) |
| D4 | XGSI One UI 9.0 `64_32`, `SM-F971B` / `h8q` | https://t.me/xgsiupdates/201 | Large-screen/foldable configuration reference only |
| D5 | OneOS container image, One UI 9.5 S26 Ultra, same `S948BXXU6ZZKN` build as D2 (`.gz` 7,890,863,374 B; ext4 14,259,888,128 B) | https://sourceforge.net/projects/oneos-mirror/files/images/OneOS_OneUI9.5_S26Ultra.img.gz/download | Donor for selected Attempt 9 apps and `/system/saiv`, and the Attempt 11 Settings APK |

Download references for D2: https://pixeldrain.com/u/TsrGCVBL and https://t.me/xgsimirror/15.

## Planned Workspace Structure

```text
inputs/                 Original packages, read-only; never commit binaries
  baseline-pipa/
  donors/
work/                   Extraction and per-candidate experiments (gitignored)
inventory/              Checksums, image metadata, partition & filesystem manifests (gitignored)
reports/                Audits and local logs (only reports/CHECKPOINT.md is tracked)
patches/                Tracked kernel/system patches with provenance
scripts/                Inventory, diff, repack, relayout, and validation tooling
artifacts/              Output images and checksums (gitignored)
logs/                   Boot logs and hardware tests, sanitized (gitignored)
```

## Phase 0 — Package Intake and Readiness

- [x] Record original filenames, sources, byte sizes, and SHA-256 checksums.
- [x] Keep original archives unmodified; extract only into isolated candidate workspaces.
- [x] Record baseline notes (One UI/Android version, vendor/firmware base, kernel, known bugs, SELinux state).
- [x] Verify host disk space, filesystems, and required host tools from actual archive formats.
- [x] Audit archives pre-extraction (reject path traversal / dangerous symlinks; never execute package installers).

**Gate 0:** `B0` and at least one donor present, checksums logged, extraction capacity verified.

## Phase 1 — Reproducible Extraction and Inventory

- [x] Identify container/filesystem formats (sparse/raw ext4, EROFS, LP dynamic partitions, boot v3/v4).
- [x] Record extractor versions and reproducible CLI commands.
- [x] Inventory partitions present vs absent across packages.
- [x] Record exact image sizes, LP groups, and capacity limits.
- [x] Extract build properties from `system`, `system_ext`, `product`, `vendor`, and `odm`.
- [x] Cross-check Android version, SDK, fingerprint, SPL, and One UI properties against distributor claims.
- [x] Inventory APKs/APEXes/JARs, native libraries, ABIs, symlinks, permissions, SELinux contexts, init, and fstab.

**Gate 1:** Package identity and partition scope verified from binaries.

## Phase 2 — Understanding the `pipa` Baseline

- [x] Map component origins: Samsung userspace, `pipa` vendor/ODM, boot/kernel (`4.19.246-N0-kernel+`), DTBO.
- [x] Identify device-specific patches in init, properties, fstab, VINTF, SELinux, overlays, native binaries (`btaudio-hal-xiima`, `xiaomi-touch`, `auto_audio_switch.sh`).
- [x] Record display, density (`280`), audio routing, pen/keyboard, and baseline known bugs.

**Gate 2:** `pipa` hardware components and boot dependencies mapped.

## Phase 3 — Donor Compatibility Matrix

Audited `D2` against `B0`:

| Area | Check | Outcome / Findings |
| --- | --- | --- |
| Framework ↔ Vendor | VINTF manifests/matrices, FCM levels, HAL clients, VNDK (`v30..v34`) | All required HAL clients present; vendor FCM level 5 vs donor level 7+ non-fatal at boot |
| Native / ABI | ELF architectures, shared library dependencies | `64_32` verified; overlay binaries link cleanly |
| Kernel ↔ Userspace | Kernel 4.19.246 config, BPF, EROFS, cgroups | Required fixes [0001](patches/0001-port95-erofs-fill_symlink-read-inline-data-from-next-block.patch)–[0003](patches/0003-port95-erofs-use-C-LZ4-decoder-instead-of-lz4armv8-inplace.patch); `traced` cgroup `+memory` fails on 4.19 |
| Graphics | Composer 2.4, Mapper 3.0/4.0, EGL/Vulkan, SurfaceFlinger | Boots to UI cleanly (`D2` `gralloc4` adaptation compatible with `B0` vendor) |
| Boot / Init | `vendor_boot` fstab, first-stage mount, encryption, AVB | Boots with `/data` unencrypted `f2fs`; `vold` `/data/sec_pass/0` FBE errors non-fatal |
| SELinux | Split policy compile (`secilc`), runtime mode | Boots in `Permissive`; all-domain permissive CIL appended offline |
| Samsung Services | Knox, Device Care (`lool`), Camera/Clock/Gallery/Routines | `D2` stripped several apps (`lool`, `routines`, `forest`, `clockpackage`, `camera`) → Settings/Menu gaps |
| Tablet UX | Characteristics, density, lockscreen rotation, QS width, SIM UI | Still configured as `phone` / `213dpi` in `D2`; needs tablet UX patching |
| Packaging | Live `super` LP layout vs `system_a`/`vendor_a`/`odm_a` sizes | Re-laid out `qti_dynamic_partitions_a` cleanly while leaving `_b` & `sda35` untouched |

**Gate 3:** Blockers, reusable patches, and runtime verification items documented.

## Phase 4 — Port Path Decision

Compared options:
1. **Tablet firmware `D1` → `pipa`:** One UI 9.0, does not meet One UI 9.5 target; no GSI patches.
2. **XGSI `D2` → `pipa`:** One UI 9.5 (`64_32`, Android 17), boots on `pipa` kernel/vendor after EROFS/BPF kernel fixes; requires tablet UX & missing Samsung package restoration (unless a tablet One UI 9.5 `64_32` XGSI becomes available).

**Gate 4:** `D2` explicitly selected as initial system base.

## Phase 5 — Implementation and Offline Validation

- [x] Built reproducible offline tooling (`scripts/port95_build.py`, `scripts/erofs95.py`, `scripts/erofs95_repro.py`, `scripts/lprelayout.py`, `scripts/backup_slot_a_boot.sh`, `scripts/flashplan.py`, `scripts/sepolicy_permissive.py`).
- [x] Applied tracked kernel patches (`0001`–`0003`) and incremental overlays (`reports/port95/README.md`, `reports/port95/bpf-backport/README.md`).
- [x] Preserved permissions, ownership, symlinks, and SELinux contexts during EROFS `v1.8.9` repack (`metadata+content identical`, `fsck.erofs rc=0`, 689/689 domains permissive).
- [x] Validated per-partition live `pipa` Slot A sizes and built Slot A LP re-layout validator (`scripts/lprelayout.py`) protecting GPT, `sda34`, `sda35`, and Slot B.
- [x] Generated Gate 5 offline verification manifest (`reports/port95/gate5-slot-a-manifest.json`, local only).

**Gate 5:** Artifacts passed offline validation with explicit rollback procedure (`B0` Slot A images).

## Phase 6 — Device Test Preparation (Approval Required)

- [x] Confirmed device identity (`pipa`, `78589d57`), unlocked bootloader, Slot A active, live partition/LP layout dumped.
- [x] Backed up live Slot A boot partitions externally (`Boot Attempt 1–3`).
- [x] Prepared `B0` Slot A rollback path without touching Slot B, `/dev/sda35` Linux, GPT, or bootloader firmware.
- [x] Verified logging paths (Wireless ADB, `logcat`, `dmesg`, `pstore` / `console-ramoops-0`).

**Forbidden:** Never flash bootloader/hardware firmware, overwrite Slot B (`*_b`) or `/dev/sda35`, relock the bootloader, or wipe `userdata`/`metadata` unless explicitly authorized.

**Gate 6:** User explicitly approved Slot A bundle flash with backups and rollback path ready.

## Phase 7 — Bring-up and Regression Testing

Milestones:

- [x] **M1:** Kernel/init boots, all partitions mount, boot logs collected.
- [x] **M2:** Zygote, SurfaceFlinger, and `system_server` run stably to boot completion (`sys.boot_completed=1`, `bpf.progs_loaded=1`, `0` EROFS errors).
- [x] **M3:** Display/SurfaceFlinger/SystemUI/Launcher render (`1800x2880`); touch input and Wireless ADB (`uid=0`) work.
- [ ] **M4:** Setup, storage/Settings menus (`com.samsung.android.lool`), USB ADB (`host_connected`), and clean daemon state (`traced` crash-loop resolved, `vold`/RIL noise reduced).
- [ ] **M5:** Hardware and tablet UX parity check against `B0`:
  - **Display & Tablet UX:** `ro.build.characteristics=tablet`, `ro.sf.lcd_density=280` (currently `213`), lockscreen landscape orientation, Quick Settings & Notification panel tablet width, `About tablet` & Wi-Fi-only identity (no `Available SIM` / `IMEI Unknown` / `Phone` icon), `floating_feature` cleanup (remove `S948B` punchhole/ultrasonic-FP/edge flags).
  - **Audio:** quad Awinic speakers (`aw882xx` active), mic, Bluetooth audio (`btaudio-hal-xiima`), and output routing (`auto_audio_switch.sh`).
  - **Wi-Fi / Bluetooth:** `wlan0` (`v5.2.022.12B`) active; verify Bluetooth pairing persistence across sleep/reboot.
  - **Camera:** verify front/rear camera HALs & add compatible Camera/Gallery apps if stripped by donor.
  - **Input:** touch (`NVT-ts`), hardware keys, pen (`switch_pen_input_device` / Mi Smart Pen), keyboard nanoapp, hall sensor, auto-rotate (`sensors@1.0-service` active).
  - **Power:** charging, battery telemetry (`healthd`), deep sleep, wake, and thermals.
  - **USB:** fix `xgsi-usb.rc` / USB HAL sync so wired ADB (`adb -d`) & MTP work (`host_connected=false` in Attempt 3).
  - **Security:** actual SELinux mode (`Permissive`), encryption status (`noenc` `/data`), SukiSU root binary (`su` availability vs ADB root).
- [ ] **M6:** Stability, sleep/wake cycling, idle battery drain, and thermal testing.

Every check must be labeled **PASS / FAIL / NOT TESTED / NOT APPLICABLE** with artifact SHA-256, reproduction steps, and logs.

## Phase 8 — Reproducible Package and Handoff

- [ ] Rebuild cleanly from documented inputs, overlays, patches, and scripts.
- [ ] Publish complete input/output manifest, SHA-256 checksums, and `pipa` Slot-A-only flash/rollback instructions.
- [ ] Validate a release ZIP containing exactly `boot.img` and sparse `super.img` on each supported `pipa` partition layout. Publish firmware prerequisites and checksums alongside the ZIP.
- [ ] Document vendor/kernel prerequisites, known bugs, and recovery steps.
- [ ] Attribute upstream patches/credits (`N0+`, `SukiSU`, `XGSI`, `btaudio-xiima`, etc.).
- [ ] Clearly label build maturity (`experimental`, `bootable`, or `daily-driver`) from verified test results only.

## Definition of Done

### Audit Complete
`B0` and donor inventories captured, baseline integration mapped, compatibility matrix and donor decision documented, open blockers recorded.

### Experimental Port Complete
Reproducible artifacts built, tested on real `pipa` hardware with user approval, hardware/UX regression results recorded with verified logs, and rollback steps documented.
