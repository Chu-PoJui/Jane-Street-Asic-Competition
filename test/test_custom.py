# SPDX-License-Identifier: Apache-2.0
"""Experiment 8D. A four-phase handshake scoreboard, including timeout ties."""
import csv
import os
from pathlib import Path
import cocotb
from test import BUSY, CLEAR, DONE, READ, ROOT, setup
from asm24 import assemble
from custom8 import source
from fifo_host import FifoHost

FULL = os.environ.get("PINSEQ8_FULL") == "1"
OUT = Path("output/custom")


async def exchange(h, symbols, hold, reply, delay, release):
    h.dut.uio_in.value = 0
    words = assemble(source(symbols, hold))
    await h.program(words)
    await h.run()
    first = 4
    index = 0
    ack = response = prev = old_data = 0
    rise = fall = None
    for t in range(1, 5001):
        st = await h.tick()
        pins, oe = h.pins()
        if st == 4:
            assert index == 0 and prev == 1 and t == rise+256 and oe == 0
            assert delay[0] > 253 and await h.send(READ, 1) == 5
            break
        assert st in (BUSY, DONE) and oe == 31 and pins <= 31
        req, data = pins >> 4, pins & 15
        if index < 8:
            assert data == (old_data if t < first else symbols[index]), (index, t, data)
            if t == first + hold:
                assert req and not prev and not ack
                rise = t
            if req and not prev:
                assert t == first+hold
            if req and t == rise+delay[index]:
                ack = 1
                response = (reply >> index) & 1
            if not req and prev:
                assert ack and t == rise+delay[index]+5
                fall = t
            if not req and ack and t == fall+release[index]:
                ack = response = 0
                old_data = data
                index += 1
                first = t + 4
        else:
            assert not req and data == old_data
        h.dut.uio_in.value = (ack << 5) | (response << 6)
        prev = req
        if st == DONE:
            assert index == 8 and t == first+1 and delay[0] <= 253
            break
    else:
        raise AssertionError("handshake watchdog expired")
    q = FifoHost(h.send)
    assert await q.rx_level() == int(st == DONE)
    result = await q.try_get()
    assert result == (reply if st == DONE else None)
    assert await h.send(CLEAR) == 0 and h.pins() == (0, 0)
    return dict(symbols="".join(f"{v:x}" for v in symbols), setup=hold,
                first_ack_delay=delay[0], completed=index,
                reply="" if result is None else f"{result:02x}",
                status=st, clocks=t, final_oe=oe)


@cocotb.test()
async def custom_handshake(dut):
    h = await setup(dut)
    rows = []
    sample = [int(c, 16) for c in "938f1c6a"]
    assert (ROOT/"programs/custom_handshake.asm").read_text() == source(sample, 4)
    for d in (253, 254, 9999):
        rows.append(await exchange(h, sample, 4, 0x96, [d]+[2]*7, [3]*8))
    for i in range(16 if FULL else 2):
        symbols = [(i+(2*i+1)*j) & 15 for j in range(8)]
        delay = [1 + (23*i + 37*j) % 251 for j in range(8)]
        release = [1 + (11*i + 19*j) % 61 for j in range(8)]
        rows.append(await exchange(h, symbols, 2+i%7, 0xa5 ^ (17*i), delay, release))
    OUT.mkdir(parents=True, exist_ok=True)
    with (OUT/"handshake.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
