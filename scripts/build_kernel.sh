#!/usr/bin/env bash
# Build the R880XXS2JZE1-compatible ReSukiSU kernel image.
# Run from anywhere after scripts/apply_resukisu_manual_hooks.py has patched the source.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "${REPO_ROOT}/work/kernel"

export PLATFORM_VERSION=16
export TARGET_SOC=s5e5515
export ARCH=arm64
export LLVM=1
export LLVM_IAS=1
export CROSS_COMPILE=aarch64-linux-gnu-
export CROSS_COMPILE_COMPAT=arm-linux-gnueabi-
export KBUILD_BUILD_USER=dpi
export KBUILD_BUILD_HOST=VPHORC629
export PATH="/usr/lib/llvm-14/bin:${PATH}"

# Verify we are building the same Linux version as the stock JZE1 kernel.
SRC_KVER="$(make -s kernelversion | tr -d '[:space:]')"
echo "Source kernelversion: [${SRC_KVER}]"
if [ "${SRC_KVER}" != "5.15.180" ]; then
  echo "ERROR: source kernelversion mismatch"
  printf '%s' "${SRC_KVER}" | od -An -tx1
  exit 1
fi

# Build from the exact config embedded in the stock R880XXS2JZE1 boot.img.
# The in-tree s5e5515-freshus_defconfig targets the non-Classic "fresh"
# sensor hub; stock R880 Classic (wisebs) uses CONFIG_SENSORS_SSP_WISE=y.
mkdir -p out_resukisu /tmp/r880_stock
BOOT_SRC="${REPO_ROOT}/work/firmware/boot_stock.img"
test -f "${BOOT_SRC}"
python3 "${REPO_ROOT}/scripts/extract_boot_kernel.py" "${BOOT_SRC}" /tmp/r880_stock/kernel.gz
LC_ALL=C bash scripts/extract-ikconfig /tmp/r880_stock/kernel.gz > out_resukisu/.config
test -s out_resukisu/.config
grep -q '^CONFIG_SENSORS_SSP_WISE=y$' out_resukisu/.config
grep -q '^CONFIG_SAMSUNG_PRODUCT_SHIP=y$' out_resukisu/.config

# Keep stock LOCALVERSION="" + LOCALVERSION_AUTO=y and supply the
# Samsung suffix through .scmversion, exactly like the stock build.
printf '%s' '-33003255-abR880XXS2JZE1' > .scmversion

# Stock config embeds Samsung's absolute build-host whitelist path.
./scripts/config --file out_resukisu/.config --set-str UNUSED_KSYMS_WHITELIST "gki/abi_symbollist.raw"
# ReSukiSU refuses to compile with UH/RKP/KDP; the same blocker set is
# used by the working R960 5.15 workflow. None of these options affect
# struct module layout / module_layout CRC.
for sym in MODULE_SIG_PROTECT UH RKP KDP SECURITY_DEFEX SVSMC SAMSUNG_PRODUCT_SHIP; do
  ./scripts/config --file out_resukisu/.config -d "${sym}" || true
done
# Do not let compiler-version warning differences stop the build.
./scripts/config --file out_resukisu/.config -d WERROR || true

# ReSukiSU documented build options.
for sym in KSU KERNELSU RESUKISU KSU_MANUAL_HOOK \
           KSU_MANUAL_HOOK_AUTO_INPUT_HOOK \
           KSU_MANUAL_HOOK_AUTO_SETUID_HOOK \
           KSU_MANUAL_HOOK_AUTO_INITRC_HOOK; do
  ./scripts/config --file out_resukisu/.config -e "${sym}" || true
done

make O=out_resukisu olddefconfig

echo "===== CONFIG CHECK ====="
grep -Ei "^(CONFIG_LOCALVERSION|CONFIG_LOCALVERSION_AUTO|CONFIG_DEBUG_INFO|CONFIG_DEBUG_INFO_BTF|CONFIG_MODULE_S|CONFIG_MODVERSIONS|CONFIG_UH|CONFIG_RKP|CONFIG_KDP|CONFIG_SECURITY_DEFEX|CONFIG_SVSMC|CONFIG_SAMSUNG_PRODUCT_SHIP|CONFIG_KSU|CONFIG_WERROR|CONFIG_UNUSED_KSYMS)" out_resukisu/.config || true

echo "===== STOCK ABI CONFIG STRICT CHECK ====="
# These preserve struct module/cred/pgtable layouts so the stock
# ramdisk modules accept our kernel's exported symbol CRCs.
BAD=0
for sym in \
  CONFIG_DEBUG_INFO \
  CONFIG_DEBUG_INFO_BTF \
  CONFIG_DEBUG_INFO_BTF_MODULES \
  CONFIG_DEBUG_INFO_DWARF4 \
  CONFIG_MODULE_UNLOAD \
  CONFIG_MODVERSIONS \
  CONFIG_MODULE_SIG \
  CONFIG_KALLSYMS_ALL \
  CONFIG_LOCALVERSION_AUTO \
  CONFIG_MODULE_SCMVERSION
do
  if ! grep -q "^${sym}=y$" out_resukisu/.config; then
    echo "ERROR: $sym is not enabled (stock ABI/CRC would change)"
    BAD=1
  fi
done
for sym in \
  CONFIG_MODULE_SIG_PROTECT \
  CONFIG_UH \
  CONFIG_RKP \
  CONFIG_KDP \
  CONFIG_SECURITY_DEFEX \
  CONFIG_SVSMC \
  CONFIG_SAMSUNG_PRODUCT_SHIP
do
  if grep -q "^${sym}=y$" out_resukisu/.config; then
    echo "ERROR: $sym is still enabled"
    BAD=1
  fi
done
grep -q '^CONFIG_LOCALVERSION=""$' out_resukisu/.config || { echo "ERROR: LOCALVERSION is not empty"; BAD=1; }
grep -q '^CONFIG_UNUSED_KSYMS_WHITELIST="gki/abi_symbollist.raw"$' out_resukisu/.config || { echo "ERROR: whitelist path not fixed"; BAD=1; }
if [ "${BAD}" = "1" ]; then
  echo "Stock ABI config check failed. Stop build."
  exit 1
fi

grep -q '^CONFIG_KSU=y$' out_resukisu/.config
grep -q '^CONFIG_KSU_MANUAL_HOOK=y$' out_resukisu/.config

KREL="$(make -s O=out_resukisu kernelrelease | tr -d '[:space:]')"
echo "Configured kernelrelease: [${KREL}]"
if [ "${KREL}" != "5.15.180-33003255-abR880XXS2JZE1" ]; then
  echo "ERROR: configured kernelrelease mismatch"
  printf '%s' "${KREL}" | od -An -tx1
  exit 1
fi

# ifxdhd's Makefile passes -I$(src)/include without $(srctree), which
# breaks in an O= build (src is relative to srctree, not objtree).
sed -i 's|-I$(src)/include/ -I$(src)/|-I$(srctree)/$(src)/include/ -I$(srctree)/$(src)/|' \
  drivers/net/wireless/infineon/ifxdhd/Makefile
grep -n 'EXTRA_CFLAGS += -I' drivers/net/wireless/infineon/ifxdhd/Makefile

make O=out_resukisu -j"$(nproc)"

test -f out_resukisu/arch/arm64/boot/Image
mkdir -p "${REPO_ROOT}/dist"
# Stock R880 kernel is gzip-compressed inside boot.img; match that exactly.
gzip -9 -n -c out_resukisu/arch/arm64/boot/Image > "${REPO_ROOT}/dist/Image-ReSukiSU-R880"
cp out_resukisu/.config "${REPO_ROOT}/dist/resukisu.config"

echo "===== BUILT KERNEL IMAGE ====="
ls -lh "${REPO_ROOT}/dist/Image-ReSukiSU-R880"
