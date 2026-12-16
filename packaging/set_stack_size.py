"""Raise the stack reserve in a Windows .exe header.

PyInstaller's bootloader gives the app's main thread (and every thread and heat scan worker process,
which use the same .exe) a 1 MB stack. Some audio libraries need more than that (libsndfile's MP3
encoder overflows it), while python.exe itself reserves 2 MB. Reserving more costs no memory until
it is used.

Usage: python set_stack_size.py "dist/DJ MV Organiser/DJ MV Organiser.exe" [megabytes]
"""
from __future__ import annotations

import struct
import sys

DEFAULT_MB = 8


def _checksum(data: bytearray, checksum_offset: int) -> int:
    total = 0
    n = len(data)
    padded = data + b"\0" * (-n % 4)
    for i in range(0, len(padded), 4):
        if i == checksum_offset:
            continue
        total = (total & 0xFFFFFFFF) + struct.unpack_from("<I", padded, i)[0] + (total >> 32)
        if total > 2 ** 32:
            total = (total & 0xFFFFFFFF) + (total >> 32)
    total = (total & 0xFFFF) + (total >> 16)
    total = total + (total >> 16)
    total &= 0xFFFF
    return total + n


def set_stack_size(path: str, megabytes: int = DEFAULT_MB) -> tuple[int, int]:
    """Set SizeOfStackReserve; returns (old, new) in bytes."""
    with open(path, "rb") as f:
        data = bytearray(f.read())
    if data[:2] != b"MZ":
        raise ValueError(f"{path} is not a Windows program")
    pe = struct.unpack_from("<I", data, 0x3C)[0]
    if data[pe:pe + 4] != b"PE\0\0":
        raise ValueError(f"{path} has no PE header")
    opt = pe + 24
    magic = struct.unpack_from("<H", data, opt)[0]
    new = megabytes * 1024 * 1024
    if magic == 0x20B:     # 64-bit
        old = struct.unpack_from("<Q", data, opt + 72)[0]
        struct.pack_into("<Q", data, opt + 72, new)
    elif magic == 0x10B:   # 32-bit
        old = struct.unpack_from("<I", data, opt + 72)[0]
        struct.pack_into("<I", data, opt + 72, new)
    else:
        raise ValueError(f"{path}: unknown PE format {magic:#x}")
    checksum_offset = opt + 64
    struct.pack_into("<I", data, checksum_offset, 0)
    struct.pack_into("<I", data, checksum_offset, _checksum(data, checksum_offset))
    with open(path, "wb") as f:
        f.write(data)
    return old, new


def stack_size(path: str) -> int:
    with open(path, "rb") as f:
        data = f.read(4096)
    pe = struct.unpack_from("<I", data, 0x3C)[0]
    opt = pe + 24
    magic = struct.unpack_from("<H", data, opt)[0]
    return struct.unpack_from("<Q" if magic == 0x20B else "<I", data, opt + 72)[0]


if __name__ == "__main__":
    mb = int(sys.argv[2]) if len(sys.argv) > 2 else DEFAULT_MB
    old, new = set_stack_size(sys.argv[1], mb)
    print(f"Stack reserve {old // 1024} KB -> {new // 1024} KB in {sys.argv[1]}")
