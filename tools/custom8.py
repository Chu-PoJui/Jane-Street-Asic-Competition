# SPDX-License-Identifier: Apache-2.0
"""Encode an eight-symbol request/acknowledge example for a fixed PinSeq24."""
import argparse
from asm24 import assemble


def source(symbols, setup):
    if len(symbols) != 8 or any(type(n) is not int or not 0 <= n <= 15 for n in symbols):
        raise ValueError("expected eight nibbles")
    if type(setup) is not int or not 2 <= setup <= 8:
        raise ValueError("setup must be 2..8 clocks")
    lines = ["# P3..0 data, P4 request, P5 acknowledge, P6 response.",
             "# Await ACK low, present each symbol, collect one bit per reply.",
             "SETIO 0x1f 0 1", "TMO 256", "WAIT 5 LOW NONE 1"]
    for n in symbols:
        lines.extend([f"OUTM 15 {n} {setup}", "PIN 4 1 1", "WAIT 5 HIGH NONE 1",
                      "SHIN 6 LSB 1", "PIN 4 0 1", "WAIT 5 LOW NONE 1"])
    lines += ["PUSH", "HALT HOLD", ""]
    text = "\n".join(lines)
    assemble(text)
    return text


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("nibbles", help="eight hexadecimal digits in wire order")
    p.add_argument("--setup", type=int, default=4)
    a = p.parse_args()
    try:
        print(source([int(c, 16) for c in a.nibbles], a.setup), end="")
    except ValueError as exc:
        p.error(str(exc))
