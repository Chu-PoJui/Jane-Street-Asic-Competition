#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check a user-assembled Exp 8D image against a digital peer on the RTL pins."""
import argparse
from pathlib import Path
import subprocess
import tempfile
from check_host_loader import ROOT, Sim, Host, check


class Peer(Sim):
    """ACK each rising request, supply one reply bit, log setup intervals."""
    def __init__(self, exe, reply):
        super().__init__(exe)
        self.reply = reply
        self.observed = []
        self.last_data = None
        self.data_edge = 0
        self.req = False

    def settle(self):
        super().settle()
        _, pins, oe = self.trace[-1]
        if oe == 0:
            return
        check(oe == 0x1f, "expected only P0..P4 driven")
        req, data = bool(pins & 16), pins & 15
        if data != self.last_data:
            check(not self.req and not req, "data changed with REQ asserted")
            self.last_data, self.data_edge = data, len(self.trace)
        if req and not self.req:
            i = len(self.observed)
            check(i < 8, "extra request")
            self.observed.append((data, len(self.trace) - self.data_edge))
            self.pins = 0x20 | (((self.reply >> i) & 1) << 6)
        elif not req:
            self.pins = 0
        self.req = req


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("image", type=Path)
    ap.add_argument("symbols", help="eight expected hex digits, in wire order")
    ap.add_argument("--setup", type=int, required=True, choices=range(2, 9))
    ap.add_argument("--reply", type=lambda x: int(x, 0), default=0x96)
    a = ap.parse_args()
    if len(a.symbols) != 8 or any(c not in '0123456789abcdefABCDEF' for c in a.symbols):
        ap.error("expected eight hex digits")
    if not 0 <= a.reply < 256:
        ap.error("reply must fit one byte")
    image = a.image.read_bytes()
    with tempfile.TemporaryDirectory() as d:
        exe = Path(d) / "sim"
        names = ("tt_um_pj_pinseq24.v", "pinseq24.sv", "pinseq_host.sv", "pinseq_fifo8.sv")
        subprocess.run(["iverilog", "-g2012", "-I", str(ROOT / "src"),
                        "-s", "tb_host_loader", "-o", str(exe),
                        *(str(ROOT / "src" / n) for n in names),
                        str(ROOT / "test/tb_host_loader.sv")], check=True)
        sim = Peer(exe, a.reply)
        try:
            sim.reset()
            host = Host(sim)
            words = host.load_binary(image)
            host.start()
            host.wait_done(max_polls=1000)
            actual = "".join(f"{v:x}" for v, _ in sim.observed)
            check(actual == a.symbols.lower(), f"observed symbols {actual}")
            check(not sim.req and sim.trace[-1][2] == 0x1f, "expected HALT HOLD with REQ low")
            previous = 0
            for i, (v, stable) in enumerate(sim.observed):
                # No visible update for consecutive equal symbols or a leading zero.
                check(stable >= a.setup and (v == previous or stable == a.setup),
                      f"symbol {i}: observed {stable} stable clocks")
                previous = v
            rx = host.pop_rx()
            check(rx == a.reply and host.pop_rx() is None, "unexpected RX data/count")
            print(f"PASS | {words} words | symbols={actual} | setup>={a.setup} clocks | RX=0x{rx:02x}")
        finally:
            sim.close()


if __name__ == "__main__":
    main()
