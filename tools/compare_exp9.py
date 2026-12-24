# SPDX-License-Identifier: Apache-2.0
"""Re-decode both pin traces and compare every row, checking test provenance."""
import argparse
import csv
from hashlib import sha256
import json
from pathlib import Path
import xml.etree.ElementTree as ET

import bridge9
from bridge9 import require
from run_exp9 import NETLIST, TESTS, digest, report


def compare(rtl, gl, out, quick=False, save=True):
    expected = {name + ".csv" for name in (*bridge9.SETS, *bridge9.SETS.values(), "timeout")}
    if save:
        out.mkdir(parents=True, exist_ok=True)
        (out/"status.txt").write_text("INCOMPLETE\n")
        (out/"comparison.csv").unlink(missing_ok=True)
        (out/"report.html").unlink(missing_ok=True)
    for d in (rtl, gl):
        require({p.name for p in d.glob("*.csv")} == expected, "unexpected CSV set " + str(d))
    rows = []
    for name in sorted(expected):
        a, b = [(d/name).read_bytes() for d in (rtl, gl)]
        if a != b:
            i = next((n for n, (x, y) in enumerate(zip(a.splitlines(True), b.splitlines(True)), 1)
                      if x != y), 1 + min(len(a.splitlines()), len(b.splitlines())))
            raise ValueError(f"{name} mismatch at line {i}")
        rows.append([name, len(a.splitlines()) - 1, sha256(a).hexdigest(), sha256(b).hexdigest(), "PASS"])
    lines, groups, ticks = bridge9.audit(rtl, quick)
    require((lines, groups, ticks) == bridge9.audit(gl, quick), "pin decode mismatch")
    if save:
        with (out / "comparison.csv").open("w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["path", "data_rows", "rtl_sha256", "gate_sha256", "comparison"])
            w.writerows(rows)
    return rows, groups, ticks


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--quick", action="store_true")
    args = p.parse_args()
    label = "QUICK" if args.quick else "FULL"
    base = "exp9_quick" if args.quick else "exp9"
    root = Path("test/sim_build")
    a, b, out = [root / (base + suffix) for suffix in ("", "_gl", "_comparison")]
    out.mkdir(parents=True, exist_ok=True)
    (out / "status.txt").write_text("INCOMPLETE\n")
    for stale in ("report.html", "comparison.csv"):
        (out / stale).unlink(missing_ok=True)
    manifests = []
    for path, kind in [(a, "RTL"), (b, "GL")]:
        mode = f"{label} {kind}"
        require((path/"status.txt").read_text().splitlines()[0] == f"Experiment 9 {mode} PASS",
                f"Missing PASS for {mode}")
        doc = json.loads((path/"manifest.json").read_text())
        require(doc["mode"] == mode and doc["clock_ps"] == 16666 and doc["sdf"] is False, "run mode")
        x = ET.parse(path/"results.xml").findall(".//testcase")
        require(len(x) == len(TESTS) and {t.get("name") for t in x} == TESTS and
                all(t.find(k) is None for t in x for k in ("failure", "error", "skipped")), "XML tests")
        manifests.append(doc["sha256"])
    left, right = manifests
    netlist = right.pop(NETLIST)
    require(left == right and all(digest(Path(k)) == v for k, v in left.items()), "source mismatch")
    require((a/"build/bridge.bin").read_bytes() == (b/"build/bridge.bin").read_bytes(),
            "different program images")
    rows, groups, ticks = compare(a/"bridge", b/"bridge", out, args.quick)
    report(out, label + " RTL + GL", groups, ticks,
           f"{len(rows)} of {len(rows)} CSVs match. Functional simulation without SDF. Netlist {netlist[:12]}.",
           Path("tools/exp9_report.html"), rows)
    text = f"Experiment 9 {label} comparison PASS\n{len(rows)}/11 CSVs identical, {len(ticks)} frames\n"
    (out / "status.txt").write_text(text)
    print(text, out / "report.html", sep="")


if __name__ == "__main__":
    main()
