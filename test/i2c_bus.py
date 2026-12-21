# SPDX-License-Identifier: Apache-2.0
"""Single-target I2C bus, decoder and timing assertions. Top-level pads only."""

from asm24 import assemble
from fifo_host import FifoHost
from i2c24 import generate


class Bus:
    """Resolve two open-drain wires on every clock, including the DUT's own echo.

    Tagged stretch lengths are extra ticks after the controller releases SCL.
    Tag 1 is the first rising edge after START. Tags include ACK and Sr setup.
    All ACK decisions come from bytes observed on the bus.
    """

    def __init__(self, address, data, khz, nack, stretch):
        self.address, self.data = address, data
        self.nack, self.stretch = nack, dict(stretch)
        self.low, self.high, self.setup = {
            100: (320, 280, 15), 400: (90, 60, 6)
        }[khz]
        self.events = []
        self.wire = 3
        self.target_low = False
        self.pending = None
        self.start = self.fall = self.rise = self.stop = None
        self.released = None
        self.pulse = self.index = self.sent = 0
        self.sda_changed = 0
        self.phase = "idle"
        self.bits = []
        self.duration = []

    def receiving(self):
        return self.phase in ("address", "write")

    def target_bit(self):
        if len(self.bits) == 8:
            return self.receiving() and self.index != self.nack and (
                self.phase == "write" or self.value() >> 1 == self.address
            )
        if self.phase == "read":
            assert self.sent < len(self.data), "controller requested an extra byte"
            return not (self.data[self.sent] & (128 >> len(self.bits)))
        return False

    def value(self):
        return sum(bit << (7-i) for i, bit in enumerate(self.bits))

    def sample(self, sda, oe):
        # A ninth bit belongs to the receiver. A target must be free to NACK
        # even when the previous data bit was low.
        if len(self.bits) < 8:
            if self.phase == "read":
                assert not oe & 1, "controller failed to release SDA during read"
            self.bits.append(sda)
            return
        if self.receiving():
            assert not oe & 1, "controller drove the target ACK"
        value = self.value()
        self.events.append((value, sda))
        self.index += 1
        self.bits.clear()
        if self.phase == "read":
            self.sent += 1
        if sda:
            self.phase = "end"
        elif self.phase == "address":
            self.phase = "read" if value & 1 else "write"

    def step(self, t, pins):
        value, oe = pins
        assert oe & ~3 == 0 and value & oe == 0, ("not open drain", t, pins)
        if self.pending and self.pending[0] == t:
            self.target_low = self.pending[1]
            self.pending = None
        if oe & 2:
            self.released = None
        elif self.released is None:
            self.released = t
        extra = self.stretch.get(self.pulse, 0)
        held = self.released is not None and t-self.released < extra
        new = 3 & ~(oe | int(self.target_low) | (2 if held else 0))
        sda, scl = new & 1, new & 2
        changed = new ^ self.wire
        assert changed != 3, ("simultaneous SDA/SCL edges", t, self.events)
        if changed & 1:
            self.sda_changed = t
            if scl:
                # The extra setup rise before Sr or STOP is not a data bit.
                if self.events:
                    assert len(self.bits) == 1 and self.rise is not None, self.events
                    assert t - self.rise == (self.high if sda else self.low)
                if not sda:
                    assert t >= self.low and self.stop is None
                    self.events.append("Sr" if self.events else "S")
                    self.start, self.rise = t, None
                    self.phase, self.bits = "address", []
                else:
                    assert self.events
                    self.events.append("P")
                    self.stop = t
            else:
                assert t-self.fall >= 18, ("SDA hold", t, self.fall)
        if changed & 2 and not scl:
            if self.start is not None:
                assert t-self.start >= self.low
                self.start = None
            else:
                assert t-self.rise == self.high, ("SCL high", t-self.rise, self.events)
            self.pulse += 1
            self.fall = t
            # The target changes SDA 24 system clocks after SCL falls.
            self.pending = (t+24, self.target_bit())
        if changed & 2 and scl:
            assert t-self.fall == self.low+extra, ("SCL low", t-self.fall, extra)
            assert t-self.sda_changed >= self.setup, ("SDA setup", t, self.sda_changed)
            if self.rise is not None:
                self.duration.append(t-self.rise)
                assert t-self.rise == self.low+self.high+extra
            self.rise = t
            self.sample(sda, oe)
        self.wire = new
        return new


async def prepare(h, mode, address, payload, n, khz, timeout):
    source = generate(mode, address, n, khz, timeout)
    await h.program(assemble(source))
    q = FifoHost(h.send)
    assert await q.rx_level() == 0
    for byte in payload:
        assert await q.try_put(byte)
    assert await q.tx_level() == len(payload)
    return q


async def transaction(h, mode, payload=b"", data=b"", *, address=0x50,
                      khz=400, nack=None, stretch=()):
    """nack is a zero-based byte index including address bytes."""
    assert len(payload) <= 8 and (mode != "read" or not payload)
    q = await prepare(h, mode, address, payload, len(data), khz, 60000)
    bus = Bus(address, data, khz, nack, stretch)
    expected = ["S"]
    if mode != "read":
        expected += [(address*2, 0)] + [(byte, 0) for byte in payload]
    if mode == "write_read":
        expected.append("Sr")
    if data:
        expected.append((address*2+1, 0))
    consumed = len(payload)
    if nack is not None:
        pos = [i for i, event in enumerate(expected) if isinstance(event, tuple)][nack]
        expected = expected[:pos] + [(expected[pos][0], 1)]
        consumed = min(consumed, nack)
        data = b""
    else:
        expected += [(byte, int(i == len(data)-1)) for i, byte in enumerate(data)]
    expected.append("P")
    h.dut.uio_in.value = 3
    await h.run()
    for t in range((len(expected)*10+8)*(bus.low+bus.high) + sum(bus.stretch.values())):
        status = await h.tick()
        h.dut.uio_in.value = bus.step(t, h.pins())
        if status != 0x40:
            break
    assert status == 0x20, (status, bus.events)
    assert bus.events == expected, (bus.events, expected)
    assert bus.wire == 3 and h.pins()[1] == 0
    assert bus.stop is not None and t-bus.stop >= bus.low
    assert all(1 <= k <= bus.pulse for k in bus.stretch)
    assert await h.read(2, 2) == int(nack is None)
    assert await q.tx_level() == len(payload) - consumed
    assert await q.rx_level() == len(data)
    for byte in data:
        assert await q.try_get() == byte
    assert await q.try_get() is None
    h.dut._log.info("I2C %d kHz %s; wire=%s; rise intervals=%s ticks",
                    khz, mode, bus.events, sorted(set(bus.duration)))


async def stalled(h, idle_sda=False):
    """Check an occupied bus or SCL held low during the first address bit."""
    q = await prepare(h, "write", 0x3C, [0xAA], 0, 400, 48)
    h.dut.uio_in.value = 2 if idle_sda else 3
    await h.run()
    first_low = release = None
    for t in range(400):
        status = await h.tick()
        value, oe = h.pins()
        assert not (value & oe or oe & ~3)
        if idle_sda:
            assert oe == 0
        else:
            if oe & 2:
                first_low = t
            elif first_low is not None and release is None:
                release = t
                assert oe == 1  # 0x3C starts with a zero, timeout must release SDA
            h.dut.uio_in.value = (1 if first_low is not None else 3) & ~oe
        if status != 0x40:
            break
    assert status == 4 and h.pins()[1] == 0, (status, t, release)
    if not idle_sda:
        assert t-release == 48
    assert await q.rx_level() == 0 and await q.tx_level() == 1
    h.dut.uio_in.value = 3
