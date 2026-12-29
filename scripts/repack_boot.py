#!/usr/bin/env python3
"""Rebuild a Samsung boot image around a replacement kernel and append SEANDROIDENFORCE.

Usage:
    repack_boot.py <mkbootimg.py> <mkbootimg_args.txt> <kernel> <output.img>
"""

import shlex
import subprocess
import sys
from pathlib import Path


def main() -> None:
    if len(sys.argv) != 5:
        raise SystemExit(__doc__)

    mkbootimg, args_path, kernel_path, output = sys.argv[1:5]
    args = shlex.split(Path(args_path).read_text())
    print("Parsed mkbootimg args:", args)

    if "--kernel" in args:
        args[args.index("--kernel") + 1] = kernel_path
    else:
        args += ["--kernel", kernel_path]

    if "--output" in args:
        args[args.index("--output") + 1] = output
    else:
        args += ["--output", output]

    subprocess.run([sys.executable, mkbootimg, *args], check=True)

    # Stock Samsung boot images carry a SEANDROIDENFORCE block after the
    # DTB, before the AVB footer. mkbootimg.py does not emit it.
    out_path = Path(output)
    img = out_path.read_bytes()
    page = 2048
    if "--pagesize" in args:
        page = int(args[args.index("--pagesize") + 1], 0)
    if len(img) % page:
        raise SystemExit(f"Repacked boot image is not page aligned: {len(img)}")
    marker = b"SEANDROIDENFORCE"
    img += marker + b"\x00" * (page - len(marker))
    out_path.write_bytes(img)
    print("Appended SEANDROIDENFORCE block; new size:", len(img))


if __name__ == "__main__":
    main()
