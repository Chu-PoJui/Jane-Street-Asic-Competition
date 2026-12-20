#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Compare a PinSeq24 LibreLane run with 64b7e43. Input: extracted runs/wokwi."""
import argparse
import csv
import hashlib
import json
import math
import re
import sys
from pathlib import Path

TOP = "tt_um_pj_pinseq24"
# Action 50568695617, attempt 2. Slack in ns, reported Fmax in MHz, power in mW.
BASE = {
    "nom_slow_1p08V_125C": ("SS", 2.698564, 0.628234, 71.60, 7.164654),
    "nom_typ_1p20V_25C": ("TT", 7.749260, 0.299402, 112.15, 9.056094),
    "nom_fast_1p32V_m40C": ("FF", 9.228593, 0.112569, 169.09, 11.320290),
}
LINK = "https://github.com/Chu-PoJui/Jane-Street-Asic-Competition/actions/runs/50568695617/attempts/2"


def field(text, pattern, label):
    match = re.search(pattern, text, re.M)
    if not match:
        raise ValueError(f"Cannot find {label}")
    return match[1]


def num(token):
    value = float(token)
    if not math.isfinite(value):
        raise ValueError("Non-finite measurement")
    return value


def measure(directory):
    def report(kind):
        p = directory / (kind + ".rpt")
        text = p.read_text()
        if kind != "clock" and field(text, r"^=+\s+(\S+) Corner", p) != directory.name:
            raise ValueError(f"Corner mismatch in {p}")
        return text

    def slack(kind):
        # Include negative paths. Never assume zero when a report is absent.
        rows = re.findall(r"^\s*(\S+)\s+slack\s+\((?:MET|VIOLATED)\)", report(kind), re.M)
        if not rows:
            raise ValueError(f"No {kind} slack for {directory.name}")
        return min(map(num, rows))

    checks = report("checks")
    counts = [int(field(checks, rf"^max {name} violation count (\d+)", name))
              for name in ("fanout", "slew", "cap")]
    clock = report("clock")
    if not math.isclose(num(field(clock, r"^Period:\s+(\S+)", "period")), 16.666):
        raise ValueError("Expected 16.666 ns in clock.rpt")
    freq = num(field(clock, r"^clk\s+period_min\s*=.*?fmax\s*=\s*(\S+)", "Fmax"))
    power = num(field(report("power"), r"^Total\s+\S+\s+\S+\s+\S+\s+(\S+)", "power")) * 1000
    pins = []
    if counts[0]:
        section = re.search(r"^max fanout[ \t]*\n\s*Pin +Limit +Fanout +Slack\s*\n-+\n(.*?)(?:\n\s*\n|\Z)", checks, re.M | re.S)
        if section:
            pins = [s.strip() for s in section[1].splitlines() if "(VIOLATED)" in s]
    return counts, [slack("max"), slack("min"), freq, power], pins


def layout_stats(gds):
    # KLayout is included with tt-support-tools. Count placed cell boundaries,
    # avoiding post-fill instance area, which almost equals the core area.
    import klayout.db as kdb
    db = kdb.Layout()
    db.read(str(gds))
    top = db.top_cell()
    layer = db.find_layer(189, 4)
    if top.name != TOP or layer is None:
        raise ValueError("Unexpected top or CMOS5L boundary layer")
    area = count = buffers = 0
    for inst in top.each_inst():
        name = inst.cell.name
        if name.startswith("VIA"):
            continue
        if not name.startswith("sg13cmos5l_"):
            raise ValueError(f"Unexpected layout hierarchy: {name}")
        cell = name.removeprefix("sg13cmos5l_")
        if cell.startswith(("fill_", "decap_")):
            continue
        shapes = inst.cell.shapes(layer)
        if shapes.size() != 1:
            raise ValueError(f"Missing or ambiguous boundary for {name}")
        area += next(shapes.each()).bbox().area() * inst.size()
        count += inst.size()
        if cell.startswith("buf_"):
            buffers += inst.size()
    if not count:
        raise ValueError("Empty cell count")
    return count, area * db.dbu ** 2, buffers


def same_design():
    # Normalize line endings for WSL checkouts. Include the one approved B change.
    repo = Path(__file__).resolve().parents[1]
    files = ("info.yaml", "src/config.json", "src/tt_um_pj_pinseq24.v",
             "src/pinseq24.sv", "src/pinseq24.svh", "src/pinseq_host.sv")
    content = b"\0".join((repo / f).read_text().encode() for f in files)
    return hashlib.sha256(content).hexdigest() == "c50b7a95441f0030d5f08c3d8b8d6f003098db753a051372ddf7c7807cf3ad8f"


def compare(root):
    cfg = json.loads((root / "resolved.json").read_text())
    if cfg["DESIGN_NAME"] != TOP or cfg["PDK"] != "ihp-sg13cmos5l":
        raise ValueError("Wrong design or PDK")
    sta, = root.glob("*-openroad-stapostpnr")
    corners = {f.parent.name for f in sta.glob("*/checks.rpt")}
    if corners != set(BASE):
        raise ValueError(f"Expected three nominal-RC corners, found {sorted(corners)}")
    limit = num(cfg["MAX_FANOUT_CONSTRAINT"])
    period = num(cfg["CLOCK_PERIOD"])
    enabled = cfg["RUN_POST_GRT_DESIGN_REPAIR"] is True
    completed = len(list(root.glob("*-openroad-repairdesignpostgrt/state_out.json"))) == 1
    rows = {c: measure(sta / c) for c in BASE}
    source_ok = same_design()
    valid = source_ok and enabled and completed and limit == 8 and math.isclose(period, 16.666)
    clean = all(not any(counts) and min(values[:2]) >= 0 for counts, values, _ in rows.values())
    verdict = ("INCONCLUSIVE" if not valid else
               "TARGET MET" if clean else "TARGET MISSED")
    print(f"## PinSeq24 Experiment 0 — {verdict}\n")
    print(f"[Baseline 64b7e43]({LINK}) → this run. Post-GRT repair enabled = {enabled}, "
          f"completed = {completed}. Max fanout = {limit:g}. Clock = {period:g} ns.\n")
    if not source_ok:
        print("Inputs differ from the Experiment 0 source snapshot. Verify RTL, info.yaml and src/config.json.\n")
    print("Baseline violations per corner were 1 fanout, 0 slew, 0 cap. "
          "Check the entire design because cell names can change.\n")
    print("| PVT | Fanout / slew / cap violations | Setup ns | Hold ns | Fmax MHz | Est. power mW |")
    print("|---|---:|---:|---:|---:|---:|")
    for c, (counts, values, _) in rows.items():
        name, *base = BASE[c]
        pairs = [f"{a:.{p}f} → {b:.{p}f}" for a, b, p in zip(base, values, (6, 6, 2, 4))]
        print("|", name, "|", " / ".join(map(str, counts)), "|", " | ".join(pairs), "|")
    for c, (counts, _, pins) in rows.items():
        if counts[0]:
            print(f"\n{BASE[c][0]} fanout violations (pin, limit, actual, slack), up to 10")
            print("\n```text\n" + ("\n".join(pins[:10]) or "See checks.rpt") + "\n```")
    print("\nThe target covers these electrical checks and reported slacks only. "
          "Confirm RTL tests, gl_test and precheck separately. Power is a model estimate.\n")
    # Intermediate checks can help identify the stage introducing excess fanout.
    stages = []
    for path in sorted(root.glob("*-openroad-stamidpnr*/checks.rpt")):
        hit = re.search(r"^max fanout violation count (\d+)", path.read_text(), re.M)
        if hit:
            stages.append(f"{path.parent.name} = {hit[1]}")
    if stages:
        print("Intermediate fanout counts (estimated RC): " + ", ".join(stages) + "\n")
    final = root / "final"
    try:
        count, area, buffers = layout_stats(final / "gds" / (TOP + ".gds"))
        print(f"- Non-fill, non-decap instances: 11912 → {count}")
        print(f"- Cell boundary area excluding fill and decap (µm²): 224381.4 → {area:.1f}")
        print(f"- BUF cells including clock buffers: 1805 → {buffers}")
    except (ImportError, OSError, RuntimeError, ValueError) as error:
        print(f"- Cell statistics unavailable ({error}).")
    with (final / "metrics.csv").open(encoding="utf-8-sig") as f:
        metrics = {r[0]: r[1] for r in csv.reader(f) if len(r) >= 2}
    if "route__wirelength" in metrics:
        print(f"- Route wire length (µm): 576666 → {num(metrics['route__wirelength']):.0f}")
    return 0 if valid else 2


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, nargs="?", default=Path("runs/wokwi"))
    try:
        sys.exit(compare(parser.parse_args().root))
    except (ValueError, KeyError, OSError) as error:
        print(f"\n**INCONCLUSIVE** — {error}. Inspect GDS_logs and resolved.json.")
        sys.exit(2)
