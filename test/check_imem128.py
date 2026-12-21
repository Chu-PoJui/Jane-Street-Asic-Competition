# SPDX-License-Identifier: Apache-2.0
"""Check frozen binaries, instruction encodings and both image size limits."""
import hashlib
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from asm24 import assemble
from imem128 import combined

# SHA-256 of each complete little-endian image assembled at 6194070.
LEGACY = {
    "atomic": "1885a6643b6e4109d6ff73257cdc14503a83441ecff71a772480218b719be8aa",
    "duration": "b15b9a31197121a9acbc629d62a59cb1aa857659fbb0246b27cd64ce244479cd",
    "i2c_read_400": "5b4d0cc96eca2d377c01d592fd6cd4605e4f34efb77c2463e0b074b1108e20fd",
    "i2c_write_100": "1ac2ea648d1e2a1d29b37216b247aaf1e5bb1472d8dfbbfb6b4e926607b26867",
    "i2c_write_read_400": "56c9193502248f7d5f86a6a7b09a212e4d8e7cf6679e0acd3ef001e0934f640e",
    "pulse": "c1df738b5e3cdda4016fd2be824c21878434bf128b623a16b6e55efdcfd129d8",
    "pulse_cmp": "5207c49de32f4fd3f6df3bc7423b82f1e370e36e187501e1f0b0d757bee9bdf7",
    "spi_mode0_fifo": "e072656fb1ed2b53ccdfff3a51f679daf06bd3520d60e3d83eb4912ca53a6f46",
    "uart_rx_fifo": "1ecd867702a89e4637548798c4e477cf5171f9c752732eeeaf563a1c6ff2fa28",
    "uart_tx": "948cc3d1eae6e9a54d79be83d9430adc79d3645b117a4633991b664ca662ec10",
    "uart_tx_fifo": "6af4bad74921e909c4979a5e25d20d7b319c6b6121bd297a65277a10438fb359",
}


def rejects(source, extended):
    try:
        assemble(source, extended=extended)
    except ValueError:
        return
    raise AssertionError("invalid program accepted")


def check():
    for name, expected in LEGACY.items():
        source = (ROOT / "programs" / (name + ".asm")).read_text()
        words = assemble(source)
        assert assemble(source, extended=True) == words
        raw = b"".join(w.to_bytes(3, "little") for w in words)
        assert hashlib.sha256(raw).hexdigest() == expected, name
    count = 0
    for addr in range(128):
        listing = ["HALT HOLD"] * 128
        listing[addr] = "dest: HALT HOLD"
        # Put the branch away from the label so self and endpoint addresses work.
        pc = (addr + 1) % 128
        cases = [("BR AL", 14 << 19 | addr), ("BR LO 7", 14 << 19 | 7 << 16 | 5 << 13 | addr),
                 ("LOOP", 12 << 19 | addr)]
        for n in (0, 1, 60, 61, 4095, 4096, 8190, 8191):
            cases.append((f"BGEW {n}", (16 if addr < 64 else 19) << 19 | n << 6 | addr & 63))
        for mnemonic, expected in cases:
            listing[pc] = mnemonic + " dest"
            assert assemble("\n".join(listing), extended=True)[pc] == expected
            count += 1
    rejects("HALT HOLD\n"*65, False)
    rejects("HALT HOLD\n"*129, True)
    rejects("a: BGEW 8192 a", True)
    rejects("LOOP missing", True)
    source = combined()
    rejects(source, False)
    assert len(assemble(source, extended=True)) == 97
    assert assemble(source, extended=True) == assemble(
        (ROOT / "programs/multiprotocol128.asm").read_text(), extended=True)
    print(f"{len(LEGACY)} frozen binaries preserved, {count} target encodings checked, combined image 97/128")


if __name__ == "__main__":
    check()
