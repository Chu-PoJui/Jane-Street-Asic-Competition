#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Run the portable host against the actual RTL, using only top-level signals."""
import subprocess
import tempfile
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "host"), str(ROOT / "tools")]
from pinseq_host import Host, TimeoutErrorCompat
from asm24 import assemble


def check(condition, message):
    if not condition:
        raise AssertionError(message)


def binary(text, extended=False):
    return b"".join(w.to_bytes(3, "little") for w in assemble(text, extended=extended))


class Sim:
    def __init__(self, executable):
        self.proc = subprocess.Popen(["vvp", str(executable)], stdin=subprocess.PIPE,
                                     stdout=subprocess.PIPE, text=True, bufsize=1)
        self.ui = self.pins = self.rst = 0
        self.trace = []
        self.stall = False
        self.loopback = False

    def write_ui(self, value):
        self.ui = value

    def read_uo(self):
        return self.trace[-1][0]

    def settle(self):
        if self.stall:
            return
        if self.loopback and self.trace:
            self.pins = self.trace[-1][1] & self.trace[-1][2]
        self.proc.stdin.write(f"{self.rst:x} {self.ui:02x} {self.pins:02x}\n")
        self.proc.stdin.flush()
        line = self.proc.stdout.readline()
        check(bool(line), "simulation ended early")
        self.trace.append(tuple(int(s,16) for s in line.split()))

    def reset(self):
        self.stall = False
        self.ui = self.rst = 0
        for _ in range(4):
            self.settle()
        self.rst = 1
        for _ in range(4):
            self.settle()

    def close(self):
        self.proc.stdin.close()
        self.proc.wait(timeout=5)


def raises(call, error):
    try:
        call()
    except error:
        return
    raise AssertionError("expected " + error.__name__)


def main():
    with tempfile.TemporaryDirectory(prefix="pinseq-host-") as work:
        exe = Path(work) / "sim"
        subprocess.run(["iverilog", "-g2012", "-I", str(ROOT/"src"),
                        "-s", "tb_host_loader", "-o", str(exe),
                        *map(str, [ROOT/"src"/n for n in
                          ("tt_um_pj_pinseq24.v","pinseq24.sv","pinseq_host.sv","pinseq_fifo8.sv")]),
                        str(ROOT/"test/tb_host_loader.sv")], check=True)
        sim = Sim(exe)
        try:
            sim.reset()
            h = Host(sim, max_polls=20)
            # Exact duration words and external pad values.
            duration = binary((ROOT/"programs/duration.asm").read_text())
            check(duration.hex()=="0b0828020810010000","duration encoding")
            check(h.load_binary(duration)==3,"legacy load")
            i = len(sim.trace)
            h.start()
            check(h.wait_done()==2,"terminal PC")
            pad = [(v&1,oe&1) for _,v,oe in sim.trace[i:]]
            hi = [n for n,x in enumerate(pad) if x==(1,1)]
            check(len(hi)==4 and hi[-1]-hi[0]==3,"pin high exactly four cycles")
            check(pad[-1]==(0,1),"HALT HOLD")
            # Invalid image length must not destroy the running image or state.
            raises(lambda:h.load_binary(b'\x00'),ValueError)
            check(h.status()["done"], "invalid image changed state")
            # Extended image with upper bank control transfer and all locations loaded.
            image = binary("BR AL upper\n"+"DELAY 1\n"*126+"upper: HALT RELEASE\n",True)
            check(h.load_binary(image,extended=True)==128,"extended load")
            check(h.read_page(10)==0,"partial count")
            h.start()
            check(h.wait_done()==127,"upper bank address")
            # Bidirectional queue transfer using eight distinct bytes, plus full/empty.
            sim.loopback = True
            program=binary("SETIO 1 0 1\nCOUNT 8\nagain: PULL\n"+
                           ("SHOUT 0 LSB 3\nSHIN 0 LSB 1\n"*8)+
                           "PUSH\nLOOP again\nHALT RELEASE")
            h.load_binary(program)
            for v in range(8):
                check(h.push_tx(v),"TX push")
            check(not h.push_tx(99),"full TX rejection")
            h.start()
            h.wait_done()
            check(h.read_page(11)==0 and h.read_page(12)==8,"queue levels")
            check([h.pop_rx() for _ in range(8)]==list(range(8)),"RX snapshots and FIFO order")
            check(h.pop_rx() is None,"empty RX")
            # Payload nibble order is checked via START's staged value and pin serial waveform.
            serial=binary("SETIO 1 0 1\nCOUNT 8\nbit: SHOUT 0 LSB 2\nLOOP bit\nHALT RELEASE")
            h.load_binary(serial)
            h.stage_tx(0x96)
            i=len(sim.trace);h.start();h.wait_done()
            driven=[v&1 for _,v,oe in sim.trace[i:] if oe&1]
            # Initial SETIO and COUNT drive two low cycles, then each bit spans three cycles.
            check(driven==[0,0]+[b for j in range(8) for b in [(0x96>>j)&1]*3],"TX shift / data order")
            # Fault retains earlier RX, rejects START until CLEAR, releases OE.
            h.load_binary(binary("LDI RX 0x37\nPUSH\nSETIO 1 1 1\nPULL\nHALT RELEASE"))
            raises(lambda:(h.start(),h.wait_done()),RuntimeError)
            check(h.status()["fault"]==9 and sim.trace[-1][2]==0,"fault and OE")
            check(h.pop_rx()==0x37,"committed response survives fault")
            h.clear()
            check(h.status()=={"busy":False,"done":False,"host_error":False,"fault":0},"clear")
            # ACK timeout: no duplicate retry; explicit hardware reset starts a new session.
            sim.stall=True
            raises(lambda:h.command(0),TimeoutErrorCompat)
            raises(lambda:h.command(0),RuntimeError)
            sim.reset()
            h=Host(sim)
            check(h.status()["fault"]==0,"reset recovery")
            print("HOST LOADER PASS: legacy/128-word load, GPIO duration, TX and RX, fault retention, ACK timeout/reset")
        finally:
            sim.close()

if __name__=="__main__":
    main()
