# SPDX-License-Identifier: Apache-2.0
"""Select the physical implementation at build time. Runtime image mode is independent."""
import argparse
from pathlib import Path
import re

TOP_FILE = Path(__file__).resolve().parents[1] / "src/tt_um_pj_pinseq24.v"
PATTERN = re.compile(r"(?m)^(    localparam IMEM_BANKED = )([01]);$")
KINDS = ("flat", "banked")


def selected(text):
    hits = PATTERN.findall(text)
    if len(hits) != 1:
        raise ValueError("Expected one IMEM_BANKED localparam")
    return KINDS[int(hits[0][1])]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=KINDS, nargs="?")
    args = parser.parse_args()
    text = TOP_FILE.read_text()
    before = selected(text)
    if args.kind and args.kind != before:
        text = PATTERN.sub(lambda m: m[1] + str(KINDS.index(args.kind)) + ";", text)
        TOP_FILE.write_text(text)
    print("PinSeq24 128 x 24", selected(text))
