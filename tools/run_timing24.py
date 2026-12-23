# SPDX-License-Identifier: Apache-2.0
"""Run Experiment 6 from the PinSeq24 root, using this checkout's hardware and asm24."""
import argparse
import csv
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
import zipfile

HERE = Path(__file__).resolve().parent
ZIP = HERE.is_file()
TESTS = {"timing_responder", "timing_uart", "timing_spi", "timing_generated"}
LAB_FILES = ("tools/paths24.py", "tools/timing24.py", "test/check_timing24.py",
             "test/test_timing24.py", "programs/uart_tx.tasm", "programs/responder.tasm",
             "programs/event_bounds.tasm")


def resource(name):
    if ZIP:
        with zipfile.ZipFile(HERE) as z:
            return z.read(name)
    return (HERE.parent / name).read_bytes()


def install():
    patch = resource("PinSeq24-Exp6.patch")

    def check(*extra):
        return subprocess.run(["git", "apply", "--check", "--index", *extra, "-"],
                              input=patch, capture_output=True)

    if not check("--reverse").returncode:
        print("Experiment 6 is already installed. No changes made.")
        return
    if subprocess.check_output(["git", "status", "--porcelain", "--untracked-files=no"]):
        sys.exit("Tracked changes present. Preserve your changes and use a clean Experiment 5 branch.")
    result = check()
    if result.returncode:
        sys.exit(result.stderr.decode(errors="replace") +
                 "Check that the local files match the Experiment 5 base 3297c01.")
    subprocess.run(["git", "apply", "--index", "-"], input=patch, check=True)
    print("Experiment 6 staged. Review with git diff --cached --stat. No commit or push.")


def copy_lab(root, lab):
    for name in ("src", "test", "tools", "programs"):
        (lab / name).mkdir()
    for pattern in ("src/*.sv", "src/*.svh", "src/*.v", "src/*.vh", "programs/*.asm",
                    "tools/*.py", "test/Makefile", "test/tb.v", "test/test.py",
                    "test/test_responder.py", "test/test_spi_modes.py", "test/i2c_bus.py"):
        for path in root.glob(pattern):
            shutil.copyfile(path, lab / path.relative_to(root))
    for name in LAB_FILES:
        (lab / name).write_bytes(resource(name))


def simulate(lab, dest, quick):
    work = lab / "test"
    env = dict(os.environ, PWD=str(work), PINSEQ6_FULL="0" if quick else "1")
    for key in ("COCOTB_TEST_FILTER", "COCOTB_TESTCASE", "COCOTB_RESULTS_FILE", "TESTCASE",
                "MODULE", "COCOTB_TEST_MODULES", "PINSEQ5_FULL"):
        env.pop(key, None)
    log = dest / "run.log"
    print(f"Running {'quick' if quick else 'full'} RTL campaign. Log at {log}", flush=True)
    with log.open("w", encoding="utf-8") as f:
        result = subprocess.run(["make", "-B", "GATES=no", "SIM=icarus",
                                 "COCOTB_TEST_MODULES=test_timing24"], cwd=work, env=env,
                                stdout=f, stderr=subprocess.STDOUT)
    for name in ("tb.fst", "results.xml"):
        if (work / name).is_file():
            shutil.copyfile(work / name, dest / name)
    if result.returncode or not (work / "results.xml").is_file():
        sys.exit(f"Simulation failed. See {log}")
    cases = ET.parse(work / "results.xml").findall(".//testcase")
    if (len(cases) != len(TESTS) or {c.get("name") for c in cases} != TESTS
            or any(c.find(tag) is not None for c in cases for tag in ("failure", "error", "skipped"))):
        sys.exit(f"Missing, skipped or failed tests. See {log}")
    rows = {}
    for name in ("branches", "uart", "spi", "generated"):
        path = work / "output/timing24" / (name + ".csv")
        with path.open(encoding="utf-8", newline="") as f:
            rows[name] = list(csv.DictReader(f))
        shutil.copyfile(path, dest / path.name)
    return rows


def validate(rows, quick):
    branches, uart, spi = rows["branches"], rows["uart"], rows["spi"]
    schedules = ("direct", "auto", "6") if quick else ("direct", "auto", "4", "6")
    count = 32 if quick else 512
    bauds = (115200, 1000000) if quick else (9600, 57600, 115200, 230400, 460800, 921600, 1000000, 3000000)
    halves = (8,) if quick else (8, 9, 10, 12, 15, 30)
    assert len(branches) == len(schedules)*count
    assert {(r["schedule"], int(r["event"])) for r in branches} == {
        (s, i+1) for s in schedules for i in range(count)}
    by_plan = {s: [r for r in branches if r["schedule"] == s] for s in schedules}
    for s in schedules:
        assert [(r["width"], r["response"]) for r in by_plan[s]] == [
            (r["width"], r["response"]) for r in by_plan["auto"]]
        expected = {4, 5} if s == "direct" else {5} if s == "auto" else {int(s)+2}
        assert {int(r["measured"]) for r in by_plan[s]} == expected
    assert len(uart) == len(bauds)+1
    assert {(r["schedule"], int(r["baud"])) for r in uart} == (
        {("auto", b) for b in bauds} | {("naive", 115200)})
    assert all(int(r["stop_slip"]) == (8 if r["schedule"] == "naive" else 0) for r in uart)
    assert len(spi) == 4*len(halves)*33
    assert {(int(r["half"]), int(r["mode"]), int(r["interval"])) for r in spi} == {
        (h, mode, i) for h in halves for mode in range(4) for i in range(33)}
    paths = len({(r["half"], r["mode"], r["from_pc"], r["to_pc"]) for r in spi})
    boundaries = sum(int(r["cross_byte"]) for r in spi)
    assert paths == 7*4*len(halves) and boundaries == 4*len(halves)
    programs = 4 if quick else 64
    generated = rows["generated"]
    assert len(generated) == 4*programs
    assert {(int(r["program"]), int(r["selector"])) for r in generated} == {
        (case, selector) for case in range(programs) for selector in range(4)}
    assert all(int(r["measured"]) == int(r["predicted"]) for group in rows.values() for r in group)
    return [
        "Experiment 6 RTL PASS | 4/4 test groups | max prediction error 0 cycles",
        f"Responder | {len(branches)} responses | direct 4..5 clocks | auto 5 clocks ({count}/{count})",
        f"UART | {len(bauds)} rates | 115200 baud stop slip +8 -> 0 clocks vs rounded bit period",
        f"SPI | {len(spi)} intervals | {paths} path/rate/mode cases | {boundaries} byte boundaries",
        f"Generated | {programs} programs | {len(generated)} selector paths checked in RTL",
    ]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    group = p.add_mutually_exclusive_group()
    group.add_argument("--quick", action="store_true", help="use the short regression matrix")
    group.add_argument("--static-only", action="store_true", help="assemble and analyze without RTL")
    if ZIP:
        group.add_argument("--apply", action="store_true", help="stage the patch only")
    args = p.parse_args()
    root = Path.cwd()
    for name in ("src/pinseq24.sv", "tools/asm24.py", "programs/responder.asm", "test/test_responder.py"):
        if not (root / name).is_file():
            sys.exit("Start in the PinSeq24 Experiment 5 repository root.")
    if getattr(args, "apply", False):
        return install()
    if not __debug__ or os.getenv("PYTHONOPTIMIZE"):
        sys.exit("Re-enable Python assertions before running.")
    if not args.static_only:
        for cmd in ("make", "iverilog", "vvp", "cocotb-config"):
            if not shutil.which(cmd):
                sys.exit(f"Missing {cmd}. Activate test/.venv or use --static-only.")
    suffix = "_static" if args.static_only else "_quick" if args.quick else ""
    dest = root / "test/sim_build" / ("timing24" + suffix)
    dest.mkdir(parents=True, exist_ok=True)
    mark = dest / "status.txt"
    mark.write_text("INCOMPLETE. Ignore earlier outputs in this folder.\n", encoding="utf-8")
    with tempfile.TemporaryDirectory(prefix="pinseq6-") as tmp:
        lab = Path(tmp)
        copy_lab(root, lab)
        proof = subprocess.check_output([sys.executable, str(lab/"test/check_timing24.py"),
                                         str(dest)], text=True).strip()
        print(proof, flush=True)
        report = [proof]
        if not args.static_only:
            extra = validate(simulate(lab, dest, args.quick), args.quick)
            report.extend(extra)
            print(*extra, sep="\n")
    mark.write_text("\n".join(report)+"\n", encoding="utf-8")
    print(f"Outputs in {dest}")


if __name__ == "__main__":
    main()
