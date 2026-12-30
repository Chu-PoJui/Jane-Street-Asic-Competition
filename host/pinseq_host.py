# SPDX-License-Identifier: Apache-2.0
"""Portable blocking PinSeq24 host transactions (CPython / MicroPython).

Transport provides write_ui(byte), read_uo() and settle(). settle must allow
at least one ASIC clock and guarantee bundled payload/reply setup time.
One caller owns the channel. After any transport exception reset the ASIC
and construct a new Host. No implicit retry of a possibly consumed request.
"""

class Host:
    def __init__(self, transport, max_polls=1000):
        if max_polls < 1:
            raise ValueError("max_polls must be positive")
        self.io = transport
        self.max_polls = max_polls
        self.req = 0
        self.usable = False
        self.io.write_ui(0)
        self.io.settle()
        if self.io.read_uo() != 0:
            raise RuntimeError("expected reset status and ACK = 0; reset with REQ low")
        self.usable = True

    def command(self, cmd, data=0):
        if not self.usable:
            raise RuntimeError("reset required after uncertain transaction")
        if not isinstance(cmd, int) or not 0 <= cmd <= 7:
            raise ValueError("command must be 0..7")
        if not isinstance(data, int) or not 0 <= data <= 15:
            raise ValueError("data must be 0..15")
        try:
            if (self.io.read_uo() >> 7) != self.req:
                raise RuntimeError("unexpected ACK; reset required")
            payload = (cmd << 4) | data
            self.io.write_ui((self.req << 7) | payload)
            self.io.settle()
            self.req ^= 1
            self.io.write_ui((self.req << 7) | payload)
            for _ in range(self.max_polls):
                self.io.settle()
                if (self.io.read_uo() >> 7) == self.req:
                    self.io.settle()
                    reply = self.io.read_uo()
                    if (reply >> 7) != self.req:
                        raise RuntimeError("ACK changed before reply capture")
                    return reply & 0x7f
            raise TimeoutErrorCompat("ACK timeout; transaction may have executed")
        except Exception:
            self.usable = False
            raise

    def status(self):
        value = self.command(0)
        return {"busy": bool(value & 64), "done": bool(value & 32),
                "host_error": bool(value & 16), "fault": value & 15}

    def read_page(self, page):
        return self.command(6, page)

    def clear(self):
        """Explicit destructive operation: discard image, queues and fault state."""
        self.command(5)
        self.require_ok()

    def require_ok(self):
        s = self.status()
        if s["host_error"] or s["fault"]:
            raise RuntimeError("PinSeq24 fault/status: " + str(s))
        return s

    def load_binary(self, data, extended=False):
        """Validate before CLEAR; then invalidate and replace the whole image."""
        data = bytes(data)
        limit = 128 if extended else 64
        if len(data) % 3 or not 3 <= len(data) <= limit * 3:
            raise ValueError("expected 1..%d complete 24-bit words" % limit)
        # CLEAR is deliberately explicit in this API's documentation.
        self.clear()
        if extended and self.command(7, 3) != 1:
            raise RuntimeError("extended capacity rejected")
        for byte in data:
            self.command(1, byte & 15)
            self.command(1, byte >> 4)
        self.require_ok()
        if self.read_page(10) != 0:
            raise RuntimeError("partial instruction remains after load")
        return len(data) // 3

    def stage_tx(self, byte):
        if not isinstance(byte, int) or not 0 <= byte <= 255:
            raise ValueError("TX byte outside 0..255")
        self.command(2, byte & 15)
        self.command(3, byte >> 4)

    def push_tx(self, byte):
        self.stage_tx(byte)
        ok = self.command(7, 1)
        self.require_ok()
        return ok == 1

    def pop_rx(self):
        ok = self.command(7, 2)
        if ok != 1:
            return None
        # Snapshot is stable until the next successful pop or CLEAR.
        return self.read_page(13) | (self.read_page(14) << 4)

    def start(self):
        self.command(4)
        self.require_ok()

    def wait_done(self, max_polls=10000):
        """Only for finite programs; service queues explicitly while running."""
        for _ in range(max_polls):
            s = self.require_ok()
            if s["done"] and not s["busy"]:
                return self.read_page(1)
        raise TimeoutErrorCompat("program still running; no automatic CLEAR")

    def elapsed(self):
        """Read live nibbles only when execution cannot update elapsed."""
        if self.status()["busy"]:
            raise RuntimeError("read elapsed after execution stops")
        return sum(self.read_page(i + 4) << (4 * i) for i in range(6))


class TimeoutErrorCompat(RuntimeError):
    """RuntimeError subclass available on CPython and MicroPython."""
