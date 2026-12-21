# SPDX-License-Identifier: Apache-2.0
"""Exhaustively check encodings for supported addresses, rates and lengths."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from asm24 import assemble
from i2c24 import generate


def check():
    count = 0
    for mode, size in (("write", 32), ("read", 43), ("write_read", 64)):
        for addr in range(0x08, 0x78):
            for speed in (100, 400):
                for n in ([0] if mode == "write" else range(1, 9)):
                    words = assemble(generate(mode, addr, n, speed))
                    assert len(words) == size and words[-1] == 0
                    assert all(0 <= w < 2**24 for w in words)
                    # Inspect the actual LDI TX words, including the ACK schedule.
                    tx = [w & 255 for w in words if w >> 18 == 2*13]
                    expected = [2*addr] if mode != "read" else []
                    if n:
                        expected += [2*addr+1, 1 << (8-n)]
                    assert tx == expected
                    count += 1
    for tmo in (4, 65536):
        assert assemble(generate("write", 0x50, timeout=tmo))[0] == (9 << 19) + tmo - 1
    invalid = [
        ("other", 0x50), ("write", 0x07), ("read", 0x78, 1),
        ("write", 0x50, 1), ("read", 0x50, 0), ("write_read", 0x50, 9),
        ("write", 0x50, 0, 200), ("write", 0x50, 0, 100, 3),
        ("write", 0x50, 0, 400, 65537),
    ]
    for args in invalid:
        try:
            generate(*args)
        except ValueError:
            continue
        raise AssertionError(f"invalid arguments accepted {args!r}")
    print(f"{count} images checked, 2 timeout boundaries, {len(invalid)} invalid cases rejected")


if __name__ == "__main__":
    check()
