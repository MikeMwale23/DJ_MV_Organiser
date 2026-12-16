"""The stack size patch for the Windows .exe."""
import os
import struct
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "packaging"))
from set_stack_size import set_stack_size, stack_size  # noqa: E402


def fake_pe(path, magic=0x20B, reserve=1024 * 1024, overlay=b"PYINSTALLER-PKG"):
    data = bytearray(1024)
    data[:2] = b"MZ"
    struct.pack_into("<I", data, 0x3C, 0x80)
    data[0x80:0x84] = b"PE\0\0"
    opt = 0x80 + 24
    struct.pack_into("<H", data, opt, magic)
    struct.pack_into("<Q" if magic == 0x20B else "<I", data, opt + 72, reserve)
    with open(path, "wb") as f:
        f.write(bytes(data) + overlay)


@pytest.mark.parametrize("magic", [0x20B, 0x10B])
def test_set_stack_size_keeps_the_rest(tmp_path, magic):
    p = str(tmp_path / "app.exe")
    fake_pe(p, magic)
    before = open(p, "rb").read()
    old, new = set_stack_size(p, 8)
    after = open(p, "rb").read()
    assert old == 1024 * 1024 and new == 8 * 1024 * 1024 and stack_size(p) == new
    assert len(after) == len(before) and after.endswith(b"PYINSTALLER-PKG")
    changed = [i for i, (a, b) in enumerate(zip(before, after)) if a != b]
    opt = 0x80 + 24
    assert all(opt + 64 <= i < opt + 68 or opt + 72 <= i < opt + 80 for i in changed)


def test_rejects_non_programs(tmp_path):
    p = tmp_path / "x.exe"
    p.write_bytes(b"not a program" * 10)
    with pytest.raises(ValueError):
        set_stack_size(str(p))
