"""Post-build verification for the SM-R880 ReSukiSU boot/AP outputs."""

import gzip
import re
import struct
import subprocess
import sys
from pathlib import Path

EXPECTED_VERSION = b"5.15.180-33003255-abR880XXS2JZE1"
BOOT_PART_SIZE = 37748736
PAGE = 2048

def align(n, a=PAGE):
    return (n + a - 1) // a * a

def parse_boot(data):
    if data[:8] != b"ANDROID!":
        raise SystemExit("boot image magic is not ANDROID!")
    kernel_size, kernel_addr, ramdisk_size, ramdisk_addr = struct.unpack_from("<4I", data, 8)
    second_size = struct.unpack_from("<I", data, 24)[0]
    page_size = struct.unpack_from("<I", data, 36)[0]
    header_version = struct.unpack_from("<I", data, 40)[0]
    cmdline = data[64:576].split(b"\x00", 1)[0]
    extra_cmdline = data[608:1632].split(b"\x00", 1)[0]
    return {
        "kernel_size": kernel_size,
        "ramdisk_size": ramdisk_size,
        "second_size": second_size,
        "page_size": page_size,
        "header_version": header_version,
        "cmdline": cmdline,
        "extra_cmdline": extra_cmdline,
    }

final_boot = Path("work/firmware/boot.img").read_bytes()
stock_boot = Path("work/firmware/boot_stock.img").read_bytes()
fb = parse_boot(final_boot)
sb = parse_boot(stock_boot)

print("Final boot header:", fb)
print("Stock boot header:", sb)

if fb["header_version"] != 2 or fb["page_size"] != PAGE:
    raise SystemExit(f"Unexpected boot header version/page size: {fb}")
if fb["cmdline"] or fb["extra_cmdline"]:
    raise SystemExit(f"Boot cmdline is not empty: {fb['cmdline']!r} / {fb['extra_cmdline']!r}")
if fb["second_size"] != 0:
    raise SystemExit(f"Unexpected second_size: {fb['second_size']}")

kernel_off = fb["page_size"]
kernel_data = final_boot[kernel_off:kernel_off + fb["kernel_size"]]
if kernel_data[:2] != b"\x1f\x8b":
    raise SystemExit("Kernel in boot.img is not gzip-compressed")
raw_kernel = gzip.decompress(kernel_data)
# The binary also contains printf format strings like "Linux version %s (%s)",
# so search all matches and pick the concrete version banner.
banners = re.findall(rb"Linux version ([^\x00\n]+)", raw_kernel)
print("Linux version strings (first 5):", [b[:96] for b in banners[:5]])
banner = next(
    (b for b in banners if b.startswith(EXPECTED_VERSION + b" ")),
    None,
)
if banner is None:
    raise SystemExit("No matching Linux 5.15.180-33003255-abR880XXS2JZE1 banner found in boot kernel")
print("Final boot kernel banner:", banner.decode("utf-8", "replace"))
if not banner.startswith(EXPECTED_VERSION + b" "):
    raise SystemExit(f"Wrong kernel version in boot.img: {banner!r}")

# Stock ramdisk modules expect this exact module_layout CRC (0xbf88116a).
# It changes whenever struct module's layout changes (e.g. BTF_MODULES).
if b"\x6a\x11\x88\xbf" not in raw_kernel:
    raise SystemExit("module_layout CRC 0xbf88116a not found in built kernel (struct module layout differs from stock)")

dist_image = Path("dist/Image-ReSukiSU-R880").read_bytes()
if kernel_data != dist_image:
    raise SystemExit("Kernel bytes inside boot.img differ from dist/Image-ReSukiSU-R880")

ramdisk_off = kernel_off + align(fb["kernel_size"])
ramdisk_data = final_boot[ramdisk_off:ramdisk_off + fb["ramdisk_size"]]
stock_ramdisk_off = sb["page_size"] + align(sb["kernel_size"])
stock_ramdisk = stock_boot[stock_ramdisk_off:stock_ramdisk_off + sb["ramdisk_size"]]
if ramdisk_data != stock_ramdisk:
    raise SystemExit("Boot ramdisk differs from stock JZE1 ramdisk")

if len(final_boot) != BOOT_PART_SIZE:
    raise SystemExit(f"Final boot.img size {len(final_boot)} != {BOOT_PART_SIZE}")

dtb_size = struct.unpack_from("<I", final_boot, 1648)[0]
dtb_off = ramdisk_off + align(fb["ramdisk_size"])
dtb_end = dtb_off + align(dtb_size)
se_off = final_boot.find(b"SEANDROIDENFORCE")
avb0_off = final_boot.find(b"AVB0")
if se_off != dtb_end:
    raise SystemExit(f"SEANDROIDENFORCE block not right after DTB: se={se_off} dtb_end={dtb_end}")
if avb0_off < se_off + PAGE or (avb0_off - se_off) % PAGE != 0 or avb0_off - se_off > 2 * PAGE:
    raise SystemExit(f"SEANDROIDENFORCE/AVB placement invalid: se={se_off} avb0={avb0_off}")
print(f"SEANDROIDENFORCE at {se_off}, AVB0 at {avb0_off} (delta {avb0_off - se_off})")

cfg = Path("dist/resukisu.config").read_text(errors="ignore")
for sym in (
    'CONFIG_KSU=y',
    'CONFIG_KSU_MANUAL_HOOK=y',
    'CONFIG_LOCALVERSION=""',
    'CONFIG_LOCALVERSION_AUTO=y',
    'CONFIG_DEBUG_INFO=y',
    'CONFIG_DEBUG_INFO_BTF=y',
    'CONFIG_DEBUG_INFO_BTF_MODULES=y',
    'CONFIG_DEBUG_INFO_DWARF4=y',
    'CONFIG_MODULE_UNLOAD=y',
    'CONFIG_MODVERSIONS=y',
    'CONFIG_MODULE_SIG=y',
    'CONFIG_MODULE_SCMVERSION=y',
    'CONFIG_KALLSYMS_ALL=y',
    'CONFIG_UNUSED_KSYMS_WHITELIST="gki/abi_symbollist.raw"',
):
    if sym not in cfg:
        raise SystemExit(f"Missing config line: {sym}")
for sym in (
    "CONFIG_MODULE_SIG_PROTECT",
    "CONFIG_UH",
    "CONFIG_RKP",
    "CONFIG_KDP",
    "CONFIG_SECURITY_DEFEX",
    "CONFIG_SVSMC",
    "CONFIG_SAMSUNG_PRODUCT_SHIP",
):
    if re.search(rf"^{sym}=y$", cfg, re.M):
        raise SystemExit(f"Samsung blocker still enabled in config: {sym}")

# Verify AP tar members are valid LZ4 frames compatible with brokkr
# (content-size present, max block size <= 1 MiB), and decode to the exact images.
for member, src in (
    ("final_ap/boot.img.lz4", "work/firmware/boot.img"),
    ("final_ap/vbmeta.img.lz4", "work/firmware/vbmeta.img"),
):
    blob = Path(member).read_bytes()
    if blob[:4] != b"\x04\x22\x4d\x18":
        raise SystemExit(f"{member}: bad LZ4 frame magic")
    flg, bd = blob[4], blob[5]
    block_max_code = (bd >> 4) & 0x7
    print(f"{member}: FLG=0x{flg:02x} BD=0x{bd:02x} block_max_code={block_max_code}")
    if not (flg & 0x08):
        raise SystemExit(f"{member}: LZ4 content size flag missing")
    if block_max_code > 6:
        raise SystemExit(f"{member}: LZ4 block size exceeds 1 MiB")
    decoded = subprocess.run(
        ["lz4", "-dc", member], check=True, stdout=subprocess.PIPE
    ).stdout
    if decoded != Path(src).read_bytes():
        raise SystemExit(f"{member}: LZ4 payload does not match {src}")

members = subprocess.run(
    ["tar", "-tf", "dist/R880_ReSukiSU_Complete_AP.tar"],
    check=True, capture_output=True, text=True,
).stdout.splitlines()
print("AP tar members:", members)
if sorted(members) != ["boot.img.lz4", "vbmeta.img.lz4"]:
    raise SystemExit(f"Unexpected AP tar members: {members}")

print("ALL FINAL VERIFICATION CHECKS PASSED")
