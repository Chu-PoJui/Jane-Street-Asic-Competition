#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Compile the framed successor code for the frozen PinSeq24 instruction set."""
import argparse
import json
from pathlib import Path

from learn15 import fit
from learn13 import image

SYNC = 96


def compile_pair(widths):
    bands = fit(widths)
    k = len(bands)
    if bands[-1]["hi"] >= SYNC:
        raise ValueError("expanded data band intersects the reserved sync range")
    lines = ["TMO 8192", "SETIO 0xfe 0 1"]

    def wait(label):
        lines.extend([f"{label}: WAIT 0 RISE START 1", "WAIT 0 FALL STOP 1",
                      f"BGEW {SYNC} first"])

    wait("seek")
    lines.append("BR AL seek")
    wait("first")
    # The first symbol selects a distinct WAIT site, so the PC stores the class.
    for b in reversed(bands):
        lines.extend([f"BGEW {b['hi']+1} bad", f"BGEW {b['lo']} check{b['pin']}"])
    lines.append("BR AL bad")
    for i, b in enumerate(bands):
        nxt = bands[(i+1) % k]
        wait(f"check{b['pin']}")
        lines.extend([f"BGEW {nxt['hi']+1} pad", f"BGEW {nxt['lo']} ok{b['pin']}",
                      "OUTM 0xfe 128 3", "BR AL clear",
                      f"ok{b['pin']}: OUTM 0xfe {1 << b['pin']} 3", "BR AL clear"])
    # Bad first widths still consume a second symbol unless a marker restarts us.
    wait("bad")
    lines.extend(["DELAY 1", "pad: DELAY 1", "OUTM 0xfe 128 3", "BR AL clear",
                  "clear: OUTM 0xfe 0 1", "BR AL seek"])
    source = "\n".join(lines)+"\n"
    blob = image(source)
    model = dict(bands=bands, sync_first=SYNC, unknown_pin=7,
                 words=len(blob)//3, extended=len(blob)>192,
                 low_clocks=max(10, 2*k+3), latency=6, reply_clocks=4,
                 pairs=[[p, p % k + 1] for p in range(1, k+1)])
    return source, blob, model


def export(widths, out):
    source, blob, model = compile_pair(widths)
    out.mkdir(parents=True, exist_ok=False)
    (out/"pair.asm").write_text(source)
    (out/"pair.bin").write_bytes(blob)
    (out/"model.json").write_text(json.dumps(model, indent=2)+"\n")
    return model


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("widths", type=Path, help="unlabeled training widths in clocks")
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    try:
        print(json.dumps(export(json.loads(args.widths.read_text()), args.out), indent=2))
    except (OSError, ValueError) as exc:
        p.error(str(exc))
