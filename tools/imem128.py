# SPDX-License-Identifier: Apache-2.0
"""128-word loader and a combined program for the PinSeq24 extended ISA."""

from pathlib import Path

from asm24 import assemble


async def load_extended(send, words):
    """Load a 24-bit image through a Host.send-compatible REQ/ACK transport."""
    if not 1 <= len(words) <= 128 or any(not 0 <= w < 1 << 24 for w in words):
        raise ValueError("expected 1..128 unsigned 24-bit instructions")
    if await send(5, 0) != 0:
        raise RuntimeError("CLEAR failed")
    if await send(7, 3) != 1:
        raise RuntimeError("128-word extension unavailable")
    for i, word in enumerate(words):
        for shift in range(0, 24, 4):
            if await send(1, (word >> shift) & 15) != 0:
                raise RuntimeError(f"LOAD failed at word {i}")


def combined():
    """Link existing example sources. The assembler relocates cross-bank labels."""
    directory = Path(__file__).resolve().parents[1] / "programs"

    def source(name):
        return (directory / (name + ".asm")).read_text(encoding="utf-8").strip()

    text = f"""# One load, repeat START. Sample the selector pins at each entry.
# P7=1 UART TX, P7=0 P6=1 SPI, P7=P6=0 I2C. Disconnect inactive peers.
# The initial release and ODM clear make previous HALT HOLD states harmless.
DIRM 255 0 1
ODM 255 0 1
BR HI 7 uart
BR HI 6 spi

{source('i2c_write_read_400')}

spi:
{source('spi_mode0_fifo')}

uart:
{source('uart_tx_fifo')}
"""
    assemble(text, extended=True)
    return text


if __name__ == "__main__":
    print(combined(), end="")
