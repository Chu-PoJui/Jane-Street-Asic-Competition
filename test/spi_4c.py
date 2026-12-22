# SPDX-License-Identifier: Apache-2.0
"""PinSeq24 SPI fault campaign. Stimulus, passive checker and scoring are separate."""
import csv
import os
from pathlib import Path
import random

import cocotb
from cocotb.utils import get_sim_time
from test import BUSY, DONE, READ, STATUS, preload, setup
from asm24 import assemble
from fifo_host import FifoHost
from imem128 import load_extended
from spi24 import generate

H = int(os.environ["PINSEQ_HALF"])
LENGTHS = range(1, 9)
SHIFTS = ("sample_early", "sample_late")
EXTERNAL = ("miso_bit_flip", "miso_stuck_0", "miso_stuck_1")
TIMING = ("cs_setup_short", "cs_hold_short", "sck_short", "sck_long", "boundary_gap")
FRAMING = ("seven_clocks", "nine_clocks")
IMAGES = ("clean", *TIMING, *FRAMING, "mosi_lsb", *SHIFTS)


def adjust(line, delta):
    prefix, count = line.rsplit(" ", 1)
    return f"{prefix} {int(count) + delta}"


def program(fault):
    """Generate actual assembler inputs. No forced internal nets or RTL edits."""
    lines = generate(H).splitlines()
    extra = []
    mode = None
    for i, raw in enumerate(lines):
        line = raw.strip()
        if line.startswith("mode"):
            mode = int(line[4])
        if mode is None:
            continue
        if fault == "cs_setup_short" and line.startswith("PIN 3 0 "):
            lines[i] = adjust(raw, -1)
        elif fault == "cs_hold_short" and line.startswith("DELAY "):
            lines[i] = adjust(raw, -1)
        elif fault in ("sck_short", "sck_long"):
            # The active half ends after SHIN for CPHA 0 and SHOUT for CPHA 1.
            if line.startswith("SHOUT " if mode % 2 else "SHIN "):
                lines[i] = adjust(raw, -1 if fault == "sck_short" else 1)
        elif fault == "boundary_gap" and line == f"BR TXNE byte{mode}":
            lines[i] = f"    BR TXNE gap{mode}"
            extra.append(f"gap{mode}: BR AL byte{mode}")
        elif fault in FRAMING and line == "COUNT 7":
            lines[i] = adjust(raw, -1 if fault == "seven_clocks" else 1)
        elif fault == "mosi_lsb" and line.startswith("SHOUT "):
            lines[i] = raw.replace("MSB", "LSB")
        elif fault in SHIFTS and line.startswith("SHIN "):
            assert lines[i-1].strip().startswith("PIN 0 ") and lines[i-1].endswith(" 2")
            delta = -1 if fault == "sample_early" else 1
            lines[i-1] = adjust(lines[i-1], delta)
            lines[i] = adjust(raw, -delta)
    source = f"# 4C simulation image: {fault}, H={H}\n" + "\n".join(lines + extra) + "\n"
    words = assemble(source, extended=True)
    nominal = assemble(generate(H), extended=True)
    assert len(nominal) == 79 and len(words) == (83 if fault == "boundary_gap" else 79)
    edits = sum(a != b for a, b in zip(words, nominal))
    assert edits == (0 if fault == "clean" else 16 if fault in SHIFTS else
                     8 if fault in ("sck_short", "sck_long", "mosi_lsb") else 4)
    return source, words


def payload(mode, n):
    # Non-palindromic TX prefix exposes a bit-order reversal even for one byte.
    rng = random.Random(0x4C00 + mode * 16 + n)
    return b"\x96" + rng.randbytes(n-1), b"\x3c" + rng.randbytes(n-1)


def bit(data, k):
    return (data[k // 8] >> (7 - k % 8)) & 1 if 0 <= k < len(data) * 8 else 0


def target_data(response, fault):
    if fault == "miso_bit_flip":
        return bytes([response[0] ^ 1]) + response[1:]
    if fault == "miso_stuck_0":
        return bytes(len(response))
    if fault == "miso_stuck_1":
        return bytes([255]) * len(response)
    return response


async def drive(host, mode, tx, wire, probe):
    """Model a target. Stable bits advance on the SCK launch edges actually seen."""
    idle, phase = divmod(mode, 2)
    host.dut.uio_in.value = mode << 6
    q = await preload(host, tx)
    assert await q.rx_level() == 0
    await host.run()
    pins = bytearray()
    last = idle
    k = 0
    miso = 0
    for cycle in range(32 + (18 * len(tx) + 2) * (H + 1)):
        status = await host.tick()
        if status not in (BUSY, DONE):
            raise AssertionError(f"unexpected core status {status:#x} at tick {cycle}")
        if cycle < 3:
            assert status == BUSY
            continue
        value, oe = host.pins()
        assert oe == 0x0B, ("unexpected direction", cycle, oe)
        pins.append(value & 0x0B)
        if status == DONE:
            break
        sck = value & 1
        selected = not (value & 8)
        if selected:
            if probe:
                # Applied on falling clk for the next rising clk. Only for
                # undistorted SCK and CS. Correct for exactly one core cycle.
                t = cycle - 11 + 1
                j = max(0, min(len(wire)*8-1, (t - phase*H) // (2*H)))
                miso = bit(wire, j) ^ int(t != (2*j + 1 + phase)*H)
            else:
                if last != sck and (sck ^ idle) == (1 - phase):
                    k += 1
                if len(pins) > 1 and pins[-2] & 8 and phase == 0:
                    miso = bit(wire, 0)
                elif last != sck and (sck ^ idle) == phase:
                    miso = bit(wire, k)
        host.dut.uio_in.value = (mode << 6) | (miso << 2)
        last = sck
    else:
        raise AssertionError("timeout is a test failure, never a detection")
    assert await host.send(STATUS) == DONE
    assert await host.send(READ, 1) == (24, 42, 60, 78)[mode]
    assert await q.tx_level() == 0 and await q.rx_level() == len(tx)
    rx = bytes([await q.try_get() for _ in tx])
    assert await q.rx_level() == 0
    return pins, rx, status


def monitor(mode, tx, reference, pins, rx):
    """No fault name, mutation delta, expected alarm or target type as input."""
    active = [i for i, p in enumerate(pins) if not (p & 8)]
    assert active and active[0] == 8 and active[-1] == len(pins)-3
    start, stop = active[0], active[-1]+1
    assert len(active) == stop-start
    idle = int(mode >= 2)
    assert all(p & 1 == idle for p in pins[:start] + pins[stop:])
    edges = [i for i in active if (pins[i-1] ^ pins[i]) & 1]
    assert len(edges) >= 2 and pins[edges[-1]] & 1 == idle
    samples = [i for i in edges if pins[i] & 1 == int(mode in (0, 3))]
    periods = [b-a for a, b in zip(edges, edges[1:])]
    boundary = periods[15::16] if len(edges) == 16*len(tx) else []
    setup, hold = edges[0] - start, stop - edges[-1]
    max_err = max(abs(t - H) for t in periods)
    boundary_err = max((abs(t - H) for t in boundary), default=None)
    flags = []
    if setup != H:
        flags.append("CS_SETUP")
    if hold != H:
        flags.append("CS_HOLD")
    if len(samples) != 8 * len(tx) or len(edges) != 16 * len(tx):
        flags.append("CLOCK_COUNT")
    if boundary_err:
        flags.append("BYTE_GAP")
    if max_err:
        flags.append("HALF_PERIOD")
    if stop - start != (16*len(tx)+1) * H:
        flags.append("CS_LENGTH")
    # Incomplete or overlong words are classified as CLOCK_COUNT. For a
    # comparison with equal-sized sequences only, use MOSI samples plus RX.
    if len(samples) == 8 * len(tx) and any(
            (pins[i] >> 1) & 1 != bit(tx, j) for j, i in enumerate(samples)):
        flags.append("MOSI")
    if rx != reference:
        flags.append("RX")
    return dict(edges=len(edges), cs_setup=setup, cs_hold=hold, cs_low=stop-start,
                max_half_error=max_err, max_boundary_error=boundary_err,
                alarms="|".join(flags) or "NONE", detected=int(bool(flags)))


def validate(row, tx, reference, rx, wire):
    """Validate specific physical signatures after scoring, without granting hits."""
    h, n = H, len(tx)
    f, probe = row["fault"], row["target"] == "probe"
    edge_bytes = {"seven_clocks": 14, "nine_clocks": 18}.get(f, 16)
    expect = (edge_bytes*n + 1)*h
    if f in ("cs_setup_short", "cs_hold_short"):
        expect -= 1
    if f in ("sck_short", "sck_long"):
        expect += (1 if f == "sck_long" else -1)*8*n
    if f == "boundary_gap":
        expect += n-1
    assert row["edges"] == edge_bytes*n and row["cs_low"] == expect, row
    assert row["cs_setup"] == h - int(f == "cs_setup_short"), row
    assert row["cs_hold"] == h - int(f == "cs_hold_short"), row
    assert row["max_half_error"] == int(f in ("sck_short", "sck_long", "boundary_gap")), row
    if n > 1 and f not in FRAMING:
        assert row["max_boundary_error"] == int(f == "boundary_gap"), row
    if f not in FRAMING:
        expected_rx = bytes(b ^ 255 for b in wire) if probe and f in SHIFTS else wire
        assert rx == expected_rx, row
    specific = {"cs_setup_short":"CS_SETUP", "cs_hold_short":"CS_HOLD",
                "sck_short":"HALF_PERIOD", "sck_long":"HALF_PERIOD",
                "boundary_gap":"BYTE_GAP", "seven_clocks":"CLOCK_COUNT",
                "nine_clocks":"CLOCK_COUNT", "mosi_lsb":"MOSI"}
    alarm = ("NONE" if f == "clean" or (f in SHIFTS and not probe)
             else specific.get(f, "RX"))
    assert alarm in row["alarms"].split("|"), row
    if f in SHIFTS and probe:
        assert rx != reference and row["alarms"] == "RX"


def save(name, rows):
    with Path(name).open("w", encoding="utf-8", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)


async def wait_for_stop(host, bound):
    for _ in range(bound):
        status = await host.tick()
        if status != BUSY:
            return status
    raise AssertionError("FIFO fault did not terminate")


async def fifo_case(host, words, mode, full):
    """Separate hardware checks on the unmodified program, including recovery."""
    await load_extended(host.send, words)
    q = FifoHost(host.send)
    if full:
        host.dut.uio_in.value = (mode << 6) | 4
        await preload(host, bytes([0x96])*8)
        await host.run()
        assert await wait_for_stop(host, 129*H + 32) == DONE
        assert await q.rx_level() == 8
        assert await q.try_put(0x42)
    host.dut.uio_in.value = mode << 6
    assert await q.tx_level() == int(full)
    await host.run()
    status = await wait_for_stop(host, 17*H + 32)
    pc = await host.send(READ, 1)
    oe = host.pins()[1]
    assert status == (10 if full else 9) and oe == 0
    assert await host.send(STATUS) == status
    assert pc == (20 if full else 9) + 18*mode
    assert await q.tx_level() == 0
    level = await q.rx_level()
    assert level == (8 if full else 0)
    assert [await q.try_get() for _ in range(level)] == [255] * level
    assert await q.try_get() is None
    await load_extended(host.send, words)
    tx, peer = payload(mode, 1)
    pins, rx, _ = await drive(host, mode, tx, peer, False)
    assert monitor(mode, tx, peer, pins, rx)["detected"] == 0
    return dict(H=H, mode=mode, fault="RX_FULL" if full else "TX_EMPTY",
                status_code=status, pc=pc, oe=oe, rx_entries_retained=level,
                recovery="PASS")


@cocotb.test()
async def spi_fault_campaign(dut):
    host = await setup(dut)
    images = {f: program(f) for f in IMAGES}
    Path("images").mkdir(exist_ok=True)
    for name, (src, _) in images.items():
        Path("images", name + ".asm").write_text(src, encoding="utf-8")
    results, baseline = [], {}
    for name, (_, words) in images.items():
        await load_extended(host.send, words)
        trials = [(name, False)]
        if name in SHIFTS or name == "clean":
            trials.append((name, True))
        if name == "clean":
            trials.extend((f, False) for f in EXTERNAL)
        for fault, probe in trials:
            for mode in range(4):
                for n in LENGTHS:
                    if fault == "boundary_gap" and n == 1:
                        continue  # no internal byte boundary to perturb
                    tx, reference = payload(mode, n)
                    wire = target_data(reference, fault)
                    start_ps = int(get_sim_time(unit="ps"))
                    pins, rx, status = await drive(host, mode, tx, wire, probe)
                    end_ps = int(get_sim_time(unit="ps"))
                    observed = monitor(mode, tx, reference, pins, rx)
                    key = (mode, n)
                    if fault == "clean" and not probe:
                        baseline[key] = pins
                    if fault in SHIFTS + EXTERNAL or probe:
                        assert pins == baseline[key], (fault, mode, n, "unexpected output change")
                    row = dict(H=H, mode=mode, bytes=n, fault=fault,
                               target="probe" if probe else "stable",
                               core_status=f"0x{status:02X}", **observed,
                               tx="0x"+tx.hex(), expected_rx="0x"+reference.hex(),
                               rx="0x"+rx.hex(), start_ps=start_ps, end_ps=end_ps)
                    validate(row, tx, reference, rx, wire)
                    results.append(row)
        dut._log.info("H=%s image=%s trials so far=%s", H, name, len(results))
    save("trials.csv", results)
    hardware = [await fifo_case(host, images["clean"][1], mode, full)
                for mode in range(4) for full in (False, True)]
    save("fifo.csv", hardware)
