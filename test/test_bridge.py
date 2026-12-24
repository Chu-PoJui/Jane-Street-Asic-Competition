# SPDX-License-Identifier: Apache-2.0
"""Experiment 9. Independent pin-level UART source, SPI target and scoreboards."""
import csv
import os
from pathlib import Path

import cocotb
from test import BUSY, DONE, READ, ROOT, setup
from fifo_host import FifoHost
from timing24 import compile_text

FULL = os.getenv("PINSEQ9_FULL") == "1"
OUT = Path("output/bridge")
IMAGE = compile_text((ROOT / "programs/uart_spi_bridge.tasm").read_text())
OE, IDLE = 0x7A, 0x70
CLOCK, MOSI, TXD = 8, 2, 64


def save(name, rows):
    OUT.mkdir(parents=True, exist_ok=True)
    with (OUT / (name + ".csv")).open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)


def bit(n, i):
    return (n >> i) & 1


def decode(bits):
    assert len(bits) == 8
    return sum(b << i for i, b in enumerate(bits))


def serial(data, t, baud_ticks=60, bad=False):
    if t < 0:
        return 1
    slot = t // baud_ticks
    if slot == 0:
        return 0
    if slot <= 8:
        return bit(data, slot - 1)
    return int(slot != 9 or not bad)


def request(mode, data, reply, *, width=60, bad=False, delay=3, probe=None):
    return dict(mode=mode, data=data, reply=reply, width=width, bad=bad,
                delay=delay, probe=probe)


async def load(h):
    h.dut.uio_in.value = 1
    await h.program(IMAGE.words)


class Target:
    """MISO launches on CS0 or physical falling edges, never on an assumed PC."""
    def __init__(self, mode, reply, delay, probe):
        self.mode, self.reply, self.delay, self.probe = mode, reply, delay, probe
        self.prev = IDLE
        self.miso = 0
        self.pending = {}
        self.rises, self.falls, self.mosi = [], [], []
        self.select = self.release = None

    def drive(self, t):
        self.miso = self.pending.pop(t, self.miso)
        return self.miso

    def observe(self, t, port):
        selected = port & 48 != 48
        was = self.prev & 48 != 48
        rising = bool(port & CLOCK and not self.prev & CLOCK)
        falling = bool(not port & CLOCK and self.prev & CLOCK)
        if selected:
            assert port & 48 == (32 if self.mode == 0 else 16), ("wrong CS", t)
            if not was:
                assert self.select is None and t == 38
                assert bool(port & CLOCK) == (self.mode == 3)
                self.select = t
            if rising:
                self.rises.append(t)
                self.mosi.append(bit(port, 1))
            if falling:
                self.falls.append(t)
            if (falling or (not was and self.mode == 0)) and len(self.rises) < 8:
                i = len(self.rises)
                level = bit(self.reply, i)
                self.pending[t + self.delay] = level
                if self.probe and self.probe[0] == i:
                    # Intentionally violate setup/hold on exactly one transfer.
                    lead = 30 if falling else 62
                    self.pending[t + lead + self.probe[1]] = 1 - level
        elif was:
            assert t == 558 and self.release is None
            self.release = t
            self.miso = 0
        self.prev = port


async def quiet_tick(h, host):
    st = await h.tick()
    assert int(h.dut.ui_in.value) == host and int(h.dut.uo_out.value) >> 7 == host >> 7
    return st


async def arm(h, glitch=0, first=8):
    h.dut.uio_in.value = 1
    await h.run()
    held = int(h.dut.ui_in.value)
    assert held & 127 == 0x40
    for i in range(first - 1 + (glitch + 10 if glitch else 0)):
        h.dut.uio_in.value = int(not (7 <= i < 7 + glitch))
        assert await quiet_tick(h, held) == BUSY
        assert h.pins() == (IDLE, OE), ("false start or initialization", i)
    return held


async def frame(h, held, name, index, spec, final, spacing, trace):
    mode, data, reply = spec["mode"], spec["data"], spec["reply"]
    width, bad, probe = spec["width"], spec["bad"], spec["probe"]
    target = Target(mode, reply, spec["delay"], probe)
    # Reference receiver samples the wire at the nominal center of each slot.
    sampled = decode([serial(data, 90 + 60*i, width, bad) for i in range(8)])
    reject = serial(data, 570, width, bad) == 0
    assert not reject or final
    fifo, tx = reply, reply
    if probe:
        pos, offset = probe
        fifo ^= (offset <= 0) << pos
        tx ^= (offset <= 1) << pos
    stop = (704 if reject else 644) if final else spacing - 1
    last = None
    uart, history = [], []
    for t in range(stop + 1):
        # Change SELECT right after its single sampling edge and before CS.
        select = (mode == 3) ^ (t >= 32)
        rx = serial(data, t, width, bad)
        miso = target.drive(t)
        pads = (select << 7) | (miso << 2) | rx
        h.dut.uio_in.value = pads
        st = await quiet_tick(h, held)
        port, oe = h.pins()
        assert st == (DONE if final and t == stop else BUSY), (name, index, t, st)
        assert oe == OE and not (port & ~OE), ("direction", t, oe, port)
        assert (port & 48 != 48) == (38 <= t < 558)
        if t < 34 or t >= 560:
            assert not port & (CLOCK | MOSI)
        elif t < 38 or t >= 558:
            assert bool(port & CLOCK) == (mode == 3)
        target.observe(t, port)
        # Require exact TX, including any deliberately corrupted stop.
        out = bit(port, 6)
        assert out == serial(tx, t - 44, bad=reject), ("TX", name, index, t, out, tx)
        if t in range(134, 555, 60):
            uart.append(out)
        if 93 <= t < 560:
            i = min(7, (t-93)//60)
            assert bit(port, 1) == bit(sampled, i), ("MOSI", index, t)
        else:
            assert not port & MOSI
        if (pads, port) != last:
            history.append((t, pads, port))
            last = pads, port
    assert target.rises == list(range(100, 521, 60))
    assert target.falls == [i + (30 if mode == 0 else -30) for i in target.rises]
    assert target.select == 38 and target.release == 558
    assert decode(target.mosi) == sampled and decode(uart) == tx
    trace.extend(dict(burst=name, frame=index, t=t, uio_in=a, uio_out=b)
                 for t, a, b in history)
    return dict(burst=name, frame=index, mode=mode, rx_ticks=width, uart_in=data,
                spi_out=decode(target.mosi), target_byte=reply, uart_out=decode(uart),
                rx_fifo="" if reject else fifo, input_stop=int(not reject), cs=target.select,
                tx_start=next(t for t, a, b in history if not (b & TXD)),
                sck_first=target.rises[0], sck_last=target.rises[-1],
                cs_release=target.release, cycles=stop + 1, miso_delay=spec["delay"],
                probe_bit=probe[0] if probe else "", probe_offset=probe[1] if probe else "")


async def burst(h, name, specs, *, glitch=0, spacing=600, first=8):
    """One START, no host requests through DONE, then collect all FIFO entries."""
    trace, rows = [], []
    held = await arm(h, glitch, first)
    for i, spec in enumerate(specs):
        row = await frame(h, held, name, i, spec, i == len(specs)-1, spacing, trace)
        rows.append(row)
    pc = await h.send(READ, 1)
    term = "full" if rows[-1]["input_stop"] else "framing"
    assert pc == IMAGE.body[term]
    q = FifoHost(h.send)
    expect = [r for r in rows if r["rx_fifo"] != ""]
    assert await q.tx_level() == 0 and await q.rx_level() == len(expect)
    for row in expect:
        got = await q.try_get()
        assert got == row["rx_fifo"], (name, row["frame"], got, row["rx_fifo"])
        row["rx_fifo"] = got
    assert await q.try_get() is None
    return rows, trace


def traffic(n):
    modes = (0, 0, 3, 3, 0, 3, 0, 3)
    requests = []
    for j, mode in enumerate(modes):
        k = 4*n + modes[:j].count(mode)
        data = (k*197 + 0x96) & 255
        reply = (k*73 + (0x35 if mode == 0 else 0x97)) & 255
        requests.append(request(mode, data, reply, delay=1 + (n*8+j) % 28))
    return requests


@cocotb.test()
async def bridge_burst(dut):
    h = await setup(dut)
    await load(h)
    frames, trace = [], []
    for i in range(64 if FULL else 1):
        rows, changes = await burst(h, f"run{i:02d}", traffic(i))
        assert all(r["spi_out"] == r["uart_in"] and
                   r["target_byte"] == r["uart_out"] == r["rx_fifo"] for r in rows)
        frames += rows
        trace += changes
    if FULL:
        for mode in (0, 3):
            group = [r for r in frames if r["mode"] == mode]
            for column in ("uart_in", "target_byte"):
                assert sorted(r[column] for r in group) == list(range(256))
    save("frames", frames)
    save("edges", trace)


@cocotb.test()
async def bridge_rate_margin(dut):
    h = await setup(dut)
    await load(h)
    # 60-clock receiver, isolated frames with idle padding. The 30-clock
    # preamble glitch must not select a device or generate a reply.
    specs = [request(3*(w%2), 0x55, 0xA6, width=w) for w in range(56, 64)]
    rows, edges = await burst(h, "rate", specs, glitch=30, spacing=660)
    late, ev = await burst(h, "late", [request(3, 0x55, 0xA6, width=64)])
    assert [r["spi_out"] for r in rows] == [0x95] + [0x55]*7
    assert late[0]["spi_out"] == 0xD5 and not late[0]["input_stop"]
    save("rates", rows + late)
    save("rate_edges", edges + ev)


@cocotb.test()
async def bridge_bad_stop(dut):
    h = await setup(dut)
    await load(h)
    specs = [request(3, 0xA5, 0x73), request(0, 0xFD, 0x31, bad=True)]
    bad, edges = await burst(h, "corrupt", specs)
    assert bad[0]["rx_fifo"] == 0x73 and bad[1]["rx_fifo"] == ""
    assert bad[1]["spi_out"] == 0xFD and bad[1]["uart_out"] == 0x31
    # Same image, no CLEAR or LOAD after the software HALT.
    good, ev = await burst(h, "restart", traffic(9))
    save("restart", bad + good)
    save("restart_edges", edges + ev)


@cocotb.test()
async def bridge_timeout(dut):
    h = await setup(dut)
    await load(h)
    held = await arm(h)
    # WAIT at t=4 has 1024 opportunities. F=1026 is one too late.
    for i in range(8, 1028):
        dut.uio_in.value = int(i < 1026)
        st = await quiet_tick(h, held)
        if i < 1027:
            assert h.pins() == (IDLE, OE) and st == BUSY
    assert st == 4 and h.pins()[1] == 0
    pc = await h.send(READ, 1)
    assert pc == IMAGE.body["listen"] and await FifoHost(h.send).rx_level() == 0
    # Hardware FAULT requires CLEAR and a new load. Repeat one clock earlier.
    await load(h)
    rows, edges = await burst(h, "deadline", traffic(14), first=1025)
    save("deadline", rows)
    save("deadline_edges", edges)
    save("timeout", [dict(first_sample=1026, fault_cycle=i, fault=st, pc=pc, oe=0,
                          accepted_sample=1025, recovered_frames=len(rows))])


@cocotb.test()
async def bridge_miso_aperture(dut):
    h = await setup(dut)
    await load(h)
    results, trace = [], []
    # A digital, edge-relative perturbation on MISO. Negative offsets
    # change before the rising edge. Positive offsets change afterwards.
    for j in range(8 if FULL else 1):
        specs = [request(mode, 0x3C, 0xA5 ^ (0xFF if mode else 0),
                         probe=((j+k) % 8, offset))
                 for k, (mode, offset) in enumerate(
                     (m, d) for m in (0, 3) for d in (-1, 0, 1, 2))]
        rows, ev = await burst(h, f"probe{j}", specs)
        for r in rows:
            assert (r["uart_out"] != r["rx_fifo"]) == (r["probe_offset"] == 1)
        results += rows
        trace += ev
    save("probes", results)
    save("probe_edges", trace)
