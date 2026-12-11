# Working on oneui9.5-pipa

Instructions for AI agents working in `/home/user/orca/projects/oneui9.5-pipa`. Keep docs short, active voice, evidence-first, and free of em dashes.

## What this repository is

Port of **One UI 9.5 (Android 17 / SDK 37.2)** for **Xiaomi Pad 6 (`pipa`, SM8250 / SD870)** on **Slot A**, preserving dual-boot Linux on `/dev/sda35` and Slot B untouched.
Base layers: `B0` One UI 8.0 `pipa` hardware baseline (`vendor`, `odm`, `product`, `system_ext`, `vendor_boot`, `dtbo`), `D2` XGSI One UI 9.5 (`SM-S948B` / `S948BXXU6ZZKN`) system base, OneOS S26 Ultra 9.5 cherry-picks, and `4.19.246-N0-kernel+` with SukiSU builtin.

Read before editing or planning:
1. [README.md](README.md): current build history, target layout, and safety contract.
2. [ROADMAP.md](ROADMAP.md): phases, gates, and donor candidates.
3. [reports/CHECKPOINT.md](reports/CHECKPOINT.md): tracked engineering checkpoint.
4. Latest local attempt package (`artifacts/boot-attempt-*/README.md`, `ai.md`) and reports (`reports/port95/`).

| Path | Content |
| --- | --- |
| `scripts/`, `tests/` | Offline audit, EROFS/LP relayout, SELinux, and repack tooling plus `unittest` suite |
| `patches/` | Version-controlled kernel patches (`4.19.246-N0-kernel+`) |
| `work/port95/optionb/` | Patch scripts (`patch_*.py`), verification scripts (`verify_a*.py`), and KSU modules (`sf/`) |
| `inventory/port95/sepolicy/` | Split SELinux CIL rules (`port95_fixes.cil`, candidates) |
| `artifacts/boot-attempt-*/` | Staged Slot A flash bundles (`system_a.img`, `boot_a.img`, `SHA256SUMS`, `report/`) |
| `reports/port95/` | Local offline research, build receipts, and independent verification reports (gitignored) |
| `tools/log-reporter/` | On-device diagnostic log collector APK source |
| `pipa-jakarta-vps:/root/oneui9.5-pipa/` | Remote build host for heavy extraction, decompilation, and EROFS/kernel builds |

## Coordination

- Team hierarchy and roles (shared workspace `/home/user/orca/projects/oneui9.5-pipa`):
  - **User (`Owner / Decision Maker`):** approves flashing, destructive actions, release publication, and scope/product choices.
  - **Antigravity (`Master Orchestrator`):** coordinates the Orca Run (`run_386d3ebd6334`), manages planning, delegation across agents, and verification/research oversight, and defines worker tasks.
  - **Claude Code (`Technical Lead` & `Build Lead`):** owns architecture, code review, patch/build scripts, and VPS image builds/receipts.
  - **Codex (`Lead Engineer` & `Independent Verifier`):** owns implementation, debugging, and independent offline verification before flash approval (respect Codex usage quota on long runs).
- Include a reference to this file in worker briefs. If a worker's checkout does not contain it, include the relevant instructions in the brief.
- Before dispatching a new wave or changing agent role splits, inspect recent Orca briefs (`orca orchestration brief`) when resuming coordination and confirm role assignments with the owner so Codex weekly quota is preserved for debugging and independent verification.
- Keep log and screenshot reviews local, with at most 2 to 3 active local workers (host tablet RAM is tight).
- Run large image extraction, decompilation, and builds on `pipa-jakarta-vps`, one heavy job at a time serialized via `flock /root/heavy.lock`. Transfer only needed inputs and use `rsync --copy-dest` for image deltas.

## Safety and device rules

- **The tablet is a real dual-boot device.** Ask for explicit owner approval naming target partition, exact SHA-256, and verified rollback before any flash, `fastboot` write, wipe, reboot, `pm uninstall`, or persistent device change.
- **Slot A only:** target only `system_a` and `boot_a` (with verified `resize-logical-partition` margin).
- **Protected zones:** never touch Slot B (`*_b`), `/dev/sda35` (Linux), GPT, `userdata`, `metadata`, `persist`, `vbmeta`, or bootloader firmware. Never relock the bootloader.
- **`/dev/sda34` archive unmount gate:** when `/dev/sda34` is mounted in Linux for archive storage (`/mnt/userdata`, `/mnt/port95-archive`), include `umount /mnt/port95-archive && umount /mnt/userdata` and an empty `findmnt --source /dev/sda34` check in every flash preflight and `ai.md` before rebooting to Android or `fastbootd`.
- Never run vendor/community installer or flash scripts verbatim.
- Never commit ROM archives, proprietary binaries (`*.so`, `*.jar`, `*.apk`, images), credentials, hostnames, or unredacted device logs (redact accounts, email, IMEI/serial, MAC, SSID, IP, tokens).
- Separate evidence labels in reports: `terbukti`, `belum terbukti`, or `perlu uji perangkat`.

## Patching, build, and verification

- **EROFS inspection:** partition images are EROFS, not ext4. Use `dump.erofs --ls|--cat --path=<p> <img>` (local binary: `work/port95/tools/root/usr/bin/dump.erofs`) and verify repacks with `fsck.erofs`, `fsck.erofs --extract`, and manifest parity (`metadata+content identical`).
- **System APKs and framework jars:** never re-sign platform-signed Samsung APKs (they lose platform permissions). Patch stored DEX in place at the same size with updated DEX Adler-32/SHA-1 and ZIP CRCs, keeping the signing block. Zero every leftover code unit (`00 00` `nop`) when shortening a multi-unit Dalvik instruction, and run a static Dalvik instruction-stream and register-bounds check (`< registers_size`) across the whole `code_item` because ART verifies linearly before reachability analysis.
- **Strip prebuilt `oat/`:** any patched system APK or framework jar must drop its prebuilt `oat/` (`.odex`/`.vdex`) in the same build step so ART does not execute stale compiled code. Run `smali`/`baksmali` with `-j 1` for deterministic DEX layout.
- **Package cache invalidation:** bump the `.p95aNN` suffix in `ro.system.build.fingerprint` on every new build so dirty flashes invalidate `/data/system/package_cache/` without altering `ro.build.fingerprint` or attestation props.
- **SELinux offline gate:** compile split policy with `secilc -m -M true -G -N -c 31` across all split CIL inputs (`plat`, mapping/compat `30.0`, `system_ext`, `product`, vendor `plat_pub_versioned.cil`, `vendor_sepolicy.cil`), and also check without `-N` to confirm zero new `neverallow` regressions.
- **Exact text/binary anchors:** every patch script must assert input SHA-256 and exact anchor bytes/text; stop immediately on mismatch.
- **Tooling tests:** run `python3 -I -W error::ResourceWarning -m unittest discover -s tests -v` after editing `scripts/` or `tests/`.

## ROM branding

- For A11+, audit every user-visible XGSI label, banner, and asset in the ROM, including About and Software information. Remove those surfaces' XGSI branding and use the corresponding verified OneOS One UI donor resources where available. Verify that the resource is used at runtime before changing it. Keep donor credits in the project documentation and preserve device identity and attestation configuration.

## Known gotchas (pipa / One UI 9.5)

- **`dump.erofs --ls --path=<missing>` exits `0`.** Always check output for `read inode failed`.
- **Kernel 4.19 `CAP_LAST_CAP=39` vs Android 17 `zygote_next`:** Android 17 checks capability 40 (`EINVAL` on 4.19) and lacks `clone3`; keep both `libzygote_sys.dylib.so` (`fork()`) and `libcap_rust.dylib.so` (`cap_within_bound`) patches intact.
- **SukiSU / `meta-overlayfs` on 4.19:** `/system` and `/odm` overlays work; `/vendor` child mounts fail (`fsopen`/`open_tree`/`move_mount` `ENOSYS`). Never replace `/data/adb/ksud` arbitrarily.
- **Live bind-mount tests (only with owner approval):** keep `u:object_r:system_file:s0`, remount APK binds read-only (`mount -o remount,bind,ro`) so `artd` can compile, and never bind-mount init-started native binaries from `/data` (`nosuid` blocks SELinux domain transitions). Never kill `system_server` to apply framework changes; reboot instead.
- **`f2fs` checkpointing:** after a flash, `/data` runs `checkpoint=disable` until boot completes; on a bootloop, writes to `/data` revert on the next reboot.
- **`setprop persist.<x> ""` does not delete a prop:** it stores an empty value that shadows `build.prop` defaults on reboot. Restore the ROM value instead.
- **Toybox `timeout`:** sends `SIGTERM` without `SIGKILL`; pass `-k <sec>` so hung `init exec` helpers (like `ksud`) cannot stall boot.
- **SELinux audit capture:** default `printk_ratelimit` drops post-boot denials and `ro.logd.auditd=false` hides `USER_AVC` userspace denials.
- **VPS disk headroom and D2 reuse:** full EROFS repack on `pipa-jakarta-vps` peaks around 19 GB over base (ext4 stage + EROFS staging together), so `optionb_build.sh` deletes `in/d2-system.img` before EROFS staging. Verify `df -h` before building; when `in/d2-system.img` is missing and Pixeldrain throttles VPS downloads, `rsync` the verified local copy `inputs/donors/XGSI_SM-S948B_S948BXXU6ZZKN_arm64.zip` (`5597c5ee...`, archived on `/dev/sda34`) to VPS instead of waiting on `redl.sh`.
- **App launch tests:** avoid `monkey -p <pkg> 1` (injects a synthetic rotation event); use `am start -n <pkg>/<activity>` instead.

## Automatic skill use

- Use Ponytail `full` by default for coding, build tooling, and reviews. Reuse existing code, prefer the smallest complete change, and verify the affected behavior. Follow any mode the user explicitly selects for the session.
- Read the full `SKILL.md` of each relevant skill before applying or claiming it; under Ponytail `full`, end replies with 1 to 2 lines stating what was skipped and any open risk.
- Load `antislop-code` with the core when writing or editing comments. Keep comments that explain constraints, workarounds, or behavior the code does not show.
- Follow `antislop-copywriting` with the core for replies, status updates, reports, documentation, and UI copy. Lead with the result, use plain language and concrete evidence, and cut repetition, filler, and unsupported claims.
- For UI work, load the Anti-Slop core and the matching skill. Apply the chosen UI mode. Use `antislop-human` for accessibility and the matching UI skill for layout or visual changes.
- Select the Matt Pocock skill that fits the task. Use `diagnosing-bugs` for hard failures or regressions, `tdd` for test-first work, and `code-review` when reviewing changes against the spec and project standards. Use the plugin manifest and skill descriptions to find other relevant skills.
- Claude can use its installed `mattpocock-skills` plugin directly. If Codex does not have the skill in its catalog, look up `mattpocock-skills@claude-plugins-official` in `~/.claude/plugins/installed_plugins.json`, then read the matching `SKILL.md` and required references from the registered `installPath`.
- Apply skill workflows within the requested scope. On a build-only task, use the existing Orca task and verification criteria as the spec, and keep any hardware writes behind the project's flash approval.
