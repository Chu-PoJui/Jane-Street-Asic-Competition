# SPDX-License-Identifier: Apache-2.0
"""Experiment 8B. Resolve P0 with one modeled 1-Wire device on every clock."""
import csv
import os
from pathlib import Path
import cocotb
from test import BUSY, CLEAR, DONE, READ, image, setup
from fifo_host import FifoHost

FULL = os.environ.get("PINSEQ8_FULL") == "1"
OUT = Path("output/onewire")


def crc8(data):
    # Maxim/Dallas ROM check byte. External scoreboard only.
    acc = 0
    for value in data:
        acc ^= value
        for _ in range(8):
            acc = (acc >> 1) ^ (0x8c if acc & 1 else 0)
    return acc


async def one_device(h, rom, start_delay, presence):
    h.dut.uio_in.value = 1
    await h.program(image("onewire_read_rom"))
    await h.run()
    low = False
    starts, widths = [], []
    reset_release = None
    command = 0
    for t in range(1, 420001):
        st = await h.tick()
        value, oe = h.pins()
        assert oe in (0, 1) and value == 0, ("drive high or other pad", t, value, oe)
        if oe and not low:
            starts.append(t)
            if len(starts) == 2:
                assert reset_release and t-reset_release >= 28801
            if len(starts) > 2:
                assert t-starts[-2] == (4381 if len(starts) == 10 else 4380)
        if low and not oe:
            slot = len(starts)-2
            duration = t-starts[-1]
            widths.append(duration)
            if slot < 0:
                assert duration == 30000
                reset_release = t
            elif slot < 8:
                assert duration in (360, 3960)
                command |= int(duration == 360) << slot
                if slot == 7:
                    assert command == 0x33
            else:
                assert duration == 180
        low = bool(oe)
        target_low = False
        if reset_release is not None and presence:
            target_low = start_delay <= t-reset_release < start_delay+presence
        bit = len(starts)-10
        if bit >= 0:
            assert command == 0x33 and 0 <= bit < 64
            # A zero holds the released line down to 45 us, a one leaves it high.
            target_low = t-starts[-1] < 2700 and not ((rom[bit//8] >> (bit%8)) & 1)
        h.dut.uio_in.value = int(not low and not target_low)
        if st != BUSY:
            break
    else:
        raise AssertionError("1-Wire watchdog expired")
    q = FifoHost(h.send)
    assert oe == 0 and starts and reset_release
    if presence:
        assert st == DONE and len(widths) == len(starts) == 73
        assert t-starts[-1] == 4380
        assert await q.rx_level() == 8
        readback = bytes([await q.try_get() for _ in range(8)])
        assert readback == rom and crc8(readback) == 0
        assert await h.read(4, 6) == presence
    else:
        assert st == 4 and len(widths) == 1 and await q.rx_level() == 0
        assert t-reset_release == 6003
        assert await h.send(READ, 1) == 6
        readback = b""
    assert await h.send(CLEAR) == 0 and h.pins() == (0, 0)
    return dict(presence_delay=start_delay, presence_ticks=presence, reset_ticks=widths[0],
                write_slots=min(len(widths)-1, 8), command_hex=f"{command:02x}" if presence else "",
                read_slots=max(0, len(widths)-9), rom_hex=readback.hex(),
                status=st, released=1, clocks=t)


@cocotb.test()
async def onewire_read_and_missing(dut):
    h = await setup(dut)
    rows = [await one_device(h, b"", 0, 0)]
    cases = [(1800, 7200, "280180a55a00ff")]
    if FULL:
        cases += [(901, 3601, "28000000000000"), (3599, 14399, "28ffff55aa807e")]
    for delay, duration, serial in cases:
        data = bytes.fromhex(serial)
        rows.append(await one_device(h, data + bytes([crc8(data)]), delay, duration))
    OUT.mkdir(parents=True, exist_ok=True)
    with (OUT/"rom.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
