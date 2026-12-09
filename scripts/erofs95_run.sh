#!/bin/sh
# Run on pipa-build-vps only, from erofs-build/recipe: repack the permissive 9.5 system_a ext4 into EROFS,
# verify against the ext4 inode metadata, and log everything. Capped to 3 CPUs while the kernel worker runs.
# Input is read-only; nothing is mounted, no sudo, no ROM code executed. Output is NOT APPROVED FOR FLASH.
# WANT = the donor-derived input image SHA. Re-pin only after verifying the new bytes by diff against the old.
set -eu
B=$HOME/oneui9.5-pipa/erofs-build
IN=$B/input/system_a.img
WANT=75040647a3fd4d017984a5406e7e7795b6451efc746d863441c815a7f57ad869
TAG=${TAG:-run}                    # one work/report/log set per tool version; earlier runs are kept
OUT=$B/artifacts/system_a.erofs.$TAG.img
REPORT=$B/artifacts/report-$TAG
LOG=$B/logs/erofs95-$TAG.log
mkdir -p "$B/artifacts" "$B/logs" "$B/work"
exec >"$LOG" 2>&1
echo "start $(date -u +%FT%TZ) host=$(hostname)"
command -v mkfs.erofs; mkfs.erofs -V 2>&1 | head -1; dpkg-query -W erofs-utils e2fsprogs python3 2>/dev/null || true
chmod a-w "$IN"
echo "$WANT  $IN" | sha256sum -c -
[ ! -e "$B/work/$TAG" ] && [ ! -e "$OUT" ] || { echo "refusing to reuse $TAG"; exit 2; }
# -B repeats every preserved path in the build receipt (verify_aN.txt, result.json, manifest.erofs.json)
printf '%s\n' /system/build.prop /system/product/etc/selinux/product_sepolicy.cil /SHA256SUMS \
  /system/bin/auto_audio_switch.sh /system/bin/btaudio-hal-xiima /system/bin/xiaomi-touch \
  /system/etc/init/init.btaudio-xiima.rc >"$B/work/$TAG.paths"
cd "$B/recipe"
rc=0
/usr/bin/time -v nice -n 10 taskset -c 5-7 python3 -I scripts/erofs95.py -B "$B/work/$TAG.paths" \
  "$IN" "$OUT" "$B/work/$TAG" "$REPORT" || rc=$?
dump.erofs -s "$OUT" >"$REPORT/dump-superblock.txt" 2>&1 || true
fsck.erofs -p "$OUT" >"$REPORT/fsck.txt" 2>&1; echo "fsck.erofs rc=$?" >>"$REPORT/fsck.txt"
echo "end $(date -u +%FT%TZ) rc=$rc"
exit $rc
