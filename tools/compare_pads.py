# SPDX-License-Identifier: Apache-2.0
"""Compare an RTL and a functional gate trace from the same PinSeq24 test run.

Requires GTKWave's fst2vcd. Sample settled top-level pins at each falling edge
with reset deasserted. Times are integer picoseconds in the supplied testbench.
"""

import argparse
from itertools import zip_longest
import subprocess

PINS = ("clk", "rst_n", "ena", "ui_in", "uio_in", "uo_out", "uio_out", "uio_oe")


def samples(lines):
    """Read Icarus FST exported by fst2vcd. Ignore all scopes below tb."""
    ids = {}
    depth = 0
    for line in lines:
        fields = line.split()
        if not fields:
            continue
        if fields[0] == b"$scope":
            depth += 1
        elif fields[0] == b"$upscope":
            depth -= 1
        elif fields[0] == b"$var" and depth == 1:
            name = fields[4].decode()
            if name in PINS:
                ids[fields[3]] = name
        elif fields[0] == b"$enddefinitions":
            break
    if set(ids.values()) != set(PINS):
        raise ValueError("incomplete testbench port list")
    levels = {}
    stamp, falling = None, False
    scalar_limit = max(map(len, ids)) + 2
    # Consume all changes at a timestamp before taking the sample.
    for line in lines:
        # Skip cell-level scalar IDs longer than every top-level ID.
        if len(line) > scalar_limit and line[0] not in b"#b":
            continue
        if line.startswith(b"#"):
            if falling and levels.get("rst_n") == b"1":
                yield (stamp,) + tuple(int(levels[p], 2) for p in PINS[2:])
            stamp, falling = int(line[1:]), False
        elif line.startswith(b"b"):
            bits, key = line[1:].split()
            if key in ids:
                levels[ids[key]] = bits
        elif line[:1] in (b"0", b"1", b"x", b"z"):
            key = line[1:].strip()
            if key in ids:
                pin = ids[key]
                if pin == "clk" and levels.get(pin) == b"1" and line[0:1] == b"0":
                    falling = True
                levels[pin] = line[0:1]
    if falling and levels.get("rst_n") == b"1":
        yield (stamp,) + tuple(int(levels[p], 2) for p in PINS[2:])


def trace(path):
    with subprocess.Popen(["fst2vcd", "-f", str(path)], stdout=subprocess.PIPE) as proc:
        yield from samples(proc.stdout)
        if proc.wait():
            raise RuntimeError(f"fst2vcd failed on {path}")


def compare(rtl, gate):
    count = 0
    for a, b in zip_longest(rtl, gate):
        if a != b:
            raise ValueError(f"sample {count} {('ps',) + PINS[2:]} RTL {a} gate {b}")
        count += 1
    if not count:
        raise ValueError("no falling edges outside reset")
    return count


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("rtl")
    p.add_argument("gate")
    args = p.parse_args()
    print(compare(trace(args.rtl), trace(args.gate)), "matching samples outside reset")
