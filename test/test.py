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
from fifo_host import FifoHost
from i2c_bus import stalled, transaction
from i2c24 import generate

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


# FIFO tests use only the external pins, including in gate-level simulation.


async def preload(h, payload):
    q = FifoHost(h.send)
    for byte in payload:
        assert await q.try_put(byte)
    assert await q.tx_level() == len(payload)
    return q


async def expect_done(h, limit=100):
    for _ in range(limit):
        status = await h.tick()
        assert status in (BUSY, DONE), hex(status)
        if status == DONE:
            return
    raise AssertionError("program did not finish")


@cocotb.test()
async def fifo_opcodes_and_precise_faults(dut):
    h = await setup(dut)
    q = FifoHost(h.send)
    assert assemble("PULL\nPULL WAIT\nPUSH\nPUSH WAIT") == [
        0x880000, 0x880001, 0x900000, 0x900001
    ]
    assert assemble("a: BR TXNE a\nBR RXSPACE a") == [0x70C000, 0x70E000]
    for invalid in ("PULL 2", "PUSH WAIT WAIT", "BR TXNE 2 x\nx: HALT HOLD"):
        try:
            assemble(invalid)
        except ValueError:
            continue
        raise AssertionError(f"assembler accepted {invalid}")
    await h.program(assemble("SETIO 1 1 1\nPULL\nHALT HOLD"))
    await h.run()
    assert await h.tick() == BUSY and h.pins() == (1, 1)
    assert await h.tick() == 9 and h.pins()[1] == 0
    assert await h.send(READ, 1) == 1
    # Invalid encoding or invalid fall-through must trap before consuming TX.
    for words, code in [([0x880002, 1], 2), ([0x900002, 1], 2),
                        ([0x880000], 1), ([0x900000], 1)]:
        await h.program(words)
        assert await q.try_put(0x31)
        await h.run()
        assert await h.tick() == code
        assert await q.tx_level() == 1 and await q.rx_level() == 0
    # TMO includes the first attempt, and a failed transaction leaves PC intact.
    for n in (1, 2, 17):
        await h.program(assemble(f"TMO {n}\nPULL WAIT\nHALT HOLD"))
        await h.run()
        for _ in range(n):
            assert await h.tick() == BUSY
        assert await h.tick() == 4
        assert await h.send(READ, 1) == 1


@cocotb.test()
async def fifo_limits_snapshot_and_recovery(dut):
    h = await setup(dut)
    q = FifoHost(h.send)
    payload = [0x81, 0, 0xFF, 0x27, 0x42, 0x99, 0x3C, 0xA7]
    program = "".join(f"LDI RX {v}\nPUSH\n" for v in payload)
    await h.program(assemble(program + "LDI RX 0xE1\nPUSH\nHALT HOLD"))
    assert await q.try_get() is None
    assert await h.read(13, 2) == 0
    await preload(h, payload)
    assert not await q.try_put(0x55)
    assert await h.send(READ, 15) == 0
    assert await q.tx_level() == 8 and await h.send(STATUS) == 0
    await h.run()
    for _ in range(17):
        assert await h.tick() == BUSY
    assert await h.tick() == 10  # ninth push cannot overwrite the oldest byte
    assert await q.rx_level() == 8 and await q.tx_level() == 8
    assert [await q.try_get() for _ in payload] == payload
    assert await q.try_get() is None
    assert await h.read(13, 2) == payload[-1]  # failed pop preserved snapshot
    assert await h.send(CLEAR) == 0
    assert await q.rx_level() == 0 and await q.tx_level() == 0
    assert await h.read(13, 2) == 0 and await h.send(READ, 15) == 0
    await h.program(assemble("LDI RX 0xED\nPUSH\nHALT HOLD"))
    await preload(h, [0x7E])
    await h.run()
    await expect_done(h)
    assert await q.rx_level() == 1 and await q.tx_level() == 1
    await h.reset()
    assert await q.rx_level() == 0 and await q.tx_level() == 0
    assert await q.try_get() is None


@cocotb.test()
async def fifo_held_request_and_deselect(dut):
    h = await setup(dut)
    q = FifoHost(h.send)
    await h.program(assemble(
        "LDI RX 0x15\nPUSH\nLDI RX 0xE9\nPUSH\nHALT HOLD"))
    # Leaving a command on the port after its ACK must never repeat a transfer.
    assert await q.try_put(0x37)
    for _ in range(13):
        assert await h.tick() == 1
    assert await q.tx_level() == 1
    await h.run()
    await expect_done(h)
    assert await h.send(7, 2) == 1
    for _ in range(13):
        assert await h.tick() == 1
    assert await q.rx_level() == 1 and await h.read(13, 2) == 0x15
    # The top-level reset includes ena. Drop it with both queues nonempty.
    dut.ena.value = 0
    dut.ui_in.value = 0
    h.req = 0
    for _ in range(3):
        assert await h.tick() == 0
    assert h.pins()[1] == 0 and int(dut.uo_out.value) == 0
    dut.ena.value = 1
    await h.tick()
    assert await q.tx_level() == 0 and await q.rx_level() == 0
    assert await h.read(13, 2) == 0 and await h.send(READ, 15) == 0
    assert await h.send(START) == 1  # deselection invalidated the program


@cocotb.test()
async def fifo_parallel_edges(dut):
    h = await setup(dut)
    # Host.send fires on the fourth rising edge. A full TX pop and concurrent
    # push must transfer the old head, keep count=8 and preserve the new tail.
    await h.program(assemble(
        "SETIO 1 0 3\nPULL\nCOUNT 8\nb: SHOUT 0 MSB 1\nLOOP b\nHALT HOLD"
    ))
    data = [0x85, 2, 0x30, 4, 5, 6, 7, 8]
    q = await preload(h, data)
    assert not await q.try_put(0xCA)  # staged, not yet queued
    for i, byte in enumerate(data + [0xCA]):
        await h.run()
        if i == 0:
            assert await h.send(7, 1) == 1
        else:
            for _ in range(4):
                assert await h.tick() == BUSY
        await h.tick()  # COUNT, page 15 may still be selected
        got = 0
        for _ in range(8):
            await h.tick()
            assert h.pins()[1] == 1
            got = (got << 1) | (h.pins()[0] & 1)
            await h.tick()
        assert got == byte
        assert await h.send(STATUS) == DONE
        assert await q.tx_level() == 8 - i
    # Full RX: host pops at edge 4 of the ninth START while the core pushes.
    await h.program(assemble("LDI RX 0x2B\nDELAY 2\nPUSH\nHALT HOLD"))
    for _ in range(8):
        await h.run()
        await expect_done(h)
    assert await q.rx_level() == 8
    await h.run()
    assert await h.send(7, 2) == 1
    assert await h.read(13, 2) == 0x2B
    assert await h.send(STATUS) == DONE
    assert await q.rx_level() == 8
    # No bypass from an empty queue. A push coincident with a pop is queued.
    await h.program(assemble("LDI RX 0x36\nDELAY 2\nPUSH\nHALT HOLD"))
    await h.run()
    assert await h.send(7, 2) == 0
    assert await q.try_get() == 0x36


@cocotb.test()
async def fifo_wait_deadlines_and_clear(dut):
    h = await setup(dut)
    # Host enqueues on edge 4. The new head first becomes visible on edge 5.
    for n, result in [(3, 4), (4, DONE)]:
        await h.program(assemble(f"TMO {n}\nPULL WAIT\nHALT HOLD"))
        q = FifoHost(h.send)
        await h.send(TX_LO, 3)
        await h.run()
        assert await h.send(7, 1) == 1
        assert await h.send(STATUS) == result
        assert await q.tx_level() == (1 if n == 3 else 0)
    fill = "".join(f"LDI RX {i}\nPUSH\n" for i in range(8))
    for drain in (True, False):
        await h.program(assemble(
            fill + "LDI RX 0xB4\nTMO 4\nPUSH WAIT\nHALT HOLD"))
        await h.run()
        for _ in range(18):
            assert await h.tick() == BUSY
        if drain:  # last cycle of a 4-cycle wait, simultaneous full pop/push
            assert await h.send(7, 2) == 1
            assert await h.send(STATUS) == DONE
            assert await h.read(13, 2) == 0
            assert [await q.try_get() for _ in range(8)] == list(range(1, 8)) + [0xB4]
        else:
            for _ in range(3):
                assert await h.tick() == BUSY
            assert await h.tick() == 4
            assert [await q.try_get() for _ in range(8)] == list(range(8))
    await h.program(assemble("SETIO 1 1 1\nPULL WAIT\nHALT HOLD"))
    await h.run()
    for _ in range(20):
        assert await h.tick() == BUSY and h.pins() == (1, 1)
    assert await h.send(CLEAR) == 0
    assert h.pins() == (0, 0)
    assert await q.rx_level() == 0 and await q.tx_level() == 0
    assert await h.send(START) == 1


@cocotb.test()
async def uart_fifo_gapless_tx(dut):
    h = await setup(dut)
    data = b"PinSeq24"
    await h.program(image("uart_tx_fifo"))
    q = await preload(h, data)
    assert not await q.try_put(0xAA)
    await h.run()
    bits = [1]
    for x in data:
        bits += [0] + [(x >> i) & 1 for i in range(8)] + [1]
    for bit in bits:
        for _ in range(521):
            assert await h.tick() == BUSY
            assert h.pins() == (bit, 1)
    assert await h.tick() == DONE and h.pins() == (1, 1)
    assert await q.tx_level() == 0


@cocotb.test()
async def uart_fifo_back_to_back_rx(dut):
    h = await setup(dut)
    await h.program(image("uart_rx_fifo"))
    q = FifoHost(h.send)
    data = [0, 0xFF, 0x96, 0x55, 0xAA, 0x33, 0x80, 1]
    dut.uio_in.value = 1
    await h.run()
    for _ in range(12):
        assert await h.tick() == BUSY
    for x in data:
        for b in [0] + [(x >> i) & 1 for i in range(8)] + [1]:
            dut.uio_in.value = b
            for _ in range(521):
                status = await h.tick()
                assert status in (BUSY, DONE)
    assert status == DONE and await q.rx_level() == 8
    assert [await q.try_get() for _ in data] == data
    assert await q.try_get() is None
    # A low stop bit takes the framing branch without committing a byte.
    await h.run()
    for _ in range(8):
        assert await h.tick() == BUSY
    dut.uio_in.value = 0
    await expect_done(h, 5210)
    assert await h.send(READ, 1) == 9
    assert await q.rx_level() == 0


async def spi_target(h, sent, response):
    # Independent mode-0 target. Change MISO on the falling clock and sample
    # MOSI on the rising clock. Verify every SCK half-period, including bytes.
    read_bits = [(v >> i) & 1 for v in response for i in range(7, -1, -1)]
    seen = []
    cycles = 16 * len(read_bits)
    prev_mosi = 0
    for cycle in range(cycles + 18):
        status = await h.tick()
        pins, oe = h.pins()
        sck, mosi, cs = pins & 1, (pins >> 1) & 1, (pins >> 3) & 1
        assert oe == 0x0B and cs == int(cycle < 8 or cycle >= cycles + 16)
        assert sck == int(16 <= cycle < cycles + 16 and (cycle - 16) % 16 < 8), cycle
        # In the streaming case uo_out selects snapshots as well as status.
        if len(sent) <= 8:
            assert status == (DONE if cycle == cycles + 17 else BUSY)
        if cycle >= 8 and cycle < cycles + 8 and (cycle - 8) % 16 == 0:
            h.dut.uio_in.value = read_bits[(cycle - 8) // 16] << 2
        if sck:
            assert mosi == prev_mosi
            if (cycle - 16) % 16 == 0:
                seen.append(mosi)
        prev_mosi = mosi
    assert seen == [(v >> i) & 1 for v in sent for i in range(7, -1, -1)]


@cocotb.test()
async def spi_fifo_streaming_duplex(dut):
    import random
    rng = random.Random(0x8F1F0)
    h = await setup(dut)
    for size in (1, 8, 41):
        data = [rng.randrange(256) for _ in range(size)]
        response = [rng.randrange(256) for _ in range(size)]
        await h.program(image("spi_mode0_fifo"))
        q = await preload(h, data[:8])
        await h.run()
        slave = cocotb.start_soon(spi_target(h, data, response))
        received = []
        # Fill/drain concurrently with the SPI engine for the long transaction.
        for byte in data[8:]:
            for _ in range(32):
                if await q.try_put(byte):
                    break
            else:
                raise AssertionError("no space for next TX byte")
            for _ in range(80):
                sample = await q.try_get()
                if sample is not None:
                    received.append(sample)
                    break
            else:
                raise AssertionError("no response from SPI peer")
        await slave
        assert await h.send(STATUS) == DONE
        assert await q.tx_level() == 0
        assert await q.rx_level() == size - len(received)
        for _ in range(size - len(received)):
            received.append(await q.try_get())
        assert received == response
        assert await q.try_get() is None


@cocotb.test()
async def i2c_write_and_probe(dut):
    h = await setup(dut)
    for name, mode, count, speed in [
        ("write_100", "write", 0, 100),
        ("read_400", "read", 8, 400),
        ("write_read_400", "write_read", 2, 400),
    ]:
        assert image("i2c_" + name) == assemble(generate(mode, 0x50, count, speed))
    await transaction(h, "write", b"\x10\xa5", khz=100)
    await transaction(h, "write", address=0x08)
    await transaction(h, "write", bytes(range(8)), address=0x77)


@cocotb.test()
async def i2c_read_and_repeated_start(dut):
    h = await setup(dut)
    await transaction(h, "read", data=b"\x00", address=0x39, khz=100)
    await transaction(h, "read", data=b"\x00\xff\xaa\x55\x80\x01\xfb\x3c")
    await transaction(h, "write_read", b"\x10", b"\xab\xcd")
    await transaction(h, "write_read", b"\x00\xff", b"\x80", khz=100)
    await transaction(h, "write_read", bytes(range(8)), bytes(range(255, 247, -1)))


@cocotb.test()
async def i2c_target_nack(dut):
    h = await setup(dut)
    await transaction(h, "write", b"\x12", nack=0)
    await transaction(h, "write_read", b"\x12\x34", b"\x77", nack=1)
    await transaction(h, "write_read", b"\x12", b"\x77", nack=2)
    await transaction(h, "read", data=b"\xff", nack=0)


@cocotb.test()
async def i2c_stretch_timeout_and_recovery(dut):
    h = await setup(dut)
    await transaction(h, "write_read", b"\x7e", b"\x55\x00\xa5", address=0x68,
                      stretch={1: 37, 9: 13, 19: 77, 31: 93, 46: 5, 56: 29})
    await stalled(h, idle_sda=True)
    await stalled(h)
    await transaction(h, "write", b"\x00", khz=100, stretch={7: 85, 18: 12})


@cocotb.test()
async def i2c_all_read_lengths(dut):
    from random import Random

    h = await setup(dut)
    rng = Random(0x12C24)
    for n in range(1, 9):
        # The last byte can be 0 or 1, independently of the live RX status.
        data = bytes(rng.randrange(256) for _ in range(n-1)) + bytes([n & 1])
        await transaction(h, "write_read", bytes([rng.randrange(256)]), data,
                          address=rng.randrange(0x08, 0x78),
                          stretch={28+9*n: rng.randrange(1, 150)})
