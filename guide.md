# R880 build and porting guide

This guide explains how the workflow builds a rooted ReSukiSU boot image for
the **Samsung Galaxy Watch 4 Classic 42 mm Wi-Fi (`SM-R880` / `wisebs`)** on
**`R880XXS2JZE1`**, and what to change when porting the workflow to another
firmware or watch.

See [`README.md`](README.md) for the short version and flashing steps.

---

## 1. Target values

| Item | R880 JZE1 value |
|---|---|
| Device | Galaxy Watch 4 Classic 42 mm Wi-Fi |
| Model / codename | `SM-R880` / `wisebs` |
| Firmware | `R880XXS2JZE1` (base `R880XXU2JZC2`) |
| Android / Wear OS | 16 / Wear OS 6.0 / One UI 8 Watch (API 36) |
| Security patch | `2026-05-05` |
| Expected kernel release | `5.15.180-33003255-abR880XXS2JZE1` |
| Platform | `s5e5515` |
| Architecture | `arm64` kernel, 32-bit `armeabi-v7a` userspace |
| Boot partition size | `37748736` bytes (36 MiB) |
| Separate `init_boot` | **No** — kernel and ramdisk are both in `boot.img` |
| Stock AVB rollback index | `0` |
| Stock AVB algorithm | `SHA256_RSA4096` |
| Stock kernel compression | gzip |
| Stock boot header | v2, page size `2048` |
| Module layout CRC marker | `0xbf88116a` (`b"\x6a\x11\x88\xbf"`) |

---

## 2. How the build works

### 2.1 Source tarballs

Two assets from the `source-tarballs` release are required:

- `Kernel.tar.gz` — base Samsung kernel source tree.
- `R865FXXS2JZE1_kernel.tar.gz` — JZE1 source overlay (extracted with
  `--strip-components=1` over the base tree).

The workflow checks that `make -s kernelversion` reports `5.15.180` before
building.

### 2.2 Kernel config

The build does **not** use the in-tree `s5e5515-freshus_defconfig`. That
defconfig targets the non-Classic sensor hub; the R880 Classic (`wisebs`)
needs `CONFIG_SENSORS_SSP_WISE=y`.

Instead, `scripts/build_kernel.sh`:

1. Pulls the gzip kernel out of the stock R880XXS2JZE1 `boot.img` with
   `scripts/extract_boot_kernel.py`.
2. Extracts the embedded config with `scripts/extract-ikconfig`.
3. Verifies `CONFIG_SENSORS_SSP_WISE=y` and `CONFIG_SAMSUNG_PRODUCT_SHIP=y`
   are present.
4. Writes `.scmversion` as `-33003255-abR880XXS2JZE1` while leaving
   `LOCALVERSION=""` and `LOCALVERSION_AUTO=y`.
5. Verifies the configured `kernelrelease` is exactly
   `5.15.180-33003255-abR880XXS2JZE1`.

### 2.3 ReSukiSU and manual hooks

`scripts/apply_resukisu_manual_hooks.py` runs after the ReSukiSU `setup.sh`
and adds:

- **Required hooks:** `stat`, `execve`/`execveat`, `faccessat`, `reboot`.
- **Best-effort optional hooks:** input, `setresuid`, sysread, SELinux
  exports.

It is idempotent: a hook already tagged in a source file is skipped.

Do **not** blindly add `ksu_handle_fstat64_ret()` in `fs/stat.c`. Samsung's
JZE1 `stat.c` has `cp_new_stat64()` paths where the syscall variable is `dfd`
rather than `fd`; injecting it produced `use of undeclared identifier 'fd'`.
The required stat hooks above are kept, and the fstat64-ret hook is skipped
unless the exact `SYSCALL_DEFINE2(fstat64)` body is hand-patched.

### 2.4 Samsung blockers and stock ABI

The stock config embeds an absolute build-host path for the symbol whitelist;
the script replaces it with the in-tree path:

```text
CONFIG_UNUSED_KSYMS_WHITELIST="gki/abi_symbollist.raw"
```

The following Samsung blockers are disabled for ReSukiSU:

```text
CONFIG_MODULE_SIG_PROTECT
CONFIG_UH
CONFIG_RKP
CONFIG_KDP
CONFIG_SECURITY_DEFEX
CONFIG_SVSMC
CONFIG_SAMSUNG_PRODUCT_SHIP
```

`CONFIG_WERROR` is disabled so compiler-version warnings do not stop the
build.

The build **requires** these stock ABI options to stay enabled, because they
control `struct module` and exported symbol CRCs used by the stock ramdisk
modules:

```text
CONFIG_DEBUG_INFO=y
CONFIG_DEBUG_INFO_BTF=y
CONFIG_DEBUG_INFO_BTF_MODULES=y
CONFIG_DEBUG_INFO_DWARF4=y
CONFIG_MODULE_UNLOAD=y
CONFIG_MODVERSIONS=y
CONFIG_MODULE_SIG=y
CONFIG_KALLSYMS_ALL=y
CONFIG_LOCALVERSION_AUTO=y
CONFIG_MODULE_SCMVERSION=y
CONFIG_LOCALVERSION=""
```

If any of these changes, the stock ramdisk modules can fail to load with a
`module_layout` CRC mismatch. `scripts/verify_build.py` checks for
`0xbf88116a` in the built kernel to catch this.

The build also fixes the `ifxdhd` Makefile include path for `O=` builds:

```text
-I$(src)/include/  →  -I$(srctree)/$(src)/include/
```

### 2.5 Boot repack and AVB

1. `unpack_bootimg.py` unpacks `work/firmware/boot_stock.img`.
2. The kernel is replaced with `dist/Image-ReSukiSU-R880` (gzip-compressed).
3. `scripts/repack_boot.py` calls `mkbootimg.py` and appends the Samsung
   `SEANDROIDENFORCE` page after the DTB, before the AVB footer.
4. `avbtool.py add_hash_footer` signs `boot.img` with a fresh local RSA-4096
   key, partition size `37748736`, rollback index `0`.
5. `avbtool.py make_vbmeta_image` creates `vbmeta.img` with flags `3`
   (verification and hashtree disabled at the top level), rollback index `0`,
   and the boot hash descriptor.

The watch bootloader must be unlocked; the resulting `vbmeta.img` is signed by
a build-local key rather than Samsung's key.

### 2.6 Packaging and verification

- `boot.img` and `vbmeta.img` are LZ4-compressed with
  `--content-size -B6 -9`. Brokkr requires the content-size field and a max
  block size of 1 MiB; stock-like LZ4 headers are expected by NetOdin/Odin.
- The AP tar is POSIX ustar with exactly `boot.img.lz4` and `vbmeta.img.lz4`.
- `scripts/verify_build.py` validates the kernel banner, module CRC, ramdisk
  bytes, image size, `SEANDROIDENFORCE`/`AVB0` placement, config options,
  LZ4 frames, decoded payloads, and tar members.

---

## 3. Prerequisites

- GitHub repository admin/maintainer access to run the workflow.
- Workflow permissions: the workflow requests `contents: write` so it can
  publish a release.
- GitHub Actions runners: `ubuntu-22.04` (the build uses `clang-14`,
  `lld-14`, `gcc-aarch64-linux-gnu`, and `gcc-arm-linux-gnueabi`).
- A release tag with the source tarballs and a release tag with the stock
  firmware images (see the table in `README.md`).
- `tools/avbtool.py` is vendored in this repository, so no network download
  of `avbtool` is needed.

---

## 4. Porting to another firmware or watch

### 4.1 Collect the target device values

From the target watch:

```sh
getprop ro.product.model
getprop ro.product.device
getprop ro.product.name
getprop ro.build.PDA
getprop ro.build.version.release
getprop ro.build.version.sdk
getprop ro.boot.verifiedbootstate
uname -r
uname -m
```

Also inspect the stock firmware with `avbtool` before changing the build:

```sh
python3 tools/avbtool.py info_image --image boot.img
python3 tools/avbtool.py info_image --image vbmeta.img
```

Record:

- exact firmware/build and kernel release;
- whether `init_boot` exists (R880 has no `init_boot`);
- boot partition size from `--partition_size` (do not guess);
- stock rollback index (never lower it; a lower value can trigger
  `SW REV CHECK FAIL`);
- stock kernel compression and boot header/page size;
- the stock ramdisk module `module_layout` CRC, if the target uses
  `MODVERSIONS`/BTF.

### 4.2 Files and constants to change

Use this checklist when adapting the workflow to another device/firmware:

1. **Workflow target names/inputs** — update the workflow name, input
   descriptions/default `firmware_release_tag`, and `source-tarballs` asset
   names if they differ.
2. **Firmware tag** — upload stock `boot.img` and `vbmeta.img` to a new
   prerelease (for example `firmware-r880-<build>`) and update the default
   input.
3. **Source tarballs** — update the filenames and the kernelversion expected
   in `scripts/build_kernel.sh`. Keep the overlay extraction order
   (`Kernel.tar.gz`, then the device/build tarball with
   `--strip-components=1`).
4. **Kernel config expectations** — update the checked config symbols and
   sensor-hub options for the target's defconfig/stock boot config.
5. **`.scmversion` / expected kernelrelease** — update both values in
   `scripts/build_kernel.sh` and `EXPECTED_VERSION` in
   `scripts/verify_build.py`.
6. **ABI checks** — update the required/disabled config lists if the target's
   stock kernel uses different options. Do not drop BTF/module-layout options
   without checking stock ramdisk module compatibility.
7. **Boot image layout** — if the target has `init_boot`, unpack/repack both
   images; the R880 workflow only handles `boot.img`.
8. **Partition size and rollback index** — update `BOOT_PART_SIZE` and
   `STOCK_RB` in the workflow and in `scripts/verify_build.py` (and the
   header-version/format checks if they differ).
9. **Output names** — update `Image-ReSukiSU-*`, the AP tar/md5 names, release
   tag/name, and `verify_build.py` paths.
10. **Verify script** — update `EXPECTED_VERSION`, `BOOT_PART_SIZE`, the
    module CRC bytes (if applicable), and expected config options.
11. **Documentation** — update `README.md` and this guide's target table.

### 4.3 Porting checklist

- [ ] Source kernel tree reports the expected `kernelversion`.
- [ ] Stock `boot.img` has the expected kernel tag and embedded config.
- [ ] ReSukiSU `setup.sh` completes.
- [ ] Required manual hooks apply without errors.
- [ ] Config checks pass and expected kernelrelease matches.
- [ ] Built kernel is gzip-compressed (or matches stock compression).
- [ ] Ramdisk bytes match stock after repack.
- [ ] `SEANDROIDENFORCE` is after DTB and before `AVB0` with valid alignment.
- [ ] `vbmeta.img` and LZ4 frames pass `verify_build.py`.
- [ ] AP tar has the expected members.
- [ ] Stock restore images are kept for recovery before flashing.

---

## 5. Troubleshooting

### `ERROR: source kernelversion mismatch`

The extracted tree is not the expected 5.15.180 tree. Check the
`source-tarballs` assets and that `R865FXXS2JZE1_kernel.tar.gz` is extracted
over `Kernel.tar.gz` with `--strip-components=1`.

### `ERROR: ... is not enabled` / `... is still enabled`

The stock `boot.img` is not the expected build, or `scripts/config` did not
apply. Confirm the firmware release tag is `firmware-r880-jze1` and inspect
`out_resukisu/.config`.

### `module_layout CRC 0xbf88116a not found`

A stock ABI option (especially `DEBUG_INFO_BTF_MODULES` or other BTF/module
flags) changed. Re-check the ABI option list instead of disabling BTF.

### `use of undeclared identifier 'fd'` in `fs/stat.c`

A `fstat64` return hook was injected into the wrong function. The R880
patcher deliberately skips `ksu_handle_fstat64_ret`; do not add it blindly.

### `SEANDROIDENFORCE` or AVB placement check fails

The repacked boot image layout differs from stock. Check that
`unpack_bootimg.py`/`mkbootimg.py` preserved the v2 header, page size 2048,
ramdisk, and DTB, and that `repack_boot.py` appended the marker page.

### LZ4/AP tar check fails

Keep `lz4 --content-size -B6 -9` and the POSIX tar with exactly the two
`.img.lz4` members. NetOdin/Brokkr reject plain images or plain LZ4 frames.

### Watch bootloops after flashing

Flash the stock `R880XXS2JZE1` `boot.img` and `vbmeta.img` in Download mode.
Do not mix with R960 or JZC2 images. Then re-check the build logs before
retrying.

---

## 6. Safety

- Unlocking the bootloader trips Knox/warranty state.
- Do not take OTA updates while rooted; they can replace the boot image or
  change AVB/kernel expectations.
- Never flash another model's or another firmware version's boot/vbmeta.
- Keep a stock restore image for the exact firmware on hand at all times.
