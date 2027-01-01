#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Build finite-window waveform acquisition and captured-data replay programs."""
import argparse
from itertools import groupby
from pathlib import Path
from asm24 import assemble

SAMPLES = 64
MIN_PERIOD = 2
MAX_PERIOD = 4096

def validate_period(period):
    if not isinstance(period, int) or not MIN_PERIOD <= period <= MAX_PERIOD:
        raise ValueError("sample spacing must be 2..4096 clocks")

def capture(period, *, timeout=128):
    """Trigger P1 rising; P0 input; P7 high during capture. Eight FIFO bytes."""
    validate_period(period)
    if not 1 <= timeout <= 65536:
        raise ValueError("timeout must be 1..65536")
    lines = [f"TMO {timeout}"]
    if period >= 3:
        lines += ["COUNT 8"]
    lines += ["WAIT 1 RISE NONE 1", "SETIO 0x80 0x80 1"]
    # Each SHIN samples on its issue edge. PUSH costs 1, LOOP costs 1.
    if period == 2:
        for _ in range(8):
            lines += ["SHIN 0 LSB 2"] * 7 + ["SHIN 0 LSB 1", "PUSH"]
    else:
        lines += [f"byte: SHIN 0 LSB {period}"]
        lines += [f"SHIN 0 LSB {period}"] * 6
        lines += [f"SHIN 0 LSB {period-2}", "PUSH", "LOOP byte"]
    lines += ["HALT RELEASE"]
    return "\n".join(lines) + "\n"

def unpack(payload):
    """First chronological sample is bit 0 of the first byte."""
    if len(payload) != 8:
        raise ValueError("expected exactly eight captured bytes")
    return [(b >> bit) & 1 for b in payload for bit in range(8)]

def replay(payload, period):
    """Run-length encode only the received samples, no source/protocol metadata."""
    validate_period(period)
    samples = unpack(payload)
    lines = []
    for index, (bit, group) in enumerate(groupby(samples)):
        clocks = sum(1 for _ in group) * period
        if index == 0:
            # Start P7 marker and data together.
            n = min(8, clocks)
            lines.append(f"SETIO 0x81 {0x80|bit:#04x} {n}")
        else:
            n = min(4096, clocks)
            lines.append(f"PIN 0 {bit} {n}")
        clocks -= n
        while clocks:
            n = min(65536, clocks)
            lines.append(f"DELAY {n}")
            clocks -= n
    lines.append("HALT RELEASE")
    return "\n".join(lines) + "\n"

def image(text):
    words = assemble(text, extended=True)
    return b"".join(word.to_bytes(3, "little") for word in words)

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=["capture", "replay"])
    p.add_argument("--period", required=True, type=int)
    p.add_argument("--hex", help="eight bytes as 16 hex digits in FIFO order")
    p.add_argument("--out", required=True, type=Path, help="assembly output")
    args = p.parse_args()
    if args.mode == "capture":
        if args.hex is not None:
            p.error("capture does not accept --hex")
        asm = capture(args.period)
    else:
        if args.hex is None:
            p.error("replay requires --hex")
        asm = replay(bytes.fromhex(args.hex), args.period)
    data = image(asm)
    args.out.write_text(asm)
    args.out.with_suffix(".bin").write_bytes(data)
    print(f"{len(data)//3} words; extended mode required for >64 words")

if __name__ == "__main__":
    main()
