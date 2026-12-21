# SPDX-License-Identifier: Apache-2.0
"""Extended ISA regression, observable entirely via Tiny Tapeout ports."""
import random

import cocotb
from test import (BUSY, CLEAR, DONE, HOST_ERROR, LOAD, READ, ROOT,
                  preload, setup, spi_target)
from asm24 import assemble
from fifo_host import FifoHost
from i2c_bus import Bus
from imem128 import combined, load_extended


async def program(h, source):
    await load_extended(h.send, assemble(source, extended=True))


@cocotb.test()
async def full_depth_and_fallthrough(dut):
    h = await setup(dut)
    rng = random.Random(0x12824)
    values = rng.sample(range(256), 127)
    times = [3 if i == 63 else rng.randrange(1, 5) for i in range(127)]
    source = "".join(f"SETIO 255 {v} {n}\n" for v, n in zip(values, times))
    await program(h, source + "HALT HOLD")
    for _ in range(2):
        await h.run()
        for pc, (v, n) in enumerate(zip(values, times)):
            for _ in range(n):
                assert await h.tick() == BUSY
                assert h.pins() == (v, 255), pc
        assert await h.tick() == DONE
        assert await h.send(READ, 1) == 127
    assert await h.word(1) == 8  # 129th word
    assert h.pins()[1] == 0
    # At PC 127 an invalid fall-through must fault BEFORE popping a byte.
    await program(h, "BR AL last\n" + "DELAY 1\n"*126 + "last: PULL")
    q = await preload(h, [0xAB])
    await h.run()
    assert await h.tick() == BUSY
    assert await h.tick() == 1
    assert await h.send(READ, 1) == 127
    assert await q.tx_level() == 1


@cocotb.test()
async def high_bank_loop_and_last_word_branch(dut):
    h = await setup(dut)
    # The last instruction can branch, although its sequential address is 128.
    code = ["HALT RELEASE"]*128
    code[0:4] = ["COUNT 3", "BR AL high", "end: SETIO 255 90 1", "HALT HOLD"]
    code[64:67] = ["high: SETIO 255 1 2", "SETIO 255 0 1", "LOOP high"]
    code[67] = "BR AL tail"
    code[127] = "tail: BR AL end"
    await program(h, "\n".join(code))
    await h.run()
    for i, val in enumerate([None, None] + [1, 1, 0, 0]*3 + [0, 0, 90]):
        assert await h.tick() == BUSY
        assert h.pins() == ((0, 0) if val is None else (val, 255)), i
    assert await h.tick() == DONE
    assert await h.send(READ, 1) == 3
    # The same encoded target is legal on a non-taken branch.
    await load_extended(h.send, [(14 << 19) | (4 << 13) | 127, 1])
    dut.uio_in.value = 0
    await h.run()
    assert await h.tick() == BUSY
    assert await h.tick() == DONE
    dut.uio_in.value = 1
    await h.run()
    assert await h.tick() == 1
    assert await h.send(READ, 1) == 0


@cocotb.test()
async def width_branch_preserves_13_bits(dut):
    h = await setup(dut)
    # A matched WAIT's duration is measured between the two captured timestamps.
    for width, threshold, target in [(61, 61, 63), (61, 61, 64),
                                     (60, 61, 64), (8190, 8191, 127),
                                     (8191, 8191, 127)]:
        code = [f"WAIT 0 LOW START {min(width, 4096)}"]
        if width > 4096:
            code.append(f"DELAY {width-4096}")
        code.extend(["WAIT 0 LOW STOP 1", f"BGEW {threshold} dest", "HALT HOLD"])
        miss = len(code)-1
        code.extend(["HALT RELEASE"]*(target-len(code)) + ["dest: HALT HOLD"])
        words = assemble("\n".join(code), extended=True)
        assert words[miss-1] == ((19 if target >= 64 else 16) << 19) | (threshold << 6) | (target & 63)
        await load_extended(h.send, words)
        await h.run()
        for _ in range(width+2):
            assert await h.tick() == BUSY
        assert await h.tick() == DONE
        assert await h.send(READ, 1) == (target if width >= threshold else miss)
        assert await h.read(4, 6) == width


@cocotb.test()
async def extended_mode_and_precise_faults(dut):
    h = await setup(dut)
    for bad in ((14 << 19) | 64, (12 << 19) | 64, 19 << 19):
        await h.program([bad, 1])
        await h.run()
        assert await h.tick() == 2  # still reserved under the legacy decoder
    for bad, fault in ((19 << 19, 6), ((14 << 19) | 128, 2),
                       ((12 << 19) | 128, 2), (20 << 19, 2)):
        await load_extended(h.send, [bad, 1])
        await h.run()
        assert await h.tick() == fault
    assert await h.send(CLEAR) == 0
    assert await h.send(LOAD, 0) == 0
    assert await h.send(7, 3) == HOST_ERROR  # partial or complete LOAD locks mode
    await h.program([1])
    assert await h.send(7, 3) == HOST_ERROR
    await load_extended(h.send, [1])
    await h.reset()
    assert await h.word(19 << 19) == 0  # reset restores legacy even without CLEAR
    assert await h.word(1) == 0
    await h.run()
    assert await h.tick() == 2
    await load_extended(h.send, [1])
    await h.program([1]*64)
    assert await h.word(1) == 8  # CLEAR also restores 64-word behavior


@cocotb.test()
async def one_load_three_protocols(dut):
    h = await setup(dut)
    source = (ROOT / "programs/multiprotocol128.asm").read_text(encoding="utf8")
    assert assemble(source, extended=True) == assemble(combined(), extended=True)
    await program(h, source)
    q = FifoHost(h.send)
    # No CLEAR, LOAD or hardware reset between the four STARTs.
    for peer in ("spi", "i2c", "uart", "spi"):
        if peer == "spi":
            dut.uio_in.value = 0x40
            assert await q.try_put(0x9F)
            await h.run()
            for _ in range(4):
                assert await h.tick() == BUSY and h.pins()[1] == 0
            await spi_target(h, [0x9F], [0x10])
            pointer = await q.try_get()
            assert pointer == 0x10
        elif peer == "i2c":
            dut.uio_in.value = 3
            assert await q.try_put(pointer)
            bus = Bus(0x50, [0xAB, 0xCD], 400, None, {31: 27})
            await h.run()
            for t in range(9000):
                status = await h.tick()
                dut.uio_in.value = bus.step(t, h.pins())
                if status != BUSY:
                    break
            assert status == DONE and h.pins()[1] == 0
            assert bus.events == ["S", (0xA0, 0), (0x10, 0), "Sr", (0xA1, 0),
                                  (0xAB, 0), (0xCD, 1), "P"]
            assert await h.read(2, 2) == 1
            assert await q.try_get() == 0xAB
            reply = await q.try_get()
            assert reply == 0xCD
        else:
            dut.uio_in.value = 0x80
            assert await q.try_put(reply)
            await h.run()
            for _ in range(3):
                assert await h.tick() == BUSY and h.pins()[1] == 0
            for bit in [1, 0] + [(reply >> i) & 1 for i in range(8)] + [1]:
                for _ in range(521):
                    assert await h.tick() == BUSY and h.pins() == (bit, 1)
            assert await h.tick() == DONE
        assert await q.rx_level() == await q.tx_level() == 0
        dut._log.info("single image completed %s at PC %d", peer, await h.send(READ, 1))
