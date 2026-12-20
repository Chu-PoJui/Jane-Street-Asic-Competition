# SPDX-License-Identifier: Apache-2.0
"""PinSeq24 queue operations. Supply async send(command, nibble) -> 7 reply bits.

Use a single owner for the host port. Each command must complete its REQ/ACK
handshake before another starts. For a synchronous host, remove async/await.
"""


class FifoHost:
    def __init__(self, send):
        self.send = send

    async def tx_level(self):
        return await self.send(6, 11)

    async def rx_level(self):
        return await self.send(6, 12)

    async def try_put(self, byte):
        """Return True if queued. A full queue leaves the byte in staging."""
        if not 0 <= byte <= 255:
            raise ValueError("expected an unsigned byte")
        await self.send(2, byte & 15)
        await self.send(3, byte >> 4)
        return await self.send(7, 1) == 1

    async def try_get(self):
        """Pop once, then read a stable snapshot. None means empty."""
        if await self.send(7, 2) != 1:
            return None
        low = await self.send(6, 13)
        high = await self.send(6, 14)
        return low | (high << 4)
