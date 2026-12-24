# SPDX-License-Identifier: Apache-2.0
"""Exp 10B/C/D. Pin-level tests shared by the RTL and functional IHP netlist."""
import csv
import hashlib
import os
from pathlib import Path

import cocotb
from cocotb.clock import Clock
from test import BUSY, DONE, READ, Host
from test_bridge import OE, IDLE, bit, decode, serial, arm, quiet_tick
from fifo_host import FifoHost
from imem128 import load_extended
from timing24 import write_image
from vote10 import compile_b, vectors, flips, source

OUT = Path("out10")


def save(name, rows):
    with (OUT/name).open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


class ObservedHost(Host):
    """Sample the complete externally visible buses every falling edge after reset."""
    def __init__(self, dut):
        super().__init__(dut)
        self.trace = bytearray()
        self.count = 0
        self.marks = []

    async def tick(self):
        st = await super().tick()
        d = self.dut
        self.trace.extend((int(d.ena.value), int(d.rst_n.value), int(d.ui_in.value),
                           int(d.uo_out.value), int(d.uio_in.value),
                           int(d.uio_out.value), int(d.uio_oe.value)))
        self.count += 1
        return st

    def mark(self, name):
        self.marks.append(dict(case=name, start=self.count))

    def finish(self):
        save("marks.csv", self.marks)
        (OUT/"pins.bin").write_bytes(self.trace)
        (OUT/"pin_hash.txt").write_text(f"{self.count} {hashlib.sha256(self.trace).hexdigest()}\n")


class Peer:
    """MISO is driven three clocks after observed CS0 assertion or SCK fall."""
    def __init__(self, mode, reply):
        self.mode, self.reply = mode, reply
        self.prev, self.miso = IDLE, 0
        self.pending = {}
        self.rises, self.falls, self.mosi = [], [], []
        self.cs, self.off = None, None

    def drive(self, t):
        self.miso = self.pending.pop(t, self.miso)
        return self.miso

    def see(self, t, port):
        sel = (port & 48) != 48
        was = (self.prev & 48) != 48
        up = port & 8 and not self.prev & 8
        down = not port & 8 and self.prev & 8
        if sel:
            assert port & 48 == (32 if self.mode == 0 else 16)
            if not was:
                assert self.cs is None and bool(port & 8) == (self.mode == 3)
                self.cs = t
            if up:
                self.rises.append(t)
                self.mosi.append(bit(port, 1))
            if down:
                self.falls.append(t)
            if (down or (not was and self.mode == 0)) and len(self.rises)<8:
                self.pending[t+3] = bit(self.reply, len(self.rises))
        elif was:
            assert self.off is None
            self.off, self.miso = t, 0
        self.prev = port


async def payload(h, held, name, mode, data, reply, wire, period, d, pos, noise,
                  *, last=False, spacing=None, corrupt=False, adaptive=False):
    # F is the first rising edge with raw start low. The synchronizer delays
    # use by 2 ticks. This independent receiver samples the raw pin waveform.
    mid = period + period//2
    clocks = [mid + i*period for i in range(8)]
    toggles = {clocks[pos]+x for x in noise}
    def rx(t):
        return serial(data, t, wire, bad=corrupt) ^ int(t in toggles)
    taps = [[rx(c-d), rx(c), rx(c+d)] for c in clocks]
    expected = decode([int(sum(triple) >= 2) for triple in taps])
    stop_err = not rx(9*period + period//2)
    assert not stop_err or last
    tx0 = period//2 + 14
    guard = 64 if adaptive else period
    end = tx0 + 9*period + (2 if stop_err else 1)*guard if last else (spacing or 10*wire)-1
    update, rise, finish = mid+3+d, mid+10, 9*period+20
    uart, changes = [], []
    prev, tx_start = 0, None
    target = Peer(mode, reply)
    h.mark(name)
    for t in range(end+1):
        # The SELECT pin flips immediately after the one permitted sample.
        sel = (mode==3) ^ (t>=32)
        h.dut.uio_in.value = (sel<<7) | (target.drive(t)<<2) | rx(t)
        st = await quiet_tick(h, held)
        port, oe = h.pins()
        assert st == (DONE if last and t == end else BUSY), (name, t, st, end)
        assert oe == OE and not (port & ~OE), (name, t, port, oe)
        if t<34 or t>=finish:
            assert not port & 8
        elif t<38 or t>=finish-2:
            assert bool(port & 8)==(mode==3), (name, t, port)
        target.see(t, port)
        tx = bit(port, 6)
        expected_tx = serial(reply, t-tx0, period)
        if stop_err and tx0+9*period <= t < tx0+9*period+guard:
            expected_tx = 0
        assert tx == expected_tx, ("TX", name, t, tx)
        if not tx and tx_start is None:
            tx_start = t
        if t in range(tx0+mid, tx0+mid+8*period, period):
            uart.append(tx)
        mosi = bit(port,1)
        goal = bit(expected, min(7,(t-update)//period)) if update<=t<finish else 0
        assert mosi==goal, ("MOSI",name,t,mosi,goal)
        if mosi != prev and t<finish:
            changes.append(rise+len(target.rises)*period-t)
        prev = mosi
    assert target.rises == [rise+i*period for i in range(8)]
    assert target.falls == [r+((period+1)//2 if mode==0 else -(period//2)) for r in target.rises]
    assert (target.cs,target.off,tx_start) == (38,finish-2,tx0)
    assert all(g==7-d for g in changes)
    got = decode(target.mosi)
    assert got == expected and decode(uart) == reply
    return dict(case=name, mode=mode, wire=wire, period=period, spacing=d, bit=pos,
                taps="b"+"".join(map(str,taps[pos])), uart_in=data, spi_out=got,
                silent=int(got!=data and not stop_err), bad_stop=int(stop_err),
                reply=reply, uart_out=decode(uart), receipt="", cs=target.cs, tx_start=tx_start,
                first_rise=target.rises[0], last_rise=target.rises[-1], release=target.off,
                min_lead=min(changes) if changes else "", clocks=end+1)


async def drain(h, image, rows, *, elapsed=None):
    label = "framing" if rows[-1]["bad_stop"] else "full"
    assert await h.send(READ, 1) == image.body[label]
    if elapsed is not None:
        assert await h.read(4,6) == elapsed
    q = FifoHost(h.send)
    accepted = [r for r in rows if not r["bad_stop"]]
    assert await q.tx_level()==0 and await q.rx_level()==len(accepted)
    for row in accepted:
        row["receipt"] = await q.try_get()
        assert row["receipt"]==row["reply"]
    assert await q.try_get() is None


async def sweep_b(h, d, small):
    image = compile_b(d)
    write_image(image, OUT/"image")
    (OUT/"image.tasm").write_text(source(d))
    h.dut.uio_in.value = 1
    if d:
        await load_extended(h.send, image.words)
    else:
        await h.program(image.words)
    cases = vectors()
    assert len(cases)==len(set(cases))==3328
    rows = []
    for base in range(0, 32 if small else len(cases), 8):
        held = await arm(h)
        for i in range(base, base+8):
            kind, a, b, mode, data, pos = cases[i]
            row = await payload(h, held, f"B{i:04}", mode,data,(49+73*i)&255,
                                60,60,d,pos,flips(cases[i]), last=(i%8==7))
            row.update(kind=kind, a=a, b=b)
            rows.append(row)
        await drain(h,image,rows[-8:])
        if base%640==0:
            h.dut._log.info("B%d  %d frames checked",d,base+8)
    save("frames.csv", rows)


@cocotb.test()
async def lab10(dut):
    if not __debug__:
        raise RuntimeError("Run with Python assertions enabled")
    OUT.mkdir(exist_ok=True)
    cocotb.start_soon(Clock(dut.clk, 16666, unit="ps").start())
    h = ObservedHost(dut)
    await h.reset()
    name = os.environ["PINSEQ10"]
    small = os.environ["LAB10_SIZE"]=="replay"
    if name.startswith("B"):
        await sweep_b(h, int(name[1:]), small)
    else:
        from autobaud_test import adaptive
        await adaptive(h, small, name, (OUT, save, payload, drain))
    h.finish()
