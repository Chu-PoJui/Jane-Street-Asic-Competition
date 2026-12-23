# SPDX-License-Identifier: Apache-2.0
"""Experiment 5. Only the Tiny Tapeout pins are visible to the scoreboard."""
import csv
from itertools import product
import os
from pathlib import Path
import random

import cocotb
from cocotb.triggers import RisingEdge, Timer
from cocotb.utils import get_sim_time

from test import BUSY, READ, ROOT, STATUS, assemble, setup

PERIOD = 16666  # ps, same clock as test.setup
FULL = os.getenv("PINSEQ5_FULL") == "1"
REPORT = Path("output/responder")
MASK = 0x0E
PINS = {2: "short", 4: "medium", 8: "long"}


def save(filename, rows):
    REPORT.mkdir(parents=True, exist_ok=True)
    with (REPORT / filename).open("w", encoding="utf-8", newline="") as fp:
        out = csv.DictWriter(fp, fieldnames=rows[0].keys())
        out.writeheader()
        out.writerows(rows)


def expected_pin(width):
    assert width > 0
    return 2 if width < 60 else 4 if width < 120 else 8


async def boot(host, *, balanced=True, timeout=65536, sparse=False):
    name = "responder_sparse.asm" if sparse else "responder.asm"
    text = (ROOT / "programs" / name).read_text(encoding="utf-8")
    text = text.replace("TMO 65536", f"TMO {timeout}")
    if not balanced:
        text = text.replace("BGEW 120 align_long", "BGEW 120 long")
    words = assemble(text)
    assert len(words) == 16 + int(sparse) and words[0] == 0x480000 + timeout - 1
    host.dut.uio_in.value = 0
    await host.program(words)
    await host.run()
    assert await host.tick() == BUSY  # TMO
    assert await host.tick() == BUSY  # SETIO
    assert host.pins() == (0, MASK)


async def observe(host, count, drive=None):
    """Each index identifies one rising clock. Sample settled outputs half a clock later."""
    dut = host.dut
    held = int(dut.ui_in.value)
    frames = []
    for cycle in range(count):
        if drive is not None and cycle in drive:
            dut.uio_in.value = drive[cycle]
        status = await host.tick()
        val, oe = host.pins()
        assert status == BUSY and oe == MASK, (cycle, status, val, oe)
        assert int(dut.ui_in.value) == held and int(dut.uo_out.value) >> 7 == held >> 7
        if val:
            assert val in PINS, (cycle, val)
            if frames and frames[-1][0] + frames[-1][2] == cycle:
                assert val == frames[-1][1], (cycle, frames[-1], val)
                frames[-1][2] += 1
            else:
                frames.append([cycle, val, 1])
    return frames


async def drive_pulses(host, widths, gaps):
    """All edges are scheduled in advance. There is no feedback from the DUT."""
    assert len(gaps) == len(widths) - 1
    changes, falls = {}, []
    rise = 3
    for i, width in enumerate(widths):
        fall = rise + width
        changes[rise], changes[fall] = 1, 0
        falls.append(fall)
        if i < len(gaps):
            rise = fall + gaps[i]
    frames = await observe(host, falls[-1] + 15, changes)
    return falls, frames


async def elapsed(host):
    # Pages 4..9 are live. No input changes during these diagnostic reads.
    value = await host.read(4, 6)
    assert await host.send(STATUS) == BUSY
    return value


@cocotb.test()
async def responder_width(dut):
    """5A. Check the actual 24-bit measured width separately from the no-host trial."""
    h = await setup(dut)
    await boot(h)
    widths = [1, 2, 59, 60, 61, 119, 120, 121, 255, 256, 257]
    if FULL:
        widths = list(range(1, 258)) + [511, 512, 1023, 1024, 4095, 4096, 8191,
                                       8192, 65535, 65536]
    rows = []
    for w in widths:
        (f,), frames = await drive_pulses(h, [w], [])
        assert frames == [[f + 5, expected_pin(w), 4]], (w, frames)
        got = await elapsed(h)
        assert got == w, (w, got)
        rows.append(dict(input_cycles=w, elapsed=got, error=got-w,
                         response=PINS[frames[0][1]], latency=frames[0][0]-f))
    save("width.csv", rows)


@cocotb.test()
async def responder_stream(dut):
    """5B/5C. Replay identical input streams with and without one alignment slot."""
    h = await setup(dut)
    rng = random.Random(0x5EED)
    widths = [1, 59, 60, 119, 120, 121, 58, 180, 61, 2]
    widths += [rng.randint(1, 180) for _ in range((512 if FULL else 32)-len(widths))]
    gaps = [rng.randint(9, 16) for _ in widths[1:]]
    rows = []
    for balanced in (False, True):
        await boot(h, balanced=balanced)
        # Exactly one START per image. No READ, polling requests or reload in this window.
        first_edge_ps = int(get_sim_time("ps")) + PERIOD//2
        falls, frames = await drive_pulses(h, widths, gaps)
        assert len(frames) == len(widths), (len(frames), len(widths))
        transitions = set()
        for i, (w, f, (start, pin, duration)) in enumerate(zip(widths, falls, frames)):
            if i:
                transitions.add((frames[i-1][1], pin))
            assert pin == expected_pin(w) and duration == 4, (i, w, frames[i])
            assert start-f == (4 if not balanced and w >= 120 else 5), (i, w, f, start)
            rows.append(dict(schedule="balanced" if balanced else "direct", event=i+1,
                             width=w, gap_before=gaps[i-1] if i else "", fall=f,
                             first_high=start, latency=start-f, response=PINS[pin],
                             mask=pin, high_cycles=duration,
                             fall_sample_ps=first_edge_ps+f*PERIOD,
                             response_edge_ps=first_edge_ps+start*PERIOD))
        assert transitions == set(product(PINS, repeat=2))
    save("stream.csv", rows)


@cocotb.test()
async def responder_rearm(dut):
    """Two closely spaced pulses followed by an independent recovery pulse."""
    h = await setup(dut)
    await boot(h)
    rows = []
    gaps = range(1, 13) if FULL else (8, 9, 10)
    for a, b, gap in product((1, 60, 120), (1, 60, 120), gaps):
        falls, frames = await drive_pulses(h, [a, b, 61], [gap, 16])
        expected = [[f+5, expected_pin(w), 4] for i, (w, f) in
                    enumerate(zip((a, b, 61), falls)) if i != 1 or gap >= 9]
        assert frames == expected, (a, b, gap, falls, frames)
        rows.append(dict(first=a, second=b, low_gap=gap, second_seen=int(len(frames)==3),
                         recovery=PINS[frames[-1][1]], responses=len(frames)))
    save("rearm.csv", rows)


async def timed_input(dut, phase, width_ps):
    await Timer(phase, unit="ps")
    dut.uio_in.value = 1
    start = int(get_sim_time("ps"))
    await Timer(width_ps, unit="ps")
    dut.uio_in.value = 0
    return start, int(get_sim_time("ps"))


@cocotb.test()
async def responder_phase(dut):
    """5D. Sampled-width oracle uses input times only. Avoid exact clock coincidences."""
    h = await setup(dut)
    await boot(h)
    bins = 16 if FULL else 4
    rows = []
    previous = 0
    for q, i in product((2, 239, 240, 241, 479, 480, 481), range(bins)):
        phase = (2*i+1)*PERIOD // (2*bins)
        ps = (q*PERIOD+2)//4
        assert phase % PERIOD and (phase+ps) % PERIOD
        await RisingEdge(dut.clk)
        anchor = int(get_sim_time("ps"))
        driver = cocotb.start_soon(timed_input(dut, phase, ps))
        # Index zero is the anchor edge. Observe for a complete response plus re-arm.
        frames = await observe(h, q//4 + 18)
        start, stop = await driver
        assert start-anchor == phase and stop-start == ps
        assert int(get_sim_time("ps"))-anchor == (q//4+17)*PERIOD + PERIOD//2
        r = (start-anchor+PERIOD-1)//PERIOD
        f = (stop-anchor+PERIOD-1)//PERIOD
        sampled = f-r
        actual = await elapsed(h)
        latency_ps = ""
        if sampled:
            assert frames == [[f+5, expected_pin(sampled), 4]], (phase, ps, f, frames)
            assert actual == sampled, (ps, phase, actual, sampled)
            previous = actual
            latency_ps = anchor + frames[0][0]*PERIOD - stop
            assert 5*PERIOD < latency_ps < 6*PERIOD
        else:
            assert not frames and actual == previous, (phase, ps, frames, actual)
        rows.append(dict(requested_cycles=q/4, phase_ps=phase, width_ps=ps,
                         rise_ps=start, fall_ps=stop,
                         sampled=sampled, elapsed=actual if sampled else "",
                         response=PINS[frames[0][1]] if frames else "none",
                         sampled_latency=frames[0][0]-f if frames else "",
                         async_latency_ps=latency_ps))
    save("phase.csv", rows)


@cocotb.test()
async def responder_timeout(dut):
    """Check the last allowed sample, missing edges, safe state and explicit recovery."""
    h = await setup(dut)
    rows = []
    for limit in ((16, 65536) if FULL else (16,)):
        await boot(h, timeout=limit)
        # RISE must be recognized on the last permitted arm sample.
        # FALL is recognized on the last permitted width sample.
        r = limit-1-2
        f = r+limit
        reply = await observe(h, f+12, {r: 1, f: 0})
        assert reply == [[f+5, expected_pin(limit), 4]]
        rows.append(dict(tmo=limit, stimulus="last_sample", status=BUSY,
                         pc="", oe=h.pins()[1], outcome="response"))
        for stuck, pc in ((False, 2), (True, 3)):
            await boot(h, timeout=limit)
            if stuck:
                dut.uio_in.value = 1
                assert not await observe(h, 3)  # includes RISE recognition
            assert not await observe(h, limit-1)
            assert await h.tick() == 4 and h.pins()[1] == 0
            dut.uio_in.value = 0
            for _ in range(5):
                assert await h.tick() == 4 and h.pins()[1] == 0
            assert await h.send(READ, 1) == pc
            rows.append(dict(tmo=limit, stimulus="missing_fall" if stuck else "idle",
                             status=4, pc=pc, oe=h.pins()[1], outcome="latched_fault"))
            await boot(h)  # explicit CLEAR, LOAD, START
            (f,), frames = await drive_pulses(h, [60], [])
            assert frames == [[f+5, 4, 4]]
            rows[-1]["outcome"] = "latched_fault_then_host_recovery"
    save("timeout.csv", rows)


@cocotb.test()
async def responder_sparse(dut):
    """Idle in a level branch for longer than the WAIT budget. Minimum high time is 2T."""
    h = await setup(dut)
    limit = 65536 if FULL else 256
    await boot(h, sparse=True, timeout=limit)
    widths = [2, 59, 60, 61, 119, 120, 121, 255]
    gaps = [9, 10, limit + 1, 9, 9, 12, 9]
    idle = 2*limit + 1
    assert not await observe(h, idle)
    falls, frames = await drive_pulses(h, widths, gaps)
    assert frames == [[f+5, expected_pin(w), 4] for w, f in zip(widths, falls)]
    rows = []
    for i, (w, f, (start, pin, duration)) in enumerate(zip(widths, falls, frames)):
        rows.append(dict(trial="no_host", width=w, gap_before=gaps[i-1] if i else idle+3,
                         raw_elapsed="", corrected="", latency=start-f, response=PINS[pin]))
    # Diagnostic readbacks, after the autonomous sequence.
    for w in widths:
        (f,), frames = await drive_pulses(h, [w], [])
        assert frames == [[f+5, expected_pin(w), 4]]
        raw = await elapsed(h)
        assert raw+1 == w, (w, raw)
        rows.append(dict(trial="readback", width=w, gap_before="", raw_elapsed=raw,
                         corrected=raw+1, latency=frames[0][0]-f, response=PINS[frames[0][1]]))
    # Negative control. An isolated one-sample high cannot start this profile's timer.
    await boot(h, sparse=True, timeout=16)
    assert not await observe(h, 3, {0: 1, 1: 0})
    assert not await observe(h, 15)
    assert await h.tick() == 4 and h.pins()[1] == 0
    assert await h.send(READ, 1) == 3
    save("sparse.csv", rows)
