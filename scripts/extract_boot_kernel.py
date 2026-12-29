"""Extract the gzip-compressed kernel blob from an Android boot image."""

import struct
import sys
from pathlib import Path

boot = Path(sys.argv[1]).read_bytes()
if boot[:8] != b"ANDROID!":
    raise SystemExit("stock boot.img has bad magic")
kernel_size = struct.unpack_from("<I", boot, 8)[0]
page_size = struct.unpack_from("<I", boot, 36)[0]
kernel = boot[page_size:page_size + kernel_size]
if kernel[:2] != b"\x1f\x8b":
    raise SystemExit("stock kernel is not gzip-compressed")
Path(sys.argv[2]).write_bytes(kernel)
