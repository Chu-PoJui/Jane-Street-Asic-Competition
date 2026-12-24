# SPDX-License-Identifier: Apache-2.0
"""Exp 10B. Generate balanced programs, score glitches and schedule the replay subset."""
from pathlib import Path
from itertools import product
from timing24 import compile_text

ROOT = Path(__file__).resolve().parents[1]
BASE = "programs/uart_spi_bridge.tasm"


def vote(label, d):
    if not 1 <= d <= 5:
        raise ValueError("tap spacing must be 1..5 clocks")
    def pad(n):
        return f"DELAY {n}" if n else ""
    # First two equal: the last branch is unconditional. On disagreement
    # it is conditional on RXD. Both consume exactly one issue slot.
    return f"""sample{label}:  BR HI 0 first1_{label}
          {pad(d-1)}
          BR HI 0 tie_{label}
          {pad(d-1)}
          BR AL mosi0_{label}
first1_{label}: {pad(d-1)}
          BR LO 0 tie_{label}
          {pad(d-1)}
          BR AL mosi1_{label}
tie_{label}:    {pad(d-1)}
          BR HI 0 mosi1_{label}
mosi0_{label}:"""


def source(d):
    text = (ROOT / BASE).read_text(encoding="utf-8")
    if d == 0:
        return text
    for m in (0, 3):
        edits = [
            (f".check bit{m} 22 sample{m}",
             f".check bit{m} {22-d} sample{m}\n.check sample{m} {2*d+1} mosi0_{m} mosi1_{m}"),
            (f"ready{m}:   DELAY 5", f"ready{m}:   DELAY {5-d}" if d < 5 else f"ready{m}:"),
            (f"sample{m}:  BR HI 0 mosi1_{m}", vote(m, d))]
        for old, new in edits:
            if text.count(old) != 1:
                raise ValueError("Exp 9 bridge template changed at " + old)
            text = text.replace(old, new)
    return f"# Exp 10B. Taps at C-{d}, C and C+{d}. Load in extended mode.\n" + "\n".join(
        line.rstrip() for line in text.splitlines() if line.strip()) + "\n"


def compile_b(d):
    img = compile_text(source(d), extended=bool(d))
    if any(c['status'] != 'FIXED' for c in img.report) or len(img.words) > 128:
        raise ValueError("unscheduled program")
    return img


def vectors():
    """Every mode x bit x byte x fault exactly once. The first 32 also run at gates."""
    shapes = [('control', 0, 0)]
    shapes += [('single', a, n) for n in range(1, 7) for a in range(-6, 7)]
    shapes += [('split', -a, b) for a, b in product(range(1,6), repeat=2)]
    # A fixed small replay matrix across all spacing values, same vectors for all images.
    choose = [('control', 0, 0), ('single', 0, 1), ('single', 0, 2),
              ('single', -1, 3), ('single', -2, 3), ('single', 0, 4),
              ('single', -4, 5), ('single', 0, 6), ('single', -5, 6),
              ('single', 5, 1), ('single', -1, 1)]
    choose += [('split', -d, d) for d in range(1,6)]
    replay = [(*shape, 3*((j//2 + k) % 2), (0x55,0xAA)[(j+k)%2], (j+2*k)%8)
              for k in (0,1) for j,shape in enumerate(choose)]
    selected = set(replay)
    if len(selected) != 32:
        raise ValueError("duplicate replay case")
    return replay + [v for shape in shapes for mode, data, bit in
                     product((0,3), (0x55,0xAA), range(8))
                     if (v:=(*shape, mode,data,bit)) not in selected]


def flips(case):
    kind, a, b = case[:3]
    if kind == "single":
        return tuple(range(a, a+b))
    return (a,b) if kind == "split" else ()


def oracle(case, d):
    errors = flips(case)
    return int(sum(t in errors for t in (-d,0,d)) >= 2)
