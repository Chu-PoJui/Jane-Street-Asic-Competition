# SPDX-License-Identifier: Apache-2.0
"""Experiment 8C. External 16-state TAP model with IDCODE and BYPASS."""
import csv
import os
from pathlib import Path
import cocotb
from test import BUSY, DONE, ROOT, preload, setup
from asm24 import assemble
from imem128 import load_extended

FULL = os.environ.get("PINSEQ8_FULL") == "1"
OUT = Path("output/jtag")
NEXT = {
    "Reset": ("Idle", "Reset"), "Idle": ("Idle", "SelectDR"),
    "SelectDR": ("CaptureDR", "SelectIR"), "SelectIR": ("CaptureIR", "Reset"),
}
for reg in ("DR", "IR"):
    for src, low, high in (
        ("Capture", "Shift", "Exit1"), ("Shift", "Shift", "Exit1"),
        ("Exit1", "Pause", "Update"), ("Pause", "Pause", "Exit2"),
        ("Exit2", "Shift", "Update"),
    ):
        NEXT[src+reg] = (low+reg, high+reg)
    NEXT["Update"+reg] = ("Idle", "SelectDR")


async def scan(h, payload, ident, initial):
    h.dut.uio_in.value = 0
    q = await preload(h, [payload])
    await h.run()
    state = initial
    instruction = 1
    shift = tdo = 0
    old = 2
    changed = edge = 0
    rises = falls = 0
    idbits, irbits, txbits, sections = [], [], [], []
    for t in range(1, 1200):
        st = await h.tick()
        pins, oe = h.pins()
        assert oe == 7 and pins <= 7 and st in (BUSY, DONE)
        ck, ms, di = pins & 1, pins >> 1 & 1, pins >> 2 & 1
        if (old ^ pins) & 6:
            assert ck == 0
            changed = t
        if (old ^ pins) & 1:
            assert t-edge >= 6
            edge = t
            if ck:
                rises += 1
                assert t-changed >= 3
                if rises <= 5:
                    assert ms == 1
                elif state == "CaptureDR":
                    assert instruction in (1, 15)
                    sections.append("IDCODE" if instruction == 1 else "BYPASS")
                    shift = ident if instruction == 1 else 0
                elif state == "ShiftDR":
                    assert tdo == shift & 1
                    if instruction == 1:
                        idbits.append(tdo)
                        shift = (shift >> 1) | di << 31
                    else:
                        txbits.append(di)
                        shift = di
                elif state == "CaptureIR":
                    sections.append("IR")
                    shift = 1
                elif state == "ShiftIR":
                    irbits.append(di)
                    shift = (shift >> 1) | di << 3
                state = NEXT[state][ms]
                if rises == 5:
                    assert state == "Reset"
                    instruction = 1
            else:
                falls += 1
                if state == "UpdateIR":
                    instruction = shift
                tdo = (shift & 1) if state in ("ShiftDR", "ShiftIR") else 0
                h.dut.uio_in.value = tdo << 3
        old = pins
        if st == DONE:
            break
    assert st == DONE and pins == 0 and state == "Idle"
    assert rises == falls == 64 and sections == ["IDCODE", "IR", "BYPASS"]
    assert idbits == [ident >> i & 1 for i in range(32)]
    assert irbits == [1]*4 and txbits == [payload >> i & 1 for i in range(8)]
    assert await q.rx_level() == 5 and await q.tx_level() == 0
    reply = bytes([await q.try_get() for _ in range(5)])
    assert int.from_bytes(reply[:4], "little") == ident
    assert reply[4] == (payload << 1) & 255
    return dict(start=initial, idcode=f"{ident:08x}", tx=f"{payload:02x}",
                bypass=f"{reply[4]:02x}", tck=rises, clocks=t, end=state)


@cocotb.test()
async def jtag_idcode_bypass(dut):
    h = await setup(dut)
    words = assemble((ROOT/"programs/jtag_scan.asm").read_text(), extended=True)
    assert 64 < len(words) <= 128
    await load_extended(h.send, words)
    rows = []
    for byte in (range(256) if FULL else [0xa5, 0x5a]):
        ident = 0x14503093 ^ (byte << 16)
        rows.append(await scan(h, byte, ident, tuple(NEXT)[byte % 16]))
    OUT.mkdir(parents=True, exist_ok=True)
    with (OUT/"scan.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
