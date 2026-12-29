# R880-ReSukiSU

GitHub Actions build configuration for a rooted **ReSukiSU** kernel on the
**Samsung Galaxy Watch 4 Classic 42 mm Wi-Fi (`SM-R880` / `wisebs`)** running
firmware **`R880XXS2JZE1`**.

This repository is a fork of
[AlphaKernel-R960](https://github.com/ItsJustJoshDev/AlphaKernel-R960), adapted
for the R880 JZE1 firmware. It builds only the kernel boot image and AVB
metadata; it is **not** a full firmware or a custom ROM.

> **Warning:** This is experimental. Bootloader unlock is required and trips
> Samsung's Knox/warranty state. Flash only an image built for the exact
> firmware on the watch — never flash a JZC2/R960/R880 JZE1-mismatched AP.

## Target device

| Item | Value |
|---|---|
| Device | Samsung Galaxy Watch 4 Classic 42 mm Wi-Fi |
| Model / codename | `SM-R880` / `wisebs` |
| Firmware | `R880XXS2JZE1` (base build `R880XXU2JZC2`) |
| Android / Wear OS | Android 16 / Wear OS 6.0 / One UI 8 Watch (API 36) |
| Security patch | `2026-05-05` |
| Kernel | `5.15.180-33003255-abR880XXS2JZE1` |
| Platform | `s5e5515` / `erd5515` |
| Kernel ABI | `arm64`, clang 14 |
| Userspace ABI | `armeabi-v7a`, `armeabi` (32-bit) |
| Boot partition | `37748736` bytes (36 MiB), no separate `init_boot` |
| Stock AVB | rollback index `0`, `SHA256_RSA4096` |
| Bootloader | Unlocked (`verifiedbootstate=orange`) |

## What the workflow produces

Each successful run publishes a GitHub Release tagged
`r880-resukisu-complete-ap-<run_number>` containing:

| File | Description |
|---|---|
| `R880_ReSukiSU_Complete_AP.tar` | Odin/NetOdin/Brokkr AP tar; contains `boot.img.lz4` and `vbmeta.img.lz4` |
| `R880_ReSukiSU_Complete_AP.tar.md5` | Same tar with an `.md5` suffix for tools that require it |
| `Image-ReSukiSU-R880` | The gzip-compressed kernel image inserted into `boot.img` |
| `resukisu.config` | Final kernel `.config` |
| `SHA256SUMS.txt` | Hashes of the release files |
| `RELEASE_NOTES.txt` | Build/target summary |

The workflow also uploads `dist/` as the `r880-resukisu-build-<run_number>`
artifact (retained for 7 days).

## Repository layout

```text
.github/workflows/build-r880-resukisu.yml   Manual build workflow
scripts/
  apply_resukisu_manual_hooks.py            ReSukiSU manual hooks + Samsung tweaks
  build_kernel.sh                           Config extraction, ABI checks, kernel build
  extract_boot_kernel.py                    Pull gzip kernel out of a stock boot.img
  repack_boot.py                            Rebuild boot.img + SEANDROIDENFORCE block
  verify_build.py                           Post-build verification checks
tools/
  avbtool.py                                Vendored AOSP avbtool (AVB footer/vbmeta)
guide.md                                    Build details, porting notes, troubleshooting
LICENSE                                     GPL-2.0
```

## Required release assets and workflow inputs

The workflow reads its inputs from releases in the same repository
(`${{ github.repository }}`). A fork must upload the same release tags/assets
(or point the workflow inputs at its own tags).

| Tag | Assets | Purpose |
|---|---|---|
| `source-tarballs` | `Kernel.tar.gz`, `R865FXXS2JZE1_kernel.tar.gz` | Samsung Open Source kernel tarballs; the JZE1 tarball is extracted over `Kernel.tar.gz` |
| `firmware-r880-jze1` | `boot.img`, `vbmeta.img` (or `.img.lz4` variants) | Stock R880XXS2JZE1 boot and AVB metadata |

Workflow dispatch inputs:

| Input | Default | Notes |
|---|---|---|
| `resukisu_setup_url` | `https://raw.githubusercontent.com/ReSukiSU/ReSukiSU/main/kernel/setup.sh` | ReSukiSU setup script |
| `source_release_tag` | `source-tarballs` | Release with the two Samsung tarballs |
| `firmware_release_tag` | `firmware-r880-jze1` | Release with stock R880XXS2JZE1 images |

## Running a build

1. Push the branch/tag containing the workflow (or use `main` after merge).
2. Open **Actions → Build SM-R880 ReSukiSU Complete AP → Run workflow**.
3. Keep the three inputs at their defaults (unless building from different
   release tags) and start the run.
4. Wait for the **Verify build outputs** step to pass. The workflow then
   publishes the release and artifact automatically.

From the command line:

```sh
gh workflow run build-r880-resukisu.yml \
  --repo bqubique/R880-ReSukiSU \
  --ref main
```

The workflow requests `contents: write` so it can create the GitHub Release.

## What the build does

1. **Download sources** — `Kernel.tar.gz` and `R865FXXS2JZE1_kernel.tar.gz`.
2. **Prepare firmware** — normalize `boot.img`/`vbmeta.img` (plain or LZ4) into
   `work/firmware/`, then verify the stock boot image contains the
   `abR880XXS2JZE1` kernel tag.
3. **Extract kernel source** — extract `Kernel.tar.gz`, then overlay the JZE1
   source tarball (`--strip-components=1`).
4. **Add ReSukiSU** — run the ReSukiSU `setup.sh`.
5. **Apply manual hooks** — `scripts/apply_resukisu_manual_hooks.py` adds the
   required hooks (`stat`, `execve`/`execveat`, `faccessat`, `reboot`) and
   best-effort optional hooks (input, setresuid, sys_read, SELinux exports).
6. **Build the kernel** — `scripts/build_kernel.sh`:
   - extracts the `.config` embedded in the stock R880XXS2JZE1 `boot.img`
     (the in-tree `s5e5515-freshus_defconfig` is for the non-Classic sensor
     hub; R880 Classic needs `CONFIG_SENSORS_SSP_WISE=y`);
   - writes `.scmversion=-33003255-abR880XXS2JZE1` and checks the resulting
     `kernelrelease` is exactly `5.15.180-33003255-abR880XXS2JZE1`;
   - disables `MODULE_SIG_PROTECT`, `UH`, `RKP`, `KDP`, `SECURITY_DEFEX`,
     `SVSMC`, `SAMSUNG_PRODUCT_SHIP` and `WERROR`;
   - preserves the stock ABI options (`DEBUG_INFO`, `DEBUG_INFO_BTF`,
     `DEBUG_INFO_BTF_MODULES`, `DEBUG_INFO_DWARF4`, `MODULE_UNLOAD`,
     `MODVERSIONS`, `MODULE_SIG`, `KALLSYMS_ALL`, `LOCALVERSION_AUTO`,
     `MODULE_SCMVERSION`, empty `LOCALVERSION`) so the stock ramdisk modules
     keep working;
   - fixes the `ifxdhd` Makefile include path for `O=` builds;
   - builds with clang 14 and writes a `gzip -9` kernel plus `resukisu.config`.
7. **Repack `boot.img`** — unpack the stock v2 boot image, replace the kernel,
   rebuild with the original ramdisk/cmdline/DTB, append the Samsung
   `SEANDROIDENFORCE` block, and add an AVB hash footer using a fresh local
   RSA-4096 key (partition size `37748736`, rollback index `0`).
8. **Generate `vbmeta.img`** — flags `3`, same local key, includes the boot
   hash descriptor, rollback index `0`.
9. **Package** — LZ4-compress `boot.img` and `vbmeta.img`
   (`--content-size -B6 -9`), create the POSIX tar with both `.img.lz4`
   members, and write checksums and release notes.
10. **Verify** — `scripts/verify_build.py` checks:
    - final boot image header, empty cmdline, gzip kernel, exact kernel banner;
    - stock `module_layout` CRC `0xbf88116a` is present;
    - ramdisk bytes match stock JZE1;
    - final boot image size and `SEANDROIDENFORCE`/`AVB0` placement;
    - required config options and disabled blockers;
    - LZ4 frame flags, 1 MiB block limit, decoded payloads match;
    - AP tar contains exactly `boot.img.lz4` and `vbmeta.img.lz4`.

## Flashing

Use only on **SM-R880 running `R880XXS2JZE1`** with an unlocked bootloader.

1. Download `R880_ReSukiSU_Complete_AP.tar` (or `.tar.md5`) from the release.
2. Put the watch in Download mode and flash the AP.
   - With Brokkr:
     ```sh
     brokkr -a R880_ReSukiSU_Complete_AP.tar --wireless
     ```
   - With Odin/NetOdin, load the AP tar into the AP slot.
3. Let the watch boot. First boot takes a few minutes.

The AP contains only `boot.img.lz4` and `vbmeta.img.lz4`; it does not replace
the rest of the firmware. Still, keep the matching stock restore tar
(`R880XXS2JZE1` stock `boot` + `vbmeta`) available before flashing.

## Verify after boot

On the watch (or over ADB):

```sh
uname -r
# 5.15.180-33003255-abR880XXS2JZE1

getprop ro.boot.verifiedbootstate
# orange

getprop ro.boot.vbmeta.device_state
# unlocked
```

Root manager check:

```sh
PKG=com.resukisu.resukisu
LIB="$(dumpsys package "$PKG" | sed -n 's/.*legacyNativeLibraryDir=//p' | head -1)"
"$LIB/arm/libksud.so" debug su -g id
# uid=0(root) ...
```

ReSukiSU/BakaSU Manager should report the kernel as **Working**. If the manager
uses a different package name, find `libksud.so` under the package's native
library directory instead of hard-coding `com.resukisu.resukisu`.

## Recovery

If the watch bootloops, flash the stock `R880XXS2JZE1` `boot` and `vbmeta`
images (Download mode) to return to stock. Do not flash another model's or
firmware's boot image.

## Notes

- Firmware updates/OTAs should be disabled; an OTA can replace the rooted boot
  image or change the expected kernel/AVB values.
- See [`guide.md`](guide.md) for how the pieces fit together, porting to
  another firmware/device, and troubleshooting.
- ReSukiSU is maintained upstream at
  <https://github.com/ReSukiSU/ReSukiSU>.

## License

Kernel-side work and patches are **GPL-2.0-only**, matching the Linux/Samsung
kernel source. Third-party components (ReSukiSU, AOSP `avbtool`) remain under
their own upstream licenses.
