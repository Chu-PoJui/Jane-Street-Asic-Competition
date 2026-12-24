# SPDX-License-Identifier: Apache-2.0
"""Run Exp 9 from a PinSeq24 repository. No writes to source or Git."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

import bridge9
from run_exp8 import FROZEN, BASE_DIGEST, base_digest

BASE = "54f5074559f57e202a80ffced4a2e9942b950a88"
ROOT = Path.cwd()
FILES = (*FROZEN, "tools/run_exp8.py", "tools/fifo_host.py", "tools/i2c24.py",
         "tools/bridge9.py", "tools/run_exp9.py", "tools/compare_exp9.py", "tools/exp9_report.html",
         "programs/uart_spi_bridge.tasm", "test/test_bridge.py",
         "test/Makefile", "test/test.py", "test/tb.v", "test/i2c_bus.py")
TESTS = {"bridge_burst", "bridge_rate_margin", "bridge_bad_stop", "bridge_timeout",
         "bridge_miso_aperture"}
NETLIST = "test/gate_level_netlist.v"


def digest(p):
    return sha256(p.read_bytes()).hexdigest()


def simulate(work, out, args):
    cwd = work / "test"
    env = dict(os.environ, PWD=str(cwd), PINSEQ9_FULL="0" if args.quick else "1")
    for key in ("COCOTB_TESTCASE", "COCOTB_TEST_FILTER", "TESTCASE", "MODULE",
                "COCOTB_RESULTS_FILE", "COCOTB_TEST_MODULES", "PYTHONOPTIMIZE"):
        env.pop(key, None)
    if args.gates:
        env.update(PDK="ihp-sg13cmos5l", PDK_ROOT=str(Path(env["PDK_ROOT"]).resolve()))
    cmd = ["make", "-B", "SIM=icarus", "GATES=" + ("yes" if args.gates else "no"),
           "FST=" + ("-fst" if args.waves else "-none"), "COCOTB_TEST_MODULES=test_bridge"]
    log = out / "run.log"
    print("Running five cocotb tests. Log:", log, flush=True)
    with log.open("w") as fp:
        run = subprocess.run(cmd, cwd=cwd, env=env, stdout=fp, stderr=subprocess.STDOUT)
    for name in ("results.xml", "tb.fst"):
        if (cwd / name).is_file():
            shutil.copyfile(cwd / name, out / name)
    if run.returncode or not (cwd / "results.xml").is_file():
        raise SystemExit(f"Simulation failed. Inspect {log}")
    cases = ET.parse(cwd / "results.xml").findall(".//testcase")
    if (len(cases) != 5 or {c.get("name") for c in cases} != TESTS or
            any(c.find(k) is not None for c in cases for k in ("skipped", "failure", "error"))):
        raise SystemExit(f"Failed, missing or skipped tests. Inspect {log}")
    if args.waves and not (out / "tb.fst").is_file():
        raise SystemExit(f"No waveform. Inspect {log}")
    shutil.copytree(cwd / "output/bridge", out / "bridge", dirs_exist_ok=True)


def report(out, kind, groups, ticks, note, template, pairs=None):
    data = dict(kind=kind, note=note, groups=groups, pairs=pairs,
                traces={f"{k}/{i}": v for (k, i), v in ticks.items()})
    payload = json.dumps(data, separators=(",", ":")).replace("<", r"\u003c")
    html = template.read_text(encoding="utf-8")
    if html.count("__DATA__") != 1:
        raise SystemExit("Invalid report template")
    (out / "report.html").write_text(html.replace("__DATA__", payload), encoding="utf-8")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    modes = p.add_mutually_exclusive_group()
    modes.add_argument("--quick", action="store_true", help="match short CI stimulus")
    modes.add_argument("--static-only", action="store_true", help="compile and mutate only")
    p.add_argument("--waves", action="store_true", help="keep waveform tb.fst")
    p.add_argument("--gates", action="store_true", help="functional simulation, local PDK and netlist")
    args = p.parse_args()
    if not (ROOT / "src/pinseq24.sv").is_file():
        p.error("Run from the PinSeq24 repository root.")
    if args.static_only and (args.waves or args.gates):
        p.error("Choose a simulation for waves or gates.")
    kind = "STATIC" if args.static_only else ("QUICK" if args.quick else "FULL") + (
        " GL" if args.gates else " RTL")
    suffix = "_static" if args.static_only else ("_quick" if args.quick else "") + (
        "_gl" if args.gates else "")
    out = ROOT / "test/sim_build" / ("exp9" + suffix)
    out.mkdir(exist_ok=True, parents=True)
    status = out / "status.txt"
    status.write_text("INCOMPLETE\n")
    for f in ("tb.fst", "results.xml", "run.log", "report.html"):
        (out / f).unlink(missing_ok=True)
    if base_digest() != BASE_DIGEST:
        p.error("Hardware, settings or assembler differ from the frozen baseline.")
    if args.gates and (not os.environ.get("PDK_ROOT") or not (ROOT / NETLIST).is_file()):
        p.error("For --gates set PDK_ROOT and provide test/gate_level_netlist.v.")
    if not args.static_only:
        for tool in ("make", "iverilog", "vvp", "cocotb-config"):
            if not shutil.which(tool):
                p.error(f"Missing {tool}. Check PATH and the test virtual environment.")
    with tempfile.TemporaryDirectory(prefix="bridge9_") as tmp:
        work = Path(tmp)
        files = list(FILES) + ([NETLIST] if args.gates else [])
        hashes = {}
        for f in files:
            (work / f).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / f, work / f)
            hashes[f] = digest(work / f)
        meta = dict(base=BASE, mode=kind, sha256=hashes, python=sys.version.split()[0],
                    clock_ps=16666, sdf=False)
        if args.gates:
            libs = Path(os.environ["PDK_ROOT"]) / "ihp-sg13cmos5l/libs.ref"
            names = ("sg13cmos5l_io", "sg13cmos5l_stdcell", "sg13cmos5l_udp")
            models = [libs / n.replace("_udp", "_stdcell") / "verilog" / (n + ".v") for n in names]
            meta["models"] = {m.name: digest(m) for m in models if m.is_file()}
        (out / "manifest.json").write_text(json.dumps(meta, indent=2) + "\n")
        lines = [bridge9.build(work, out / "build")]
        print(lines[0], flush=True)
        if not args.static_only:
            simulate(work, out, args)
            detail, groups, ticks = bridge9.audit(out / "bridge", args.quick)
            lines += detail
            note = ("Local functional gate simulation without SDF." if args.gates else
                    "Digital RTL simulation. No board measurements.")
            report(out, kind, groups, ticks, note, work / "tools/exp9_report.html")
        if any(digest(ROOT / k) != v for k, v in hashes.items()):
            raise SystemExit("Inputs changed during the run. Retry with a stable checkout.")
    verdict = "Experiment 9 " + kind + " PASS"
    status.write_text("\n".join([verdict, *lines]) + "\n")
    print(*lines[1:], verdict, status, sep="\n")


if __name__ == "__main__":
    main()
