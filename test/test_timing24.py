# SPDX-License-Identifier: Apache-2.0
"""Experiment 6. Compare encoded path costs with externally observed PinSeq24 pins."""
import os
from pathlib import Path
import random

import cocotb
from cocotb.utils import get_sim_time
from test import BUSY, DONE, TX_LO, TX_HI, setup
import test_spi_modes as spi
from test_responder import drive_pulses, expected_pin, PERIOD, PINS
from check_timing24 import program, save, run as static_checks
from asm24 import assemble
from imem128 import load_extended
from paths24 import analyze
from spi24 import generate
from timing24 import compile_text

FULL = os.getenv("PINSEQ6_FULL") == "1"
OUT = Path("output/timing24")


@cocotb.test()
async def timing_responder(dut):
    """Same input sequence for the direct, shortest balanced and explicit deadlines."""
    static_checks()
    h = await setup(dut)
    source = program("responder.tasm")
    rng = random.Random(0x5EED)
    widths = [1, 59, 60, 119, 120, 121, 58, 180, 61, 2]
    widths.extend(rng.randint(1, 180) for _ in range((512 if FULL else 32)-len(widths)))
    gaps = [rng.randint(12, 20) for _ in widths[1:]]
    rows = []
    plans = ["direct", "auto", "4", "6"] if FULL else ["direct", "auto", "6"]
    for plan in plans:
        directive = ".report @fall" if plan == "direct" else f".balance @fall {plan}"
        img = compile_text(source.replace(".balance @fall auto", directive))
        if plan == "auto":
            assert img.words == assemble(program("responder.asm"))
        await h.program(img.words)
        await h.run()
        assert await h.tick() == BUSY
        assert await h.tick() == BUSY
        base_ps = int(get_sim_time("ps")) + PERIOD//2
        falls, frames = await drive_pulses(h, widths, gaps)
        assert len(frames) == len(widths)
        for index, (w, f, (t, pin, length)) in enumerate(zip(widths, falls, frames), 1):
            assert pin == expected_pin(w) and length == 4
            target = PINS[pin]
            lo, hi = img.report[0]["cycles"][target]
            # @fall is the matched event. First input sample precedes that by two clocks.
            expected = (2 if w >= 120 else 3) if plan == "direct" else (3 if plan == "auto" else int(plan))
            assert lo == hi == expected and t-f == expected+2, (plan, w, lo, hi, t-f)
            rows.append(dict(schedule=plan, event=index, width=w, response=target,
                             words=len(img.words), match_to_out=lo, predicted=lo+2,
                             measured=t-f, error=t-f-(lo+2), high=length,
                             sample_ps=base_ps+f*PERIOD, output_ps=base_ps+t*PERIOD))
    save(OUT/"branches.csv", rows)


async def uart_frame(h, image, payload, ticks, data_period):
    """Record the real transition positions. 0x55 toggles at every bit boundary."""
    await h.program(image.words)
    await h.send(TX_LO, payload & 15)
    await h.send(TX_HI, payload >> 4)
    await h.run()
    base_ps = int(get_sim_time("ps")) + PERIOD//2
    expected = [(1, ticks+1), (0, ticks)]
    expected += [((payload >> i) & 1, data_period) for i in range(8)]
    expected.append((1, ticks))
    changes, prev, cycle = [], 1, 0
    for level, duration in expected:
        for _ in range(duration):
            assert await h.tick() == BUSY
            value, oe = h.pins()
            assert (value, oe) == (level, 1), (payload, cycle, value, level)
            if value != prev:
                changes.append(cycle)
            prev = value
            cycle += 1
    assert await h.tick() == DONE and h.pins() == (1, 1)
    return changes, cycle, base_ps


@cocotb.test()
async def timing_uart(dut):
    """Include the LOOP exit and the stop bit. Compare a naive 521+1 control."""
    h = await setup(dut)
    rates = (9600, 57600, 115200, 230400, 460800, 921600, 1000000, 3000000) if FULL else (115200, 1000000)
    rows = []
    for baud in rates:
        src = program("uart_tx.tasm").replace("115200baud", f"{baud}baud")
        ticks = round(60_000_000 / baud)
        for naive in ((False, True) if baud == 115200 else (False,)):
            if naive:
                src = src.replace(".period data 115200baud data stop", ".report data data stop")
                src = src.replace("SHOUT 0 LSB AUTO", "SHOUT 0 LSB 521")
            img = compile_text(src)
            if not naive and baud == 115200:
                assert img.words == assemble(program("uart_tx.asm"))
            beat = ticks + int(naive)
            assert img.report[2]["cycles"] == {"data": (beat, beat), "stop": (beat, beat)}
            transitions, done, base_ps = await uart_frame(h, img, 0x55, ticks, beat)
            assert len(transitions) == 10 and done-transitions[-1] == ticks
            assert img.report[-1]["cycles"]["done"] == (done-ticks, done-ticks)
            periods = [b-a for a, b in zip(transitions, transitions[1:])]
            assert periods == [ticks] + [beat]*8
            slip = transitions[-1] - transitions[0] - 9*ticks
            assert slip == 8*int(naive)
            rows.append(dict(schedule="naive" if naive else "auto", baud=baud, words=len(img.words),
                             target=ticks, predicted=img.report[2]["cycles"]["data"][0],
                             measured=periods[1], stop_slip=slip, prediction_error=periods[1]-beat,
                             start_ps=base_ps+transitions[0]*PERIOD, stop_ps=base_ps+transitions[-1]*PERIOD,
                             edges_from_start=" ".join(str(t-transitions[0]) for t in transitions),
                             actual_data_baud=round(60_000_000/beat, 6),
                             baud_error_pct=round(100*(60_000_000/(beat*baud)-1), 7)))
            if FULL and not naive:
                await uart_frame(h, img, 0x96, ticks, beat)
    save(OUT/"uart.csv", rows)


def spi_segments(words, mode):
    """Find GPIO edge instructions in the existing SPI binary. No H in this analysis."""
    entry = [i for i, word in enumerate(words) if word >> 19 == 5][mode]
    halt = next(i for i in range(entry, len(words)) if words[i] >> 19 == 0)
    pins = [i for i in range(entry, halt) if words[i] >> 19 == 1]
    assert [(words[p] >> 16) & 7 for p in pins] == [3, 0, 0, 0, 0, 3]
    # CS assert, normal lead/trail, final lead/trail, CS release.
    segments = {}
    for src, stops in enumerate(((1,), (2,), (1, 3), (4,), (1, 5))):
        routes = analyze(words, pins[src], [pins[s] for s in stops])
        for dst in stops:
            low, high = routes.ranges[pins[dst]]
            assert low == high
            segments[src, dst] = (pins[src], pins[dst], low)
    return segments


@cocotb.test()
async def timing_spi(dut):
    """Measure all seven inter-edge paths per mode, including an actual byte boundary."""
    h = await setup(dut)
    rows = []
    for half in ((8, 9, 10, 12, 15, 30) if FULL else (8,)):
        words = assemble(generate(half), extended=True)
        await load_extended(h.send, words)
        for mode in range(4):
            static = spi_segments(words, mode)
            trace = []
            await spi.frame(h, mode, b"\x96\x4b", b"\x5a\xa5", half, probe=True, trace=trace)
            # Extract CS/SCK edges from the sampled trace, independently of the PC graph.
            edges = [b[1] for a, b in zip(trace, trace[1:]) if a[2:4] != b[2:4]]
            order = [0] + ([1, 2]*7 + [3, 4])*2 + [5]
            assert len(edges) == len(order) == 34
            assert set(zip(order, order[1:])) == set(static)
            for i, key in enumerate(zip(order, order[1:])):
                src, dst, predicted = static[key]
                observed = edges[i+1] - edges[i]
                assert predicted == observed == half, (mode, key, src, dst, predicted, observed)
                rows.append(dict(half=half, mode=mode, interval=i, from_pc=src, to_pc=dst,
                                 cross_byte=int(key == (4, 1)), predicted=predicted,
                                 measured=observed, error=observed-predicted))
    save(OUT/"spi.csv", rows)


def branching_image(rng, extra):
    """Four input paths with distinct bounded loops and a shared timing target."""
    loops = [(rng.randint(1, 8), rng.randint(1, 13)) for _ in range(4)]
    # Path oracle from the construction alone. Three or two selector instructions,
    # COUNT, each iteration of (DELAY + LOOP), then one unconditional branch.
    cost = [3 - (k & 1) + 1 + n*(delay+1) + 1 for k, (n, delay) in enumerate(loops)]
    target = max(cost) + extra
    lines = [f".balance choose {target if extra else 'auto'} out0 out1 out2 out3",
             "SETIO 15 0 1", "choose: BR HI 7 right", "BR HI 6 path1", "BR AL path0",
             "right: BR HI 6 path3", "BR AL path2"]
    for k, (n, delay) in enumerate(loops):
        lines.extend([f"path{k}: COUNT {n}", f"loop{k}: DELAY {delay}",
                      f"LOOP loop{k}", f"BR AL out{k}"])
    for k in range(4):
        lines.extend([f"out{k}: OUTM 15 {1 << k} 3", "HALT RELEASE"])
    return compile_text("\n".join(lines)), loops, cost, target


@cocotb.test()
async def timing_generated(dut):
    """Evaluate every selector of every generated branching program in actual RTL."""
    h = await setup(dut)
    rng = random.Random(0x6A24)
    rows = []
    for case in range(64 if FULL else 4):
        extra = rng.randint(1, 9) if case % 2 else 0
        img, loops, cost, target = branching_image(rng, extra)
        await h.program(img.words)
        for selector in range(4):
            entry = f"out{selector}"
            result = img.report[0]
            assert result["before"][entry] == (cost[selector], cost[selector])
            assert result["padding"][entry] == target - cost[selector]
            predicted, upper = result["cycles"][entry]
            assert predicted == upper == target
            dut.uio_in.value = selector << 6
            await h.run()
            assert await h.tick() == BUSY and h.pins() == (0, 15)  # SETIO
            seen = []
            for cycle in range(target+3):
                assert await h.tick() == BUSY
                val, oe = h.pins()
                assert oe == 15 and val in (0, 1 << selector)
                if val:
                    seen.append(cycle)
            assert seen == list(range(target, target+3)), (case, selector, seen, target)
            assert await h.tick() == DONE and h.pins()[1] == 0
            rows.append(dict(program=case, selector=selector, count=loops[selector][0],
                             delay=loops[selector][1], unpadded=cost[selector], extra=extra,
                             padding=result["padding"][entry], predicted=predicted, measured=seen[0],
                             error=seen[0]-predicted))
    save(OUT/"generated.csv", rows)
