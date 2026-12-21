#!/usr/bin/env python3
"""
Flip 1 bit in the last payload byte of a media file to demonstrate SHA-256
avalanche sensitivity while keeping audio/image headers intact.

Usage:
    python scripts/flip_one_byte.py <input_file> [output_file]
"""

import hashlib
import sys
from pathlib import Path


def sha256_hex(data: bytes) -> str:
    return "0x" + hashlib.sha256(data).hexdigest()


def flip_last_byte(src: Path, dst: Path) -> None:
    raw = src.read_bytes()
    if not raw:
        raise SystemExit(f"Input file is empty: {src}")

    tampered = raw[:-1] + bytes([raw[-1] ^ 0x01])
    dst.write_bytes(tampered)

    print(f"Input : {src} ({len(raw)} bytes)")
    print(f"Before: {sha256_hex(raw)}")
    print(f"Output: {dst} ({len(tampered)} bytes)")
    print(f"After : {sha256_hex(tampered)}")


def main() -> None:
    if len(sys.argv) < 2:
        raise SystemExit("Usage: python scripts/flip_one_byte.py <input_file> [output_file]")

    src = Path(sys.argv[1])
    if not src.exists():
        raise SystemExit(f"File not found: {src}")

    if len(sys.argv) >= 3:
        dst = Path(sys.argv[2])
    else:
        dst = src.with_name(f"{src.stem}_tampered_1byte{src.suffix}")

    flip_last_byte(src, dst)


if __name__ == "__main__":
    main()
