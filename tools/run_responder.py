# SPDX-License-Identifier: Apache-2.0
"""Run the PinSeq24 event responder on the local RTL. Start in the repository root."""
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
TESTS = {"responder_width", "responder_stream", "responder_rearm",
         "responder_phase", "responder_timeout", "responder_sparse"}


def resource(name):
    if ZIP:
        with zipfile.ZipFile(HERE) as z:
            return z.read(name)
    return (HERE.parent / name).read_bytes()


def apply_patch_once():
    patch = resource("PinSeq24-Exp5.patch")

    def check(*flags):
        return subprocess.run(["git", "apply", "--check", "--index", *flags, "-"],
                              input=patch, capture_output=True)

    if not check("--reverse").returncode:
        print("Experiment 5 is already installed. No changes made.")
        return
    if subprocess.check_output(["git", "status", "--porcelain", "--untracked-files=no"]):
        sys.exit("Tracked changes found. Keep your work and use a clean 4C branch to apply.")
    result = check()
    if result.returncode:
        sys.exit(result.stderr.decode(errors="replace") +
                 "Patch could not be applied. Check the 4C base (3f9bb0f).")
    subprocess.run(["git", "apply", "--index", "-"], input=patch, check=True)
    print("Experiment 5 staged. Review with git diff --cached --stat. No commit or push.")
    return


def simulate(root, dest, quick):
    with tempfile.TemporaryDirectory(prefix="pinseq5-") as tmp:
        lab = Path(tmp)
        work = lab / "test"
        for sub in ("test", "programs", "src", "tools"):
            (lab / sub).mkdir()
        for pattern in ("src/*.sv", "src/*.svh", "src/*.v", "src/*.vh", "tools/*.py",
                        "test/Makefile", "test/tb.v", "test/test.py", "test/i2c_bus.py"):
            for src in root.glob(pattern):
                shutil.copyfile(src, lab / src.relative_to(root))
        for name in ("test/test_responder.py", "programs/responder.asm", "programs/responder_sparse.asm"):
            (lab / name).write_bytes(resource(name))
        for name, size in (("responder", 48), ("responder_sparse", 51)):
            program = lab / "programs" / (name + ".asm")
            shutil.copyfile(program, dest / program.name)
            binary = dest / (name + ".bin")
            with (dest / (name + ".lst")).open("w", encoding="utf-8") as listing:
                subprocess.run([sys.executable, str(lab / "tools/asm24.py"), str(program),
                                "-o", str(binary)], stdout=listing, check=True)
            if binary.stat().st_size != size:
                sys.exit("Unexpected program size.")
        env = dict(os.environ, PWD=str(work), PINSEQ5_FULL="0" if quick else "1")
        for k in ("COCOTB_TEST_FILTER", "COCOTB_TESTCASE", "COCOTB_RESULTS_FILE",
                  "TESTCASE", "MODULE", "COCOTB_TEST_MODULES"):
            env.pop(k, None)
        cmd = ["make", "-B", "SIM=icarus", "GATES=no", "COCOTB_TEST_MODULES=test_responder"]
        log = dest / "run.log"
        print(f"Running {'quick' if quick else 'full'} RTL sweep. Log at {log}", flush=True)
        with log.open("w", encoding="utf-8") as out:
            result = subprocess.run(cmd, cwd=work, env=env, stdout=out, stderr=subprocess.STDOUT)
        for item in ("results.xml", "tb.fst"):
            if (work / item).is_file():
                shutil.copyfile(work / item, dest / item)
        if result.returncode or not (work / "results.xml").is_file():
            sys.exit(f"Simulation failed. See {log}")
        cases = ET.parse(work / "results.xml").findall(".//testcase")
        if (len(cases) != len(TESTS) or {c.get("name") for c in cases} != TESTS
                or any(c.find(tag) is not None for c in cases
                       for tag in ("failure", "error", "skipped"))):
            sys.exit(f"Missing, failed or skipped tests. See {log}")
        src = work / "output/responder"
        rows = {}
        for name, size in (("width", 11 if quick else 267), ("stream", 64 if quick else 1024),
                           ("phase", 28 if quick else 112), ("rearm", 27 if quick else 108),
                           ("timeout", 3 if quick else 6), ("sparse", 16)):
            path = src / (name + ".csv")
            with path.open(encoding="utf-8", newline="") as f:
                rows[name] = list(csv.DictReader(f))
            if len(rows[name]) != size:
                sys.exit(f"Incomplete {name} measurements.")
            shutil.copyfile(path, dest / path.name)
    return rows


def summarize(rows):
    a, b = [[r for r in rows["stream"] if r["schedule"] == tag]
            for tag in ("direct", "balanced")]
    assert len(a) == len(b) == len(rows["stream"])//2
    assert [int(r["event"]) for r in a] == list(range(1, len(a)+1))
    for x, y in zip(a, b):
        assert all(x[k] == y[k] for k in ("event", "width", "gap_before", "fall", "response"))
    lat_a, lat_b = [{int(r["latency"]) for r in group} for group in (a, b)]
    assert lat_a == {4, 5} and lat_b == {5}
    assert len({(x["mask"], y["mask"]) for x, y in zip(b, b[1:])}) == 9
    err = max(abs(int(r["error"])) for r in rows["width"])
    gap = min(int(r["low_gap"]) for r in rows["rearm"] if int(r["second_seen"]))
    assert gap == 9 and err == 0
    assert all(int(r["second_seen"]) == (int(r["low_gap"]) >= gap) for r in rows["rearm"])
    phase = rows["phase"]
    delays = [int(r["async_latency_ps"]) for r in phase if r["async_latency_ps"]]
    missed = [r for r in phase if r["response"] == "none"]
    assert len(missed) == len(phase)//14 and all(float(r["requested_cycles"]) == 0.5 for r in missed)
    assert len(delays) + len(missed) == len(phase)
    traps = [r for r in rows["timeout"] if r["status"] == "4"]
    assert len(traps)*3 == len(rows["timeout"])*2
    assert all(r["oe"] == "0" and r["outcome"].endswith("host_recovery") for r in traps)
    sparse = [r for r in rows["sparse"] if r["trial"] == "no_host"]
    assert len(sparse) == 8 and all(r["latency"] == "5" for r in sparse)
    return [
        "Experiment 5 RTL PASS | 6/6 tests | 16 words or 17 for sparse inputs",
        f"5A | {len(rows['width'])} readbacks | max sampled width error {err} cycles",
        f"5B | {len(b)}/{len(b)} responses after one START | 9/9 ordered class pairs",
        f"5C | direct {min(lat_a)}..{max(lat_a)} cycles | balanced {min(lat_b)} cycles | high 4 cycles",
        f"Re-arm | {len(rows['rearm'])} trials | minimum sampled low gap {gap} cycles",
        f"5D | {len(delays)}/{len(phase)} pulses sampled | {len(missed)} expected sub-cycle misses",
        f"Async fall to response edge | {min(delays)/1000:.3f}..{max(delays)/1000:.3f} ns in RTL",
        f"Watchdog | {len(traps)} expected traps | OE=0 | host CLEAR and reload verified",
        f"Sparse | 8/8 after {sparse[0]['gap_before']} low cycles | 2-cycle minimum high",
        "Sparse negative control | isolated 1-cycle input followed by silence timed out as expected",
    ]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--quick", action="store_true", help="same short tests as the default regression")
    if ZIP:
        mode.add_argument("--apply", action="store_true",
                          help="stage the bundled patch once, without committing or running tests")
    args = parser.parse_args()
    root = Path.cwd()
    for name in ("src/pinseq24.sv", "test/test_spi_modes.py", "test/Makefile", "tools/asm24.py"):
        if not (root/name).is_file():
            sys.exit("Run from the PinSeq24 Experiment 4C repository root.")
    if getattr(args, "apply", False):
        return apply_patch_once()
    if not __debug__ or os.getenv("PYTHONOPTIMIZE"):
        sys.exit("Re-enable Python assertions before running.")
    for tool in ("make", "iverilog", "vvp", "cocotb-config"):
        if not shutil.which(tool):
            sys.exit(f"Missing {tool}. Check Icarus and activate test/.venv.")
    dest = root / "test/sim_build" / ("responder_quick" if args.quick else "responder")
    dest.mkdir(parents=True, exist_ok=True)
    mark = dest / "status.txt"
    mark.write_text("INCOMPLETE. Ignore old output in this folder. Check run.log.\n", encoding="utf-8")
    report = summarize(simulate(root, dest, args.quick))
    mark.write_text("\n".join(report) + "\n", encoding="utf-8")
    print(*report, f"Outputs in {dest}", sep="\n")


if __name__ == "__main__":
    main()
