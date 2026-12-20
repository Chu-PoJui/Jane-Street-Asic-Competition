# SPDX-License-Identifier: Apache-2.0
"""Cocotb tests through the eight standard Tiny Tapeout ports only."""

from pathlib import Path
import sys

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from asm24 import assemble

STATUS, LOAD, TX_LO, TX_HI, START, CLEAR, READ = range(7)
BUSY, DONE, HOST_ERROR = 0x40, 0x20, 0x10


def image(name):
    return assemble((ROOT / "programs" / (name + ".asm")).read_text(encoding="utf-8"))


class Host:
    def __init__(self, dut):
        self.dut = dut
        self.req = 0

    async def reset(self):
        d = self.dut
        d.rst_n.value = 0
        d.ena.value = 1
        d.ui_in.value = 0
        d.uio_in.value = 0
        self.req = 0
        for _ in range(5):
            await FallingEdge(d.clk)
        assert int(d.uio_oe.value) == int(d.uo_out.value) == 0
        d.rst_n.value = 1
        await self.tick()

    async def tick(self):
        # Drive on the falling phase and inspect the previous rising edge.
        await FallingEdge(self.dut.clk)
        return int(self.dut.uo_out.value) & 0x7F

    def pins(self):
        return int(self.dut.uio_out.value), int(self.dut.uio_oe.value)

    async def send(self, cmd, data=0):
        assert 0 <= cmd <= 7 and 0 <= data <= 15
        msg = (cmd << 4) | data
        d = self.dut
        d.ui_in.value = (self.req << 7) | msg
        await self.tick()  # make the bundled data stable before changing REQ
        self.req ^= 1
        d.ui_in.value = (self.req << 7) | msg
        for _ in range(8):
            reply = await self.tick()
            if (int(d.uo_out.value) >> 7) == self.req:
                return reply
        raise AssertionError(f"missing ACK for command {cmd} data {data}")

    async def word(self, word):
        for shift in range(0, 24, 4):
            result = await self.send(LOAD, (word >> shift) & 15)
        return result

    async def program(self, words):
        assert await self.send(CLEAR) == 0
        for word in words:
            assert await self.word(word) == 0

    async def run(self):
        assert await self.send(START) == BUSY

    async def read(self, first, n):
        value = 0
        for i in range(n):
            value |= (await self.send(READ, first + i)) << (i * 4)
        return value


async def setup(dut):
    cocotb.start_soon(Clock(dut.clk, 16666, unit="ps").start())
    h = Host(dut)
    await h.reset()
    return h


@cocotb.test()
async def duration_from_known_words(dut):
    h = await setup(dut)
    known = [0x28080B, 0x100802, 0x000001]
    assert image("duration") == known
    await h.program(known)
    await h.run()
    for edge in range(8):
        assert await h.tick() == (BUSY if edge < 7 else DONE)
        assert h.pins() == (int(edge < 4), 1), edge
    assert await h.send(READ, 1) == 2
    assert await h.send(STATUS) == DONE
    assert await h.send(CLEAR) == 0
    assert h.pins() == (0, 0)


@cocotb.test()
async def handshake_and_partial_word(dut):
    h = await setup(dut)
    await h.send(LOAD, 1)
    for _ in range(9):  # a held REQ must not count as repeated transfers
        assert await h.tick() == 0
    assert await h.send(READ, 10) == 1
    assert await h.send(START) == HOST_ERROR
    assert await h.send(CLEAR) == 0
    assert await h.send(START) == 1  # empty image, F_PC
    assert h.pins()[1] == 0
    await h.program([1])
    await h.run()
    assert await h.tick() == DONE
    await h.program(assemble("SETIO 255 255 8\nDELAY 99\nHALT HOLD"))
    await h.run()
    assert await h.send(LOAD, 3) == (BUSY | HOST_ERROR)
    assert h.pins() == (255, 255)
    assert await h.send(CLEAR) == 0
    assert h.pins() == (0, 0)
    assert await h.send(7) == HOST_ERROR
    await h.reset()


@cocotb.test()
async def masked_open_drain_and_reset(dut):
    h = await setup(dut)
    await h.program(image("atomic"))
    await h.run()
    for i, expected in enumerate(
        [(160, 255), (165, 255), (164, 254), (164, 126), (164, 0)]
    ):
        assert await h.tick() == (DONE if i == 4 else BUSY)
        assert h.pins() == expected
    await h.program(assemble("SETIO 255 255 8\nHALT HOLD"))
    await h.run()
    await h.tick()
    assert h.pins() == (255, 255)
    dut.ena.value = 0
    await h.tick()
    assert h.pins()[1] == 0
    await h.reset()
    assert await h.send(START) == 1


@cocotb.test()
async def timed_response_and_readback(dut):
    h = await setup(dut)
    for program, latency in [("pulse", 2), ("pulse_cmp", 3)]:
        await h.program(image(program))
        for width in (1, 59, 60, 61, 303):
            await h.run()
            high = []
            for e in range(width + 45):
                dut.uio_in.value = int(5 <= e < 5 + width)
                status = await h.tick()
                val, oe = h.pins()
                assert oe == 2 and status in (BUSY, DONE)
                if val & 2:
                    high.append(e)
                if status == DONE:
                    break
            assert status == DONE
            first = 5 + width + 2 + latency
            assert high == list(range(first, first + (10 if width < 60 else 20)))
            assert await h.read(4, 6) == width


@cocotb.test()
async def rx_and_timeout(dut):
    h = await setup(dut)
    dut.uio_in.value = 0x20
    await h.program(assemble("LDI RX 0x53\nSHIN 5 MSB 1\nHALT HOLD"))
    await h.run()
    for _ in range(3):
        result = await h.tick()
    assert result == DONE
    assert await h.read(2, 2) == 0xA7
    await h.program(assemble("SETIO 1 1 1\nTMO 4\nWAIT 1 HIGH NONE 1\nHALT HOLD"))
    await h.run()
    for _ in range(5):
        assert await h.tick() == BUSY
        assert h.pins()[1] == 1
    assert await h.tick() == 4  # F_TIMEOUT
    assert h.pins()[1] == 0
    assert await h.send(READ, 1) == 2


@cocotb.test()
async def uart_tx_8n1(dut):
    h = await setup(dut)
    await h.program(image("uart_tx"))
    for x in (0x96, 0x4B):
        await h.send(TX_LO, x & 15)
        await h.send(TX_HI, x >> 4)
        await h.run()
        bits = [0] + [(x >> i) & 1 for i in range(8)] + [1]
        for e in range(522 + 10 * 521):
            assert await h.tick() == BUSY
            expected = 1 if e < 522 else bits[(e - 522) // 521]
            assert h.pins() == (expected, 1), (e, x)
        assert await h.tick() == DONE
        assert h.pins() == (1, 1)


@cocotb.test()
async def memory_bounds(dut):
    h = await setup(dut)
    words = assemble("DELAY 1\n" * 63 + "HALT RELEASE")
    await h.program(words)
    await h.run()
    for _ in range(63):
        assert await h.tick() == BUSY
    assert await h.tick() == DONE
    assert await h.send(READ, 1) == 63
    assert await h.word(1) == 8  # 65th word, F_LOAD
    assert h.pins()[1] == 0
