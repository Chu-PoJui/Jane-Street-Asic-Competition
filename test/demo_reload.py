# SPDX-License-Identifier: Apache-2.0
"""One reset, one netlist, four program loads. Run separately from regression."""

import cocotb

from test import BUSY, DONE, image, preload, setup, spi_target
from i2c_bus import transaction


async def uart(h, byte):
    await h.program(image("uart_tx_fifo"))
    assert h.pins()[1] == 0
    await preload(h, [byte])
    await h.run()
    # One idle bit, start, eight little-endian bits, stop.
    for bit in [1, 0] + [(byte >> i) & 1 for i in range(8)] + [1]:
        for _ in range(521):
            assert await h.tick() == BUSY
            assert h.pins() == (bit, 1)
    assert await h.tick() == DONE
    h.dut._log.info("UART TX 0x%02X", byte)


@cocotb.test()
async def reload_without_hardware_reset(dut):
    h = await setup(dut)
    await uart(h, 0x55)

    await h.program(image("spi_mode0_fifo"))
    assert h.pins()[1] == 0
    q = await preload(h, [0x9F])
    await h.run()
    await spi_target(h, [0x9F], [0x10])
    pointer = await q.try_get()
    assert pointer == 0x10
    dut._log.info("SPI mode 0 TX 0x9F RX 0x%02X", pointer)

    # Use the observed SPI reply as the register pointer in the next protocol.
    await transaction(h, "write_read", bytes([pointer]), b"\xab\xcd")
    # Re-enable push-pull output after the open-drain transaction.
    await uart(h, 0xA5)
    assert int(dut.rst_n.value) == int(dut.ena.value) == 1
