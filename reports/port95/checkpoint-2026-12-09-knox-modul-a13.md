# Checkpoint: Knox modul v2 di atas services.jar A13

Tanggal: 2026-12-09 (WIB) · Task: update modul KernelSU `zz-port95-knox-sf-ums` ke jar berbasis A13, bypass restrict tetap.
**Status: BELUM jadi zip. Jalan buntu di pembacaan class_data dex A13 `classes2.dex`.**

## Yang sudah tercapai

- `services.jar` A13 (`8daff18a…`) bisa diambil ulang dari `overlay-a13/system/framework/services.jar` di VPS.
- Skrip patch tersusun di VPS: `/root/oneui9.5-pipa/optionb/a13-in/patch_securefolder_a13.py` (assert IN_SHA `8daff18a`, `OUT_SHA` sementara `5550b24f…`, 6 metode + `--ums` `0x98a804`, walk ulang dex, diff dibatasi offset patch + header).
- Tabel `EDITS`/`vm` di skrip cocok dengan offset laporan (bukan terbalik): `isKnoxKeyInstallable` di `0x6dde84`, `fileRead` di `0x6dceb8`, dst. Bug lama hanya di parser.

## Temuan parse dex A13

- `classes2.dex` A13 memakai baris `class_data_item` 5 byte tetap; high bit byte pertama nama = bit flag, bukan kelanjutan uleb. Kelas anonim memakai uleb32 5 byte. Karena itu `P.uleb` berjalan keluar dari data kelas (blok virtual).
- Akibatnya `_direct_code` yang sekarang menjejak posisi byte tidak konsisten: hit kode meleset, entri ter-reset, dan `string_of` menabrak id string luar jangkauan.
- **`P.Dex.code_items(cls)` di `patch_services.py` membaca semuanya sebagai uleb dan hasilnya benar** untuk kelas yang ditarget (`isKnoxKeyInstallable -> 7200372`, `<clinit> -> 0x6dccdc`, `checkDeviceIntegrity -> 7196864`). Pemetaan bacaan: nama 5 byte -> base 32 (high bit), kode nilai kontinuasi uleb32.

## Langkah berikutnya (kalau dilanjut)

1. Buang `_direct_code`/`_class_data` dari jalur patch. `patch_methods` cukup memakai `dex.code_items(cls)` per kelas di baris `EDITS`; `_walldefs` cukup loop `class_defs` → `dex.type` → `code_items`.
2. Jalankan patch, catat `OUT_SHA` baru, ganti konstanta.
3. Susun zip modul v2 (module.prop `v2 2026-12-09`, `versionCode 2`, jar baru, `services.jar.sha256`, APK SecureFolder `a78364b9…` + KnoxCore `2d78fc05…` dari `/root/oneos-a13/apks`); `testzip`, entri sama dengan zip lama, ukuran jar `31.417.411` B.
4. Update `reports/port95/attempt13-securefolder-module-zip.md` dan laporan lokal `LAPORAN-KNOX-SECUREFOLDER.md`.

## Catatan operasi

- Agent sebelumnya gagal karena kuota token (HTTP 402), bukan karena pekerjaan.
- Larangan: jangan sentuh `/root/a14-zn.gu72/*` (agent lain), jangan hapus `optionb/in/d2-system.img`, heavy job pakai `/root/heavy.lock`.
- Sampah sementara di VPS: `/tmp/p*.py`, `/tmp/s[f-z].py`, `/tmp/t*.py`, `/tmp/m*`, `/tmp/sfout/` (kosong).
