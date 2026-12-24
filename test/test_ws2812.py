# SPDX-License-Identifier: Apache-2.0
"""Experiment 8A. Only Tiny Tapeout pins, independent GRB decoder, no DUT hierarchy."""
import csv
import os
from pathlib import Path
import cocotb
from cocotb.triggers import ClockCycles
from cocotb.utils import get_sim_time
from test import BUSY, CLEAR, DONE, READ, ROOT, STATUS, preload, setup
from asm24 import assemble
from timing24 import compile_text
from ws2812 import grb, image

FULL = os.environ.get("PINSEQ8_FULL") == "1"
OUT = Path("output/ws2812")
# Independent of the program generator. Cycle targets and published windows in ns.
# Each symbol has (high min, high max, low min, low max).
SPEC = {
    "legacy": (75, (24, 48), ((250, 550, 700, 1000), (650, 950, 300, 600)), 50_000),
    "v6": (76, (19, 38), ((220, 380, 580, 1000), (580, 1000, 580, 1000)), 280_000),
}
CLOCK_PS = 16666
LATCH = 18000
PATTERNS = [[0xff00aa, 0x805501], [0x00ff55, 0x7faa80]]


def save(name, rows):
    OUT.mkdir(parents=True, exist_ok=True)
    with (OUT / (name + ".csv")).open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def reference(colors):
    return b"".join(bytes.fromhex(s[2:4]+s[:2]+s[4:]) for s in (f"{c:06x}" for c in colors))


def pixels(data):
    return [(r << 16) | (g << 8) | b for g, r, b in zip(data[0::3], data[1::3], data[2::3])]


def check(profile, name, colors, rises, falls, done):
    """Sample indices are relative to the edge accepting START. Validate both
    target cycles and datasheet bounds. The last low merges into the latch."""
    period, targets, limits, reset_ns = SPEC[profile]
    expected = reference(colors)
    if len(rises) != len(falls) or len(rises) != len(expected)*8:
        raise AssertionError(("length", len(rises), len(falls)))
    if rises[0] != 18004 or (rises[0]-1)*CLOCK_PS <= reset_ns*1000:
        raise AssertionError(("prefix", rises[0]))
    rows = []
    recovered = bytearray()
    for i, (rise, fall) in enumerate(zip(rises, falls)):
        high = fall-rise
        # Infer a bit from the observed high alone. Never use payload to select a window.
        options = [b for b, (lo, hi, _, _) in enumerate(limits)
                   if lo*1000 <= high*CLOCK_PS <= hi*1000]
        if len(options) != 1:
            raise AssertionError(("high_window", i, high))
        bit = options[0]
        if high != targets[bit]:
            raise AssertionError(("high_target", i, high))
        if i % 8 == 0:
            recovered.append(0)
        recovered[-1] = (recovered[-1] << 1) | bit
        final = i+1 == len(rises)
        low = None if final else rises[i+1]-fall
        if not final:
            if high+low != period:
                raise AssertionError(("period", i, high+low))
            low_min, low_max = limits[bit][2:]
            if not low_min*1000 <= low*CLOCK_PS <= low_max*1000:
                raise AssertionError(("low_window", i, low))
            if profile == "v6" and (high+low)*CLOCK_PS < 1_250_000:
                raise AssertionError(("cell_min", i))
        kind = ("last" if final else "pixel" if (i+1) % 24 == 0 else
                "byte" if (i+1) % 8 == 0 else "bit")
        rows.append(dict(frame=name, profile=profile, index=i, byte=i//8, pixel=i//24,
                         color="GRB"[(i//8)%3], bit_index=7-i%8, decoded=bit, rise=rise,
                         fall=fall, high=high, low=low, period=None if final else high+low,
                         boundary=kind, tail_low_to_done=done-fall if final else None))
    if recovered != expected or pixels(recovered) != colors:
        raise AssertionError(("payload", name, recovered.hex(), expected.hex()))
    # Reserve the unobservable final bit tail before counting reset time.
    budget = done-(rises[-1]+period)
    if budget*CLOCK_PS <= reset_ns*1000 or budget != LATCH:
        raise AssertionError(("reset", budget))
    return rows


async def feed(h, q, data):
    """Only while a frame is active. Poll a snapshot, then complete a TX push."""
    for byte in data:
        while await q.tx_level() == 8:
            await ClockCycles(h.dut.clk, 96, rising=False)
        assert await q.try_put(byte)
    assert await h.send(STATUS) == BUSY


async def trace(h, data, *, empty=False):
    q = await preload(h, data[:8])
    await h.run()
    t0 = get_sim_time(unit="ps")
    rises, falls = [], []
    last = 0
    writer = None
    for t in range(1, 40000 + 640*len(data)):
        st = await h.tick()
        value, oe = h.pins()
        if empty and st == 9:
            assert oe == 0 and len(rises) == len(falls) == 8
            assert await h.send(READ, 1) == 3 and await q.tx_level() == 0
            assert await h.send(STATUS) == 9
            return rises, falls, t
        assert oe == 1 and value in (0, 1), (t, value, oe, st)
        if value != last:
            (rises if value else falls).append(t)
            last = value
            if len(rises) == 1 and value and len(data) > 8:
                writer = cocotb.start_soon(feed(h, q, data[8:]))
        if st == DONE:
            assert not empty and value == 0 and (writer is None or writer.done())
            if writer:
                await writer
            assert get_sim_time(unit="ps") - t0 == t*CLOCK_PS
            assert await q.tx_level() == 0 and await h.send(READ, 1) == 31
            assert await h.send(STATUS) == DONE and h.pins() == (0, 1)
            return rises, falls, t
        if writer is None or writer.done():
            if writer is not None and st != BUSY:
                await writer
            assert st == BUSY, (t, st)
    raise AssertionError("no HALT before watchdog")


async def good(h, profile, name, colors):
    data = grb(colors)
    assert data == reference(colors)
    observed = await trace(h, data)
    return check(profile, name, colors, *observed)


@cocotb.test()
async def ws2812_reload_free(dut):
    h = await setup(dut)
    rows = []
    for mode in (SPEC if FULL else ["legacy"]):
        file = ROOT / "programs" / f"ws2812_{mode}.tasm"
        words = compile_text(file.read_text()).words
        assert words == image(2, mode).words
        await h.program(words)
        for i, colors in enumerate(PATTERNS):
            # No additional CLEAR or LOAD between these two frames.
            rows += await good(h, mode, f"{mode}_reuse{i}", colors)
    save("reuse", rows)


@cocotb.test()
async def ws2812_stream(dut):
    h = await setup(dut)
    rows = []
    for mode in (SPEC if FULL else ["v6"]):
        count = 85 if FULL else 4
        colors = pixels(bytes(range(255))) if FULL else [0x80ff00, 0x123456, 0xaa55aa, 0x555aff]
        assert len(colors) == count
        await h.program(image(count, mode).words)
        rows += await good(h, mode, f"{mode}_stream", colors)
    save("stream", rows)


@cocotb.test()
async def ws2812_starvation(dut):
    h = await setup(dut)
    await h.program(image(1, "legacy").words)
    rises, falls, t = await trace(h, b"\x80", empty=True)
    assert [f-r for r, f in zip(rises, falls)] == [48]+[24]*7
    assert t == 18004+600-1
    assert await h.send(CLEAR) == 0 and h.pins() == (0, 0)
    await h.program([1])
    await h.run()
    assert await h.tick() == DONE
    save("starvation", [dict(bytes_given=1, clocks_to_fault=t, bits=len(rises),
                             fault=9, pc=3, oe=0, recovery="PASS")])


@cocotb.test()
async def ws2812_negative_controls(dut):
    h = await setup(dut)
    valid = image(1, "legacy").source
    colors = [0x1380fe]
    bad = [
        ("uncompensated", "PIN 0 0 25", "PIN 0 0 27", "period"),
        ("too_short_zero", "bit1:\n    PIN 0 1 24", "bit1:\n    PIN 0 1 10", "high_window"),
        ("late_one", "SHOUT 0 MSB 24", "SHOUT 0 MSB 36", "high_window"),
        ("wrong_order", "SHOUT 0 MSB", "SHOUT 0 LSB", "payload"),
        ("short_latch", "latch:\n    DELAY 18000", "latch:\n    DELAY 2000", "reset"),
    ]
    rows = []
    for name, before, after, expected in (bad if FULL else bad[:1]):
        assert before in valid
        corrupt = valid.replace(before, after, 1)
        await h.program(assemble(corrupt))
        seen = await trace(h, grb(colors))
        try:
            check("legacy", name, colors, *seen)
        except AssertionError as exc:
            reason, detail = exc.args[0][:2]
            assert reason == expected, (name, exc.args)
            if name == "uncompensated":
                assert detail == 7 and exc.args[0][2] == 77
            rows.append(dict(fault=name, expected=expected, caught=reason, detail=detail))
        else:
            raise AssertionError(f"missed {name}")
    save("faults", rows)
