#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Host-side calibration and timing-preserving loop compilation for PinSeq24."""
import argparse
import json
from itertools import groupby
from pathlib import Path

from learn13 import capture, image, unpack

WINDOW = 256
PHASES = {4: (0,), 2: (0, 2), 1: (0, 1, 2, 3)}


class Unstable(ValueError):
    """At least one acquired byte changed on a repeated trigger."""


class NoFit(ValueError):
    """No measured spacing meets the allowed error and image budget."""


def sampler(phase):
    if phase not in range(4):
        raise ValueError("phase must be 0..3")
    # T+2+phase at P0. Keep trigger and external waveform fixed.
    return capture(4).replace("RISE NONE 1", f"RISE NONE {phase+1}")


def merge(reads, spacing):
    phases = PHASES[spacing]
    if set(reads) != set(phases):
        raise ValueError("wrong set of phase captures")
    by_phase = [unpack(reads[p]) for p in phases]
    return tuple(bit for row in zip(*by_phase) for bit in row for _ in range(spacing))


def literal(start, bit, duration):
    if duration < 1:
        raise ValueError("instruction overhead exceeds available time")
    if start:
        result = [f"SETIO 0x81 {128 + bit} {min(8,duration)}"]
        if duration > 8:
            result.append(f"DELAY {duration-8}")
        return result
    return [f"PIN 0 {bit} {duration}"]


def encode(bits):
    """Minimum words for the stated run-based, flat-loop grammar.

    A COUNT is either pre-roll or steals one clock from a preceding literal.
    LOOP executes on all iterations, including the final fall-through.
    """
    if len(bits) != WINDOW or any(x not in (0, 1) for x in bits):
        raise ValueError("exactly 256 binary levels required")
    runs = [(v, len(list(g))) for v, g in groupby(bits)]
    n = len(runs)
    flat = [line for i, (v, length) in enumerate(runs)
            for line in literal(i == 0, v, length)] + ["HALT RELEASE"]
    best = [None] * (n + 1)
    best[n] = ["HALT RELEASE"]
    for i in reversed(range(n)):
        b, t = runs[i]
        best[i] = literal(i == 0, b, t) + best[i+1]
        # Each candidate consists of an optional literal, COUNT, a repeated
        # even-length sequence of complete runs, LOOP and the best suffix.
        starts = ([0] if i == 0 else []) + ([i+1] if t >= 2 else [])
        for j in starts:
            head = [] if j == 0 else literal(i == 0, b, t-1)
            for size in range(2, (n-j)//2+1, 2):
                block = runs[j:j+size]
                if block[-1][1] < 2 or block != runs[j+size:j+2*size]:
                    continue
                body = []
                for k, (v, length) in enumerate(block):
                    body += literal(j+k == 0, v, length - int(k == size-1))
                label = f"repeat{j}"
                body[0] = label + ": " + body[0]
                body.append("LOOP " + label)
                stop = j+2*size
                while True:
                    count = (stop-j)//size
                    cost = len(head)+1+len(body)+len(best[stop])
                    if cost < len(best[i]):
                        best[i] = head + [f"COUNT {count}"] + body + best[stop]
                    if runs[stop:stop+size] != block:
                        break
                    stop += size
    return len(flat), "\n".join(best[0]) + "\n"


def candidates(first, second):
    if set(first) != set(range(4)) or set(second) != set(range(4)):
        raise ValueError("two complete calibration sweeps required")
    if first != second:
        raise Unstable("phase captures changed across sweeps")
    ref = merge(first, 1)
    rows = []
    for spacing, phases in PHASES.items():
        levels = merge({p: first[p] for p in phases}, spacing)
        flat, asm = encode(levels)
        rows.append(dict(spacing=spacing, passes=len(phases), flat=flat,
                         words=len(asm.splitlines()), loops=asm.count("LOOP "),
                         errors=sum(a!=b for a,b in zip(levels,ref)), asm=asm))
    return rows


def choose(rows, budget=128, tolerance=0):
    if not 1 <= budget <= 128 or not 0 <= tolerance <= WINDOW:
        raise ValueError("budget must be 1..128 words and tolerance 0..256 cycles")
    feasible = [r for r in rows if r["words"] <= budget and r["errors"] <= tolerance]
    if not feasible:
        raise NoFit("no valid schedule; no replay image emitted")
    return min(feasible, key=lambda r: (r["passes"], r["errors"], r["words"]))


def compile_fresh(first, fresh, choice):
    spacing = choice["spacing"]
    bits = merge(fresh, spacing)
    if any(data != first[p] for p, data in fresh.items()):
        raise Unstable("selected capture disagrees with calibration")
    _, asm = encode(bits)
    if asm != choice["asm"]:
        raise ValueError("capture/replay inconsistency")
    return asm, image(asm)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("sweeps", type=Path, help="JSON with two arrays of four FIFO hex strings")
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--budget", type=int, default=128)
    p.add_argument("--tolerance", type=int, default=0, help="explicit opt-in, cycle mismatches per 256 clocks")
    a = p.parse_args()
    first, second = [{i: bytes.fromhex(s) for i,s in enumerate(arr)}
                     for arr in json.loads(a.sweeps.read_text())]
    rows = candidates(first, second)
    selected = choose(rows, a.budget, a.tolerance)
    a.out.mkdir(parents=True, exist_ok=False)
    for phase in PHASES[selected["spacing"]]:
        (a.out/f"capture{phase}.asm").write_text(sampler(phase))
    (a.out/"replay.asm").write_text(selected["asm"])
    (a.out/"replay.bin").write_bytes(image(selected["asm"]))
    (a.out/"selection.json").write_text(json.dumps(selected, indent=2)+"\n")
    print({k:v for k,v in selected.items() if k!="asm"})


if __name__ == "__main__":
    main()
