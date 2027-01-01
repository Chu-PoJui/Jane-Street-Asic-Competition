#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Fit unlabeled integer pulse widths and emit a balanced PinSeq24 responder."""
import argparse
import json
from pathlib import Path

from timing24 import compile_text, write_image

MEASURE = "TMO 8192\nWAIT 0 RISE START 1\nWAIT 0 FALL STOP 1\nHALT RELEASE\n"


def fit(widths, margin=1):
    """Split on gaps > 3 clocks. Reject ambiguous or under-supported fits."""
    if type(margin) is not int or not 0 <= margin <= 4:
        raise ValueError("margin must be 0..4 clocks")
    if not isinstance(widths, list) or any(type(w) is not int or not 1 <= w <= 8192
                                           for w in widths):
        raise ValueError("expected a list of integer widths in 1..8192")
    groups = []
    for w in sorted(widths):
        if not groups or w - groups[-1][-1] > 3:
            groups.append([])
        groups[-1].append(w)
    if not 2 <= len(groups) <= 6:
        raise ValueError("expected 2..6 distinguishable groups")
    bands = []
    for pin, g in enumerate(groups, 1):
        if len(g) < 5 or g[-1] - g[0] > 6:
            raise ValueError("need at least five samples per group and span <= 6")
        lo, hi = g[0] - margin, g[-1] + margin
        if lo < 2 or hi > 8190:
            raise ValueError("reserve a lower reject band and fit BGEW upper threshold")
        if bands and lo <= bands[-1]["hi"] + 1:
            raise ValueError("no reject gap between expanded bands")
        bands.append(dict(pin=pin, lo=lo, hi=hi, count=len(g), minimum=g[0], maximum=g[-1]))
    return bands


def build(widths, margin=1):
    bands = fit(widths, margin)
    # Leaves alternate between an unknown interval and a known class.
    cuts = [x for b in bands for x in (b["lo"], b["hi"]+1)]
    pins = [7] + [p for b in bands for p in (b["pin"], 7)]
    labels = [f"reply{i}" for i in range(len(pins))]
    lines = [".balance @fall auto " + " ".join(labels),
             "TMO 8192", "SETIO 0xfe 0 1", "arm: WAIT 0 RISE START 1",
             "fall: WAIT 0 FALL STOP 1"]

    def branch(left, right):
        """Half-open leaf interval. Less-than falls through to the left."""
        if right-left == 1:
            lines.extend([f"{labels[left]}: OUTM 0xfe {1 << pins[left]} 3", "BR AL clear"])
            return
        mid = (left+right)//2
        lines.append(f"BGEW {cuts[mid-1]} node{mid}")
        branch(left, mid)
        lines.append(f"node{mid}:")
        branch(mid, right)

    branch(0, len(pins))
    lines.extend(["clear: OUTM 0xfe 0 1", "BR AL arm"])
    source = "\n".join(lines)+"\n"
    img = compile_text(source)
    latency = img.report[0]["target"] + 2
    if latency != 3 + len(cuts).bit_length():
        raise ValueError("unexpected tree depth")
    model = dict(bands=bands, margin=margin, thresholds=cuts, unknown_pin=7,
                 external_latency=latency, min_low=latency+4, words=len(img.words))
    return model, source, img


def export(directory, widths, margin=1):
    model, source, img = build(widths, margin)
    directory.mkdir(parents=True, exist_ok=False)
    for name, obj in (("widths", widths), ("model", model)):
        (directory/(name+".json")).write_text(json.dumps(obj, indent=2)+"\n")
    (directory/"measure.asm").write_text(MEASURE)
    (directory/"respond.tasm").write_text(source)
    write_image(img, directory/"respond")
    return model, img


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("widths", type=Path, help="JSON array of high times in clocks")
    parser.add_argument("--margin", type=int, default=1)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    try:
        model, _ = export(args.out, json.loads(args.widths.read_text()), args.margin)
        print(json.dumps(model, indent=2))
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
