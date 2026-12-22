# SPDX-License-Identifier: Apache-2.0
"""PinSeq24 SPI RTL fault injection. Run from the project root using its test venv."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
import zipfile

RATES = (8, 9, 10, 12, 15, 30)
FAULTS = ("cs_setup_short", "cs_hold_short", "sck_short", "sck_long", "boundary_gap",
          "seven_clocks", "nine_clocks", "mosi_lsb", "miso_bit_flip",
          "miso_stuck_0", "miso_stuck_1", "sample_early", "sample_late")
PROBES = ("sample_early", "sample_late")


def read_csv(path):
    with path.open(newline="", encoding="utf-8") as src:
        return list(csv.DictReader(src))


def write_csv(path, rows):
    with path.open("w", newline="", encoding="utf-8") as out:
        writer = csv.DictWriter(out, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)


def test_module():
    parent = Path(__file__).resolve().parent
    if parent.is_file():
        with zipfile.ZipFile(parent) as archive:
            return archive.read("test/spi_4c.py")
    base = parent.parent if Path(__file__).name == "run_spi_4c.py" else parent
    return (base / "test/spi_4c.py").read_bytes()


def simulate(h, root, dest, module):
    """Isolate each Icarus invocation, preserving the normal regression files."""
    run = dest / f"H{h}"
    run.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=f"pinseq4c-{h}-") as scratch:
        lab = Path(scratch)
        work = lab / "test"
        work.mkdir()
        for folder, patterns in (("src", ("*.sv", "*.v", "*.svh", "*.vh")),
                                 ("tools", ("*.py",))):
            (lab / folder).mkdir()
            for pattern in patterns:
                for src in (root / folder).glob(pattern):
                    shutil.copyfile(src, lab / folder / src.name)
        for name in ("Makefile", "tb.v", "test.py", "i2c_bus.py"):
            shutil.copyfile(root / "test" / name, work / name)
        (work / "spi_4c.py").write_bytes(module)
        env = dict(os.environ, PWD=str(work), PINSEQ_HALF=str(h))
        for k in ("COCOTB_TEST_FILTER", "COCOTB_TESTCASE", "COCOTB_RESULTS_FILE",
                  "TESTCASE", "MODULE"):
            env.pop(k, None)
        cmd = ["make", "-B", "GATES=no", "SIM=icarus", "COCOTB_TEST_MODULES=spi_4c"]
        log = run / "run.log"
        print(f"Starting H={h} ({30/h:.3f} MHz nominal)", flush=True)
        with log.open("w", encoding="utf-8") as out:
            result = subprocess.run(cmd, cwd=work, env=env, stdout=out,
                                    stderr=subprocess.STDOUT)
        for name in ("tb.fst", "results.xml", "trials.csv", "fifo.csv"):
            if (work / name).exists():
                shutil.copyfile(work / name, run / name)
        if (work / "images").is_dir():
            shutil.copytree(work / "images", run / "images", dirs_exist_ok=True)
        if result.returncode or not (work / "results.xml").is_file():
            raise RuntimeError(f"H={h} simulation error. See {log}")
        cases = ET.parse(work / "results.xml").findall(".//testcase")
        if len(cases) != 1 or cases[0].get("name") != "spi_fault_campaign" or any(
                cases[0].find(tag) is not None for tag in ("failure", "skipped", "error")):
            raise RuntimeError(f"H={h} test incomplete or failed. See {log}")
        rows = read_csv(work / "trials.csv")
        fifo = read_csv(work / "fifo.csv")
        if not all(int(r["H"]) == h for r in rows + fifo):
            raise RuntimeError("Mismatched half-period in output")
        print(f"H={h} passed | {len(rows)} SPI trials | {len(fifo)} FIFO traps", flush=True)
        return rows, fifo


def summarize(rates, trials, fifo):
    """Check exact case membership, and join each probe to its original fault."""
    expected = {(h, m, n, f, t) for h in rates for m in range(4) for n in range(1, 9)
                for f in ("clean", *FAULTS) if f != "boundary_gap" or n > 1
                for t in (("stable", "probe") if f in (*PROBES, "clean") else ("stable",))}
    keyed = {(int(r["H"]), int(r["mode"]), int(r["bytes"]), r["fault"], r["target"]): r
             for r in trials}
    if set(keyed) != expected or len(keyed) != len(trials):
        raise ValueError("Missing, duplicate or unexpected SPI cases")
    if any(r["core_status"] != "0x20" or int(r["detected"]) != int(r["alarms"] != "NONE")
           for r in trials):
        raise ValueError("Unexpected SPI status or inconsistent detection data")
    traps = {(h, m, fault) for h in rates for m in range(4) for fault in ("TX_EMPTY", "RX_FULL")}
    if len(fifo) != len(traps) or {(int(r["H"]), int(r["mode"]), r["fault"]) for r in fifo} != traps:
        raise ValueError("Incomplete hardware trap coverage")
    if any(int(r["status_code"]) != (9 if r["fault"] == "TX_EMPTY" else 10)
           or r["oe"] != "0" or r["recovery"] != "PASS" for r in fifo):
        raise ValueError("Unexpected hardware fault or recovery")
    controls = [r for r in trials if r["fault"] == "clean"]
    false_alarms = sum(int(r["detected"]) for r in controls)
    if false_alarms:
        raise ValueError(f"{false_alarms} unexpected alarms on clean controls")
    summary = []
    for f in (*FAULTS, "ALL"):
        keys = [k for k in sorted(keyed) if k[4] == "stable" and k[3] != "clean"
                and (f == "ALL" or k[3] == f)]
        stable = [keyed[k] for k in keys]
        pairs = [(keyed[k], keyed.get((*k[:4], "probe"))) for k in keys]
        rx_only = sum(r["rx"] != r["expected_rx"] for r in stable)
        data = sum(bool(set(r["alarms"].split("|")) & {"MOSI", "RX"}) for r in stable)
        found = sum(int(r["detected"]) for r in stable)
        probes = sum(p is not None for _, p in pairs)
        added = sum(int(p["detected"]) for r, p in pairs if p and r["detected"] == "0")
        combined = found + added
        summary.append(dict(fault=f, distinct_cases=len(keys), rx_only=rx_only,
                            data_only=data, new_timing_hits=found-data,
                            stable_monitor=found, stable_missed=len(keys)-found,
                            probe_retests=probes, new_probe_hits=added,
                            combined_hits=combined, combined_missed=len(keys)-combined))
    return summary, len(controls)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--quick", action="store_true", help="H=8 only, in a separate folder")
    ap.add_argument("--jobs", type=int, choices=range(1, 7), default=3,
                    help="number of independent Icarus processes (default 3)")
    args = ap.parse_args()
    root = Path.cwd()
    if not (root / "test/test_spi_modes.py").is_file() or not (root / "tools/spi24.py").is_file():
        sys.exit("Run from the PinSeq24 Experiment 4 repository root.")
    if not __debug__ or os.getenv("PYTHONOPTIMIZE"):
        sys.exit("Enable Python assertions before running.")
    for cmd in ("make", "iverilog", "vvp", "cocotb-config"):
        if not shutil.which(cmd):
            sys.exit(f"Missing {cmd}. Activate test/.venv and check your lab prerequisites.")
    rates = (8,) if args.quick else RATES
    dest = root / "test/sim_build" / ("spi_4c_quick" if args.quick else "spi_4c")
    dest.mkdir(parents=True, exist_ok=True)
    marker = dest / "status.txt"
    marker.write_text("INCOMPLETE - ignore any prior output until this run passes.\n")
    mod = test_module()
    rows, fifo = [], []
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        jobs = {h: pool.submit(simulate, h, root, dest, mod) for h in reversed(rates)}
        for h in rates:
            t, f = jobs[h].result()
            rows.extend(t)
            fifo.extend(f)
    summary, clean = summarize(rates, rows, fifo)
    write_csv(dest / "trials.csv", rows)
    write_csv(dest / "coverage.csv", summary)
    write_csv(dest / "fifo.csv", fifo)
    s = summary[-1]
    total = s["distinct_cases"]
    report = [
        "4C RTL PASS | " + str(len(rows)) + " SPI trials including controls and retests",
        f"RX only on stable data: {s['rx_only']}/{total}",
        f"MOSI and RX on stable data: {s['data_only']}/{total}",
        f"Pin timing, MOSI and RX on stable data: {s['stable_monitor']}/{total}",
        f"New detections from paired probes: {s['new_probe_hits']}/{s['probe_retests']}",
        f"Combined testbench coverage: {s['combined_hits']}/{total}",
        f"Clean control false alarms: 0/{clean}",
        f"Separate hardware FIFO traps and recovery: {len(fifo)}/{len(fifo)}",
    ]
    marker.write_text("\n".join(report) + "\n", encoding="utf-8")
    print(*report, f"Outputs: {dest}", sep="\n")


if __name__ == "__main__":
    main()
