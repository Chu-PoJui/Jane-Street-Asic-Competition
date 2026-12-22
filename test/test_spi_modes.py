# SPDX-License-Identifier: Apache-2.0
"""Pin-level SPI checks shared by Icarus RTL and Tiny Tapeout gate simulation."""

import csv
import random

import cocotb

from test import BUSY, DONE, READ, ROOT, STATUS, preload, setup
from asm24 import assemble
from imem128 import load_extended
from spi24 import generate


def image():
    source = (ROOT / "programs/spi_modes.asm").read_text(encoding="utf-8")
    assert source == generate(), "regenerate programs/spi_modes.asm with tools/spi24.py"
    words = assemble(source, extended=True)
    assert len(words) == 79
    return words


def bit(payload, index):
    return (payload[index // 8] >> (7 - index % 8)) & 1


async def frame(host, mode, tx, response, half=8, probe=False, offset=0, trace=None):
    """Drive a target and check every visible cycle. Cycle 0 is CS_n falling."""
    assert 1 <= len(tx) == len(response) <= 8
    assert probe or offset == 0
    idle = int(mode in (2, 3))
    phase = int(mode in (1, 3))
    sample_rising = mode in (0, 3)
    nbits = 8 * len(tx)
    release = (2 * nbits + 1) * half
    launch = half + 1 if phase else 5
    before = host.pins()
    assert before == (0, 0) or (before[1] == 0x0B and before[0] & 8)
    host.dut.uio_in.value = mode << 6
    q = await preload(host, tx)
    assert await q.rx_level() == 0
    assert host.pins() == before
    await host.run()
    assert host.pins() == before

    previous = idle
    edges, samples = [], []
    for s in range(-11, release + 2):
        status = await host.tick()
        context = (mode, half, len(tx), s)
        assert status == (DONE if s == release + 1 else BUSY), (context, status)
        if s < -8:  # three selector branches retain the previous output values
            assert host.pins() == before, context
            continue

        out, oe = host.pins()
        sck, mosi, cs = out & 1, (out >> 1) & 1, (out >> 3) & 1
        miso = (int(host.dut.uio_in.value) >> 2) & 1
        selected = 0 <= s < release
        assert oe == 0x0B and cs == int(not selected), (context, out, oe)
        expected_sck = idle ^ ((s // half) & 1) if selected else idle
        assert sck == expected_sck, (context, sck, expected_sck)
        i = min(nbits - 1, (s - launch) // (2 * half))
        expected_mosi = 0 if i < 0 else bit(tx, i)
        assert mosi == expected_mosi, (context, mosi, expected_mosi)
        edge = sck != previous
        sample = edge and sck == int(sample_rising)
        if edge:
            assert selected, context
            edges.append(s)
        if sample:
            k = len(samples)
            assert mosi == bit(tx, k) and miso == bit(response, k), (context, k)
            samples.append(s)
        if trace is not None:
            trace.append((mode, s, cs, sck, mosi, miso, int(sample)))

        # Drive on the falling system clock, before the next active system edge.
        # A normal target pre-drives bit 7 for CPHA=0 and shifts on launch edges.
        if probe:
            # Only one system clock per bit has the correct MISO level. Both
            # neighbours have the complement, even with alternating payloads.
            k = min(nbits - 1, max(0, (s + 1 - phase * half) // (2 * half)))
            valid = s + 1 == (2 * k + 1 + phase) * half
            miso = bit(response, k) ^ int(not valid)
        elif (s == 0 and not phase) or (edge and not sample):
            if len(samples) < nbits:
                miso = bit(response, len(samples))
        host.dut.uio_in.value = (mode << 6) | (miso << 2)
        previous = sck

    assert edges == list(range(half, release, half))
    assert samples == [(2 * k + 1 + phase) * half for k in range(nbits)]
    assert await host.send(STATUS) == DONE
    pc = await host.send(READ, 1)
    assert pc == (24, 42, 60, 78)[mode]
    assert await q.tx_level() == 0 and await q.rx_level() == len(tx)
    rx = bytes([await q.try_get() for _ in tx])
    expected = bytes(b ^ 0xFF for b in response) if offset else response
    assert rx == expected, (mode, offset, rx.hex(), expected.hex())
    assert await q.rx_level() == 0 and await q.try_get() is None
    intervals = [b - a for a, b in zip(edges, edges[1:])]
    return (mode, len(tx), tx.hex(), rx.hex(), pc, len(edges), len(samples),
            min(intervals), max(intervals), edges[0], release - edges[-1], release)


@cocotb.test()
async def spi_one_load_all_transitions(dut):
    host = await setup(dut)
    await load_extended(host.send, image())
    # Each cyclic pair occurs once per 16 entries, including self-transitions.
    modes = [int(c) for c in "0123002031133221" * 2]
    rng = random.Random(0x24A5)
    seen = [0] * 4
    results, trace = [], []
    for index, mode in enumerate(modes):
        seen[mode] += 1
        n = seen[mode]
        if n == 1:
            tx, response = b"\xa5", b"\x3c"
        elif n == 8:
            tx = bytes.fromhex("00 ff 55 aa 80 01 a5 5a")
            response = bytes.fromhex("ff 00 aa 55 01 80 3c c3")
        else:
            tx, response = rng.randbytes(n), rng.randbytes(n)
        row = await frame(host, mode, tx, response, trace=trace if n == 1 else None)
        results.append((index + 1, modes[index - 1] if index else "", *row))

    assert set(zip(modes, modes[1:])) == {(a, b) for a in range(4) for b in range(4)}
    assert seen == [8] * 4
    output = ROOT / "test/output"
    output.mkdir(exist_ok=True)
    for name, labels, rows in (
        ("spi_modes", "frame previous_mode mode bytes tx_hex rx_hex halt_pc edges samples "
                      "min_half max_half cs_setup cs_hold cs_low", results),
        ("spi_trace", "mode cycle cs_n sck mosi miso sample", trace),
    ):
        with (output / (name + ".csv")).open("w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(labels.split())
            writer.writerows(rows)
    dut._log.info("SPI PASS | 1 load | 32 frames | 16/16 transitions | 32/32 mode-length pairs")


@cocotb.test()
async def spi_second_clock_rate(dut):
    host = await setup(dut)
    words = assemble(generate(12), extended=True)
    await load_extended(host.send, words)
    for mode in (3, 2, 1, 0):
        await frame(host, mode, b"\x9f\x00\x00", b"\x00\xef\x40", half=12)
    dut._log.info("SPI PASS | H=12 | all modes | SCK = clk / 24")


@cocotb.test()
async def spi_sample_cycle_probe(dut):
    host = await setup(dut)
    for delta in (0, -1, 1):
        # Negative controls only in memory. Shift SHIN one cycle early/late,
        # compensating the preceding PIN so all external outputs stay identical.
        words = image()
        positions = [i for i, word in enumerate(words) if word >> 19 == 7]  # SHIN
        assert len(positions) == 8
        for i in positions:
            assert words[i - 1] >> 19 == 1 and (words[i - 1] & 0xFFF) == 1
            assert (words[i] & 0xFFF) >= 1
            words[i - 1] += delta
            words[i] -= delta
        await load_extended(host.send, words)
        for mode in range(4):
            await frame(host, mode, b"\x96\x01", b"\x3c\xa5", probe=True, offset=delta)
    dut._log.info("SPI PASS | nominal sampling correct | all 8 early/late controls detected")
