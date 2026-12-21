# SPDX-License-Identifier: Apache-2.0
"""Generate PinSeq24 assembly for one single-controller I2C transaction."""

import argparse
from pathlib import Path
import sys

from asm24 import assemble

MODES = ("write", "read", "write_read")


def generate(mode, address, read=0, khz=400, timeout=60000):
    """The address is unshifted. Preload the write payload into the TX FIFO."""
    if mode not in MODES:
        raise ValueError("expected write, read or write_read")
    if not 0x08 <= address <= 0x77:
        raise ValueError("expected a non-reserved 7-bit address (0x08..0x77)")
    if (mode == "write" and read != 0) or (mode != "write" and not 1 <= read <= 8):
        raise ValueError("use --read 1..8 with read or write_read only")
    if khz not in (100, 400):
        raise ValueError("expected 100 or 400 kHz at 60 MHz")
    if not 4 <= timeout <= 65536:
        raise ValueError("expected a WAIT budget of 4..65536 cycles")
    low, high = (320, 280) if khz == 100 else (90, 60)
    # SCL release to first matching WAIT is three clocks on an ideal bus.
    # Each path from that match to the next falling edge costs high-3.
    hold = 20
    lines = [
        f"# PinSeq24 I2C {mode} to 0x{address:02X}, read {read} byte(s).",
        f"# P0 SDA, P1 SCL. 60 MHz nominal, {khz} kHz. External pull-ups.",
        "# Start with empty RX. Preload write bytes only. Leave queues alone while busy.",
        "# After DONE, live RX = 1 for success, 0 for target NACK. Payload in RX FIFO.",
        f"TMO {timeout}",
        "ODM 0x03 0x03 1",
        "SETIO 0x03 0x03 1",
        "WAIT 1 HIGH NONE 1",
        f"WAIT 0 HIGH NONE {low}",
        f"PIN 0 0 {low}  # START",
    ]

    def send_byte(label, tail):
        lines.extend([
            "COUNT 8",
            f"{label}_bit:",
            f"    PIN 1 0 {hold}",
            f"    SHOUT 0 MSB {low-hold}",
            "    PIN 1 1 1",
            f"    WAIT 1 HIGH NONE {high-3-1}",
            f"    LOOP {label}_bit",
            "# Release SDA on the ninth clock and sample the target's ACK.",
            f"PIN 1 0 {hold}",
            f"PIN 0 1 {low-hold}",
            "PIN 1 1 1",
            f"WAIT 1 HIGH NONE {high-3-tail}",
            f"BR HI 0 {label}_nack",
        ])

    if mode != "read":
        lines.extend([
            f"LDI TX 0x{address << 1:02X}  # address + W",
            "BR AL w_byte",
            "w_next:",
            "PULL",
            "w_byte:",
        ])
        send_byte("w", 4)  # BR HI, BR TXNE, PULL, COUNT
        lines.append("BR TXNE w_next")
    if mode == "write_read":
        lines.extend([
            "DELAY 2  # replace PULL and COUNT",
            f"PIN 1 0 {low}  # SDA is still released",
            "PIN 1 1 1",
            f"WAIT 1 HIGH NONE {low-3}",
            f"PIN 0 0 {low}  # repeated START",
        ])
    if read:
        lines.append(f"LDI TX 0x{(address << 1) | 1:02X}  # address + R")
        send_byte("r", 3)  # BR HI, LDI, COUNT
        lines.extend([
            f"LDI TX 0x{1 << (8-read):02X}  # {read-1} ACK(s) then one NACK, MSB first",
            "receive:",
            "COUNT 8",
            "r_data:",
            f"    PIN 1 0 {hold}",
            f"    PIN 0 1 {low-hold}",
            "    PIN 1 1 1",
            f"    WAIT 1 HIGH NONE {high//2-3}",
            f"    SHIN 0 MSB {high-high//2-1}",
            "    LOOP r_data",
            f"PIN 1 0 {hold-1}",
            "PUSH",
            f"SHOUT 0 MSB {low-hold}  # controller ACK or final NACK",
            "PIN 1 1 1",
            f"WAIT 1 HIGH NONE {high-3-3}",
            "BR HI 0 ok  # read back our released SDA",
            "BR RXSPACE receive  # bound the loop even if SDA stays low",
        ])
    lines.extend(["ok:", "LDI RX 1", "BR AL stop"])
    # START cleared the live RX register. No SHIN precedes a target NACK.
    if mode != "read":
        lines.extend(["w_nack:", "DELAY 1"])
    if read:
        lines.append("r_nack:")
    lines.extend([
        "DELAY 2  # target NACK, live RX remains zero",
        "stop:",
        f"PIN 1 0 {hold}",
        f"PIN 0 0 {low-hold}",
        "PIN 1 1 1",
        f"WAIT 1 HIGH NONE {high-3}",
        "PIN 0 1 1  # STOP",
        f"WAIT 0 HIGH NONE {low}",
        "HALT RELEASE",
    ])
    source = "\n".join(lines) + "\n"
    assemble(source)  # Also enforces the physical 64-word limit.
    return source


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=MODES)
    p.add_argument("--address", required=True, type=lambda x: int(x, 0))
    p.add_argument("--read", type=int, default=0, metavar="N")
    p.add_argument("--khz", type=int, choices=(100, 400), default=400)
    p.add_argument("--timeout", type=int, default=60000, metavar="CYCLES")
    p.add_argument("-o", "--output", type=Path, help="assembly file, default stdout")
    args = p.parse_args()
    try:
        source = generate(args.mode, args.address, args.read, args.khz, args.timeout)
    except ValueError as error:
        p.error(str(error))
    if args.output:
        args.output.write_text(source, encoding="utf-8")
    else:
        sys.stdout.write(source)


if __name__ == "__main__":
    main()
