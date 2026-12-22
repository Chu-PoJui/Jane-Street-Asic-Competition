#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Compare a finished Tiny Tapeout run against the 6194070 post-route reports."""
import argparse
import csv
import json
import re
from collections import Counter
from pathlib import Path
import sys

from fanout_report import TOP, applied_fanout, measure, num
from select_imem import TOP_FILE, selected

RUN = "https://github.com/Chu-PoJui/Jane-Street-Asic-Competition/actions/runs/50737567878"
# setup ns, hold ns, clock-report Fmax MHz, estimated power mW
REFERENCE = {
    "nom_slow_1p08V_125C": ("SS", 0.335975, 0.618520, 61.24, 7.9290),
    "nom_typ_1p20V_25C": ("TT", 6.267115, 0.293232, 96.16, 10.0151),
    "nom_fast_1p32V_m40C": ("FF", 8.912946, 0.101274, 144.63, 12.4991),
}


def wire_limit(cfg, grt):
    """Match the applied post-route-estimate repair setting to the resolved config."""
    limit = num(cfg["GRT_DESIGN_REPAIR_MAX_WIRE_LENGTH"])
    if limit > 0:
        log = (grt / "openroad-repairdesignpostgrt.log").read_text()
        commands = re.findall(r"^\+ repair_design\b.*?-max_wire_length\s+(\S+)", log, re.M)
        if not commands or any(num(v) != limit for v in commands):
            raise ValueError("Cannot confirm applied post-GRT repair wire length")
    return limit


def show_status(rows, timing_ok):
    def status(ok):
        return "PASS" if ok else "FAIL"

    print(f"**Timing {status(timing_ok)}** · "
          f"**Slew {status(all(c[1] == 0 for _, c, *_ in rows))}** · "
          f"**Capacitance {status(all(c[2] == 0 for _, c, *_ in rows))}** · "
          f"**Fanout {status(all(c[0] == 0 for _, c, *_ in rows))}**\n")


def cts_distance(root, cfg):
    """Verify that the CTS command actually received the requested distance."""
    distance = num(cfg["CTS_DISTANCE_BETWEEN_BUFFERS"])
    if root.resolve() == TOP_FILE.parents[1] / "runs/wokwi":
        source = json.loads(TOP_FILE.with_name("config.json").read_text())
        if distance != num(source.get("CTS_DISTANCE_BETWEEN_BUFFERS", 0)):
            raise ValueError("Source and resolved CTS distances disagree")
    if not distance:
        return 0
    cts, = root.glob("*-openroad-cts")
    if (not cfg["RUN_CTS"] or not (cts / "state_out.json").is_file()
            or applied_fanout(cts) != 7):
        raise ValueError("Expected completed CTS with fanout constraint 7")
    log = (cts / "openroad-cts.log").read_text()
    commands = re.findall(r"^\+ clock_tree_synthesis\b(.*)$", log, re.M)
    if not commands or any([num(x) for x in re.findall(
            r"(?:^|\s)-distance_between_buffers\s+(\S+)", cmd)] != [distance] for cmd in commands):
        raise ValueError("Cannot verify -distance_between_buffers in the CTS log")
    return distance


def show_3f(rows, timing_ok, slacks, area, length, distance):
    """Count every violation. Use clock-buffer names only for diagnostics."""
    print("### 3F compared with [3E 8fa7bf5]"
          "(https://github.com/Chu-PoJui/Jane-Street-Asic-Competition/actions/runs/50954297955)\n")
    show_status(rows, timing_ok)
    print(f"Verified CTS buffer distance {distance:g} µm. 3E used automatic spacing.\n")
    print("| Corner | Clock buffer fanout | Other fanout | Slew | Cap |")
    print("|---|---:|---:|---:|---:|")
    for name, (fanout, slew, cap), _, _, pins in rows:
        if len(pins) == fanout:
            clocks = sum(pin.startswith("clkbuf_") for pin in pins)
            split = f"8 → {clocks} | 0 → {fanout - clocks}"
        else:
            split = f"unknown | {fanout} total (incomplete pin list)"
        print(f"| {name} | {split} | 0 → {slew} | 0 → {cap} |")
    print("\nCounts are violating pins per corner. The clock column uses the "
          "`clkbuf_` prefix. All fanout violations count toward the result.\n")
    print(f"SS setup +0.486343 → {slacks['SS'][0]:+.6f} ns. "
          f"FF hold +0.074887 → {slacks['FF'][1]:+.6f} ns.\n")
    print(f"Standard-cell area {100*(area/433108-1):+.2f}%. "
          f"Routed wire length {100*(length/1314157-1):+.2f}%.\n")


def show_3e(rows, timing_ok, slacks, area, length):
    """Keep the slew experiment distinct from full electrical signoff."""
    print("### 3E compared with [3D e625cdbe]"
          "(https://github.com/Chu-PoJui/Jane-Street-Asic-Competition/actions/runs/50883440106)\n")
    show_status(rows, timing_ok)
    print("Post-GRT wire-length setting 650 → 400 µm. Counts cover the entire design.\n")
    print("| Corner | Slew violations | Cap violations | Fanout violations |")
    print("|---|---:|---:|---:|")
    for name, (fanout, slew, cap), *_ in rows:
        old_slew = 2 if name == "SS" else 0
        print(f"| {name} | {old_slew} → {slew} | 0 → {cap} | 10 → {fanout} |")
    print(f"\nSS setup +0.375413 → {slacks['SS'][0]:+.6f} ns. "
          f"FF hold +0.114377 → {slacks['FF'][1]:+.6f} ns.\n")
    print(f"Standard-cell area {100*(area/429229-1):+.2f}%. "
          f"Routed wire length {100*(length/1309161-1):+.2f}%.\n")


def show_ss_paths(directory, total):
    if not total:
        return
    starts = Counter()
    paths = (directory / "max.rpt").read_text().split("Startpoint: ")[1:]
    for path in paths:
        if re.search(r"slack\s+\(VIOLATED\)", path):
            starts[path.split()[0]] += 1
    n = sum(starts.values())
    print(f"\nSS max.rpt has {n} failing paths. STA reports {total} violating endpoints.")
    if starts:
        print("\nMost frequent launch points among those paths\n\n" +
              ", ".join(f"`{pin}` ({count})" for pin, count in starts.most_common(5)))


def show_electrical(directory, name):
    report = (directory / "checks.rpt").read_text()
    for kind in ("slew", "capacitance"):
        table = re.search(rf"^max {kind}[ \t]*\n(.*?)(?:\n\s*\n|\Z)", report, re.M | re.S)
        if table:
            bad = [s.strip() for s in table[1].splitlines() if "(VIOLATED)" in s]
            if bad:
                print(f"\n{name} max {kind}, first 12 pins (limit, actual, slack)\n\n```text\n"
                      + "\n".join(bad[:12]) + "\n```")


def report(root, variant):
    cfg = json.loads((root / "resolved.json").read_text())
    with (root / "final/metrics.csv").open(encoding="utf-8-sig") as f:
        m = {r[0]: r[1] for r in csv.reader(f) if len(r) == 2}
    sta, = root.glob("*-openroad-stapostpnr")
    gpl, = root.glob("*-openroad-repairdesignpostgpl")
    grt, = root.glob("*-openroad-repairdesignpostgrt")
    if {p.parent.name for p in sta.glob("*/checks.rpt")} != set(REFERENCE):
        raise ValueError("Expected SS, TT and FF nominal RC reports")
    if cfg["DESIGN_NAME"] != TOP or cfg["PDK"] != "ihp-sg13cmos5l":
        raise ValueError("Unexpected top or process")
    files = {Path(f).name for f in cfg["VERILOG_FILES"]}
    if files != {TOP + ".v", "pinseq_host.sv", "pinseq_fifo8.sv", "pinseq24.sv"}:
        raise ValueError("Check VERILOG_FILES")
    seq = num(m["design__instance__count__class:sequential_cell"])
    if seq < 3072:
        raise ValueError(f"Only {seq:g} sequential cells. Verify the 128-word FF build and artifact.")
    if cfg["CLOCK_PORT"] != "clk" or num(cfg["CLOCK_PERIOD"]) != 16.666:
        raise ValueError("Expected clk at 16.666 ns")
    if (cfg["RUN_POST_GRT_DESIGN_REPAIR"] is not True or not (grt / "state_out.json").is_file()
            or num(cfg["MAX_FANOUT_CONSTRAINT"]) != 10
            or [applied_fanout(d) for d in (gpl, grt)] != [7, 7]
            or any(applied_fanout(sta / c) != 10 for c in REFERENCE)):
        raise ValueError("Expected completed post-GRT repair and applied fanout 7/7 then 10/10/10")
    limit = wire_limit(cfg, grt)
    timing_on = cfg["RUN_POST_GRT_RESIZER_TIMING"]
    if timing_on:
        step, = root.glob("*-openroad-resizertimingpostgrt")
        if not (step / "state_out.json").is_file():
            raise ValueError("Missing post-GRT timing repair output")
        if applied_fanout(step) != 7:
            raise ValueError("Expected fanout 7 during post-GRT timing repair")
    violations = {}
    rows = []
    slacks = {}
    timing_ok = True
    for corner, (name, *base) in REFERENCE.items():
        counts, data, pins = measure(sta / corner)
        slacks[name] = data[:2]
        tns = []
        for i, kind in enumerate(("setup", "hold")):
            key = f"timing__{kind}__"
            ws = num(m[key + "ws__corner:" + corner])
            tns.append(num(m[key + "tns__corner:" + corner]))
            if abs(ws - data[i]) > 0.00001:
                raise ValueError(f"Reconcile metrics.csv with {name} {kind} paths")
            timing_ok &= ws >= 0 and data[i] >= 0 and tns[-1] == 0
        vio = [num(m[f"timing__{kind}_vio__count__corner:{corner}"]) for kind in ("setup", "hold")]
        if any(v < 0 or v != int(v) for v in vio):
            raise ValueError("Invalid timing violation count")
        violations[name] = tuple(map(int, vio))
        timing_ok &= not any(vio)
        pairs = [f"{a:.{p}f} → {b:.{p}f}" for a, b, p in zip(base, data, (6, 6, 2, 4))]
        rows.append((name, counts, pairs, tns, pins))
    ok = timing_ok and all(not any(counts) for _, counts, *_ in rows)
    cells = num(m["design__instance__count__stdcell"])
    area = num(m["design__instance__area__stdcell"])
    util = num(m["design__instance__utilization"])
    length = num(m["route__wirelength"])
    if not (cells >= seq and area > 0 and 0 < util < 1 and length > 0):
        raise ValueError("Invalid layout metrics")
    label = {"flat": "3A flat", "banked": "3B banked"}[variant]
    if timing_on:
        label = "3C banked" if variant == "banked" else "flat with post-GRT timing repair"
    distance = cts_distance(root, cfg)
    at_400 = timing_on and variant == "banked" and limit == 400
    if distance and (distance != 250 or not at_400):
        raise ValueError("Expected 3F with 250 µm CTS spacing and 400 µm banked repair")
    if at_400:
        if (num(cfg["GRT_RESIZER_SETUP_SLACK_MARGIN"]) != 3.75
                or num(cfg["GRT_DESIGN_REPAIR_MAX_SLEW_PCT"]) != 10
                or num(cfg["GRT_DESIGN_REPAIR_MAX_CAP_PCT"]) != 10):
            raise ValueError("Check setup, slew and capacitance margins against 3D")
        label = "3F banked" if distance else "3E banked"
    elif timing_on and limit > 0 and variant == "banked":
        label = "3D banked" if limit == 650 else f"banked ({limit:g} µm)"
    print(f"## Experiment {label} · 60 MHz timing and electrical checks · {'PASS' if ok else 'FAIL'}\n")
    if distance:
        show_3f(rows, timing_ok, slacks, area, length, distance)
    elif at_400:
        show_3e(rows, timing_ok, slacks, area, length)
    print(f"[64-word reference 6194070]({RUN}) → 128 words. Clock 16.666 ns. "
          "Fanout limits 7 during repair and 10 at final STA.\n")
    if timing_on:
        margin = num(cfg["GRT_RESIZER_SETUP_SLACK_MARGIN"])
        print(f"Post-GRT timing step completed. Requested setup margin {margin:g} ns. "
              "Check its log for actual changes.\n")
    else:
        print("Post-GRT timing step disabled.\n")
    if limit > 0:
        print(f"Verified post-GRT repair wire-length setting {limit:g} µm. "
              "This setting applies before detailed routing.\n")
    print("Setup / hold violation counts by corner — " +
          ", ".join(f"{name} {su} / {ho}" for name, (su, ho) in violations.items()) + ".\n")
    if variant == "banked" and timing_on:
        ss = "nom_slow_1p08V_125C"
        ws = num(m["timing__setup__ws__corner:" + ss])
        print("[3B ff90fdd](https://github.com/Chu-PoJui/Jane-Street-Asic-Competition/actions/runs/50770279360)"
              f" SS setup −1.319336 ns, 194 violations → {ws:+.6f} ns, {violations['SS'][0]} violations.\n")
        if limit > 0:
            tns_ss = num(m["timing__setup__tns__corner:" + ss])
            print("[3C 123bbcb](https://github.com/Chu-PoJui/Jane-Street-Asic-Competition/actions/runs/50862577513)"
                  f" SS setup −0.778330 → {ws:+.6f} ns, TNS −23.881717 → {tns_ss:+.6f} ns, "
                  f"80 → {violations['SS'][0]} violations.\n")
    print("| PVT | Fanout / slew / cap | Setup ns | Hold ns | Fmax MHz | Est. power mW | Setup / hold TNS ns |")
    print("|---|---:|---:|---:|---:|---:|---:|")
    for name, counts, pairs, tns, _ in rows:
        print("|", name, "|", " / ".join(map(str, counts)), "|", " | ".join(pairs), "|",
              " / ".join(f"{v:g}" for v in tns), "|")
    print("\n| Physical metric | 6194070 | This run | Change |\n|---|---:|---:|---:|")
    for metric, old, new, p in (("Sequential cells", 1970, seq, 0),
                                 ("Standard cells", 13955, cells, 0),
                                 ("Standard-cell area (µm²)", 250266, area, 0),
                                 ("Utilization (%)", 20.7144, 100 * util, 4),
                                 ("Wire length (µm)", 597899, length, 0)):
        print(f"| {metric} | {old:.{p}f} | {new:.{p}f} | {100*(new/old-1):+.2f}% |")
    show_ss_paths(sta / "nom_slow_1p08V_125C", violations["SS"][0])
    for corner, (name, *_) in REFERENCE.items():
        show_electrical(sta / corner, name)
    for name, _, _, _, pins in rows:
        if pins:
            print(f"\n{name} fanout issues\n\n```text\n" + "\n".join(pins) + "\n```")
    print("\nArea uses the stdcell metric. Power is estimated. "
          "Confirm the matching RTL, gate tests, GDS and precheck separately. "
          "The variant label comes from the selected source. Use the matching checkout.")
    return 0 if ok else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, nargs="?", default=Path("runs/wokwi"))
    parser.add_argument("--variant", choices=("flat", "banked"), help="For an external artifact")
    args = parser.parse_args()
    try:
        sys.exit(report(args.root, args.variant or selected(TOP_FILE.read_text())))
    except (OSError, KeyError, ValueError, TypeError) as exc:
        print(f"**Experiment 3 INCONCLUSIVE** — {exc}")
        sys.exit(2)
