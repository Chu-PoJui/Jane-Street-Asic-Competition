# SPDX-License-Identifier: Apache-2.0
"""Experiment 8. Run from a PinSeq24 checkout. A ZIP also accepts --apply."""
import argparse
from collections import defaultdict
import csv
from hashlib import sha256
import json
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
ROOT = Path.cwd()
BASE = "0df833b9cb714b0c87f2e37b510aa59d85b6dbdb"
FROZEN = ("info.yaml", "src/config.json", "src/fifo8_pnr.sdc", "src/fifo8_signoff.sdc",
          "src/pinseq24.sv", "src/pinseq24.svh", "src/pinseq_fifo8.sv", "src/pinseq_host.sv",
          "src/tt_um_pj_pinseq24.v", "tools/asm24.py", "tools/timing24.py", "tools/paths24.py")
BASE_DIGEST = "58563ba3cfada759ec174ca2beb7d2ce35426bbee5eff1823ac5af1266d51027"
MODULES = ("test_ws2812", "test_onewire", "test_jtag", "test_custom")
CASES = {"ws2812_reload_free", "ws2812_stream", "ws2812_starvation",
         "ws2812_negative_controls", "onewire_read_and_missing",
         "jtag_idcode_bypass", "custom_handshake"}
LAB = ("tools/exp8_report.html", "tools/ws2812.py", "tools/custom8.py", "programs/ws2812_legacy.tasm",
       "programs/ws2812_v6.tasm", "programs/onewire_read_rom.asm", "programs/jtag_scan.asm",
       "programs/custom_handshake.asm", "test/Makefile", *(f"test/{n}.py" for n in MODULES))
TABLES = ("ws2812/reuse", "ws2812/stream", "ws2812/starvation", "ws2812/faults",
          "onewire/rom", "jtag/scan", "custom/handshake")


def require(ok, msg):
    if not ok:
        raise SystemExit(msg)


def contents(name):
    if ZIP and name in (*LAB, "PinSeq24-Exp8.patch"):
        with zipfile.ZipFile(HERE) as f:
            return f.read(name)
    return (ROOT / name).read_bytes()


def base_digest():
    # WSL checkouts can use different text line endings.
    return sha256(b"".join(n.encode()+b"\0"+contents(n).replace(b"\r\n", b"\n")+b"\0"
                          for n in FROZEN)).hexdigest()


def install():
    require(ZIP, "Use the ZIP to install. The installed runner is ready to run.")
    patch = contents("PinSeq24-Exp8.patch")

    def check(*extra):
        return subprocess.run(["git", "apply", "--index", "--check", *extra, "-"],
                              input=patch, capture_output=True)
    if not check("--reverse").returncode:
        print("Experiment 8 already installed. No changes made.")
        return
    require(not subprocess.check_output(["git", "status", "--porcelain", "--untracked-files=no"]),
            "Tracked changes present. Preserve them before applying the lab on a clean branch.")
    probe = check()
    require(not probe.returncode, probe.stderr.decode(errors="replace") +
            "Check that this is a clean Experiment 7 checkout based on 0df833b.")
    subprocess.run(["git", "apply", "--index", "-"], input=patch, check=True)
    print("Experiment 8 staged. Review with git diff --cached --stat. No commit or push.")


def snapshot(work, gates):
    for folder in ("src", "tools", "programs", "test"):
        (work / folder).mkdir()
    files = set(FROZEN) | set(LAB) | {"test/tb.v", "test/test.py", "test/i2c_bus.py",
                                   "tools/imem128.py", "tools/fifo_host.py", "tools/i2c24.py"}
    if gates:
        files.add("test/gate_level_netlist.v")
    for name in files:
        (work/name).write_bytes(contents(name))
    return {n: sha256((work/n).read_bytes()).hexdigest() for n in sorted(files)}


def static_check(work, out):
    sys.path.insert(0, str(work / "tools"))
    from asm24 import assemble
    from custom8 import source
    from ws2812 import build, image, grb
    out.mkdir(parents=True, exist_ok=True)
    with (out/"sweep.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["profile", "pixels", "words", "byte_count", "period", "last_pin",
                    "contracts", "frame_cycles", "latch_cycles"])
        for profile, period, tail in (("legacy", 75, 25), ("v6", 76, 36)):
            for pixels in range(1, 86):
                obj = image(pixels, profile)
                r = {c["start"]: c for c in obj.report}
                require(len(obj.words) == 32 and len(r) == 11 and
                        all(c["status"] == "FIXED" for c in r.values()) and
                        all(r[f"bit{i}"]["target"] == period for i in range(8)) and
                        r["frame"]["target"] == 2+24*pixels*period and
                        r["latch"]["target"] == 18000 and
                        r["last_low"]["overhead"] == 2 and r["last_low"]["duration"] == tail and
                        obj.words[2] & 255 == pixels*3, f"contract error for {profile} {pixels}")
                w.writerow([profile, pixels, len(obj.words), 3*pixels, period, tail, len(r),
                            r["frame"]["target"], r["latch"]["target"]])
            build(out/profile, 2, profile, [0xff00aa, 0x805501])
            require((out/f"{profile}.tasm").read_text() ==
                    (work/f"programs/ws2812_{profile}.tasm").read_text(), "stale sample")
    for n in (0, 86):
        try:
            image(n)
        except ValueError:
            continue
        raise SystemExit(f"accepted invalid pixel count {n}")
    require(grb([0x123456]) == b"\x34\x12\x56", "incorrect color mapping")
    for name, size in (("onewire_read_rom", 44), ("jtag_scan", 84), ("custom_handshake", 53)):
        text = (work / "programs" / f"{name}.asm").read_text()
        words = assemble(text, extended=size > 64)
        require(len(words) == size, f"unexpected size of {name}")
        (out / f"{name}.bin").write_bytes(b"".join(n.to_bytes(3, "little") for n in words))
    require((work/"programs/custom_handshake.asm").read_text() ==
            source([int(c, 16) for c in "938f1c6a"], 4), "stale handshake sample")
    return "Static checks PASS | 170 WS2812 images, 1870 fixed contracts | words 32 / 44 / 84 / 53"


def simulate(work, dest, quick, gates, waves):
    cwd = work / "test"
    env = dict(os.environ, PWD=str(cwd), PINSEQ8_FULL="0" if quick else "1")
    for key in ("COCOTB_TEST_FILTER", "COCOTB_TESTCASE", "COCOTB_RESULTS_FILE",
                "TESTCASE", "MODULE", "COCOTB_TEST_MODULES", "PYTHONOPTIMIZE"):
        env.pop(key, None)
    if gates:
        env.update(PDK="ihp-sg13cmos5l", PDK_ROOT=str(Path(env["PDK_ROOT"]).resolve()))
    args = ["make", "-B", "SIM=icarus", "GATES="+("yes" if gates else "no"),
            "FST="+("-fst" if waves else "-none"), "COCOTB_TEST_MODULES="+",".join(MODULES)]
    log = dest / "run.log"
    print(f"Simulating 7 tests. Follow {log}", flush=True)
    with log.open("w") as f:
        result = subprocess.run(args, env=env, cwd=cwd, stdout=f, stderr=subprocess.STDOUT)
    for name in ("results.xml", "tb.fst"):
        if (cwd / name).is_file():
            shutil.copyfile(cwd / name, dest / name)
    require(not result.returncode and (cwd/"results.xml").is_file(),
            f"Simulation failed. Inspect {log}")
    cases = ET.parse(cwd/"results.xml").findall(".//testcase")
    require(len(cases) == len(CASES) and {c.get("name") for c in cases} == CASES and
            not any(c.find(tag) is not None for c in cases for tag in ("error", "failure", "skipped")),
            f"Failed, missing or skipped tests. Inspect {log}")
    shutil.copytree(cwd/"output", dest, dirs_exist_ok=True)


def check_tables(dest, quick):
    rows = {}
    for name in TABLES:
        with (dest / (name+".csv")).open(newline="") as f:
            rows[name] = list(csv.DictReader(f))
    bits = rows["ws2812/reuse"] + rows["ws2812/stream"]
    frames = defaultdict(list)
    for r in bits:
        frames[r["frame"]].append(r)
    expect = {"legacy_reuse0": 48, "legacy_reuse1": 48, "v6_stream": 96 if quick else 2040}
    if not quick:
        expect.update(v6_reuse0=48, v6_reuse1=48, legacy_stream=2040)
    require({n: len(v) for n, v in frames.items()} == expect, "missing WS2812 frames")
    values = defaultdict(set)
    for name, frame in frames.items():
        mode = name.split("_")[0]
        period = 75 if mode == "legacy" else 76
        seq = "".join(r["decoded"] for r in frame)
        values[mode].update(int(seq[k:k+8], 2) for k in range(0, len(seq), 8))
        for i, r in enumerate(frame):
            last = i == len(frame)-1
            kind = ("last" if last else "pixel" if i%24 == 23 else "byte" if i%8 == 7 else "bit")
            require(int(r["index"]) == i and r["boundary"] == kind and
                    int(r["rise"]) == 18004+i*period and
                    r["period"] == ("" if last else str(period)), f"{name} bit {i} drift")
    require(quick or all(len(values[p]) == 256 for p in ("legacy", "v6")), "payload coverage")
    faults = rows["ws2812/faults"]
    require(len(faults) == (1 if quick else 5) and all(r["expected"] == r["caught"] for r in faults)
            and rows["ws2812/starvation"][0]["recovery"] == "PASS", "negative controls")
    rom, scan, hs = (rows[k] for k in TABLES[4:])
    require([r["status"] for r in rom] == ["4"]+["32"]*(1 if quick else 3) and
            all(r["released"] == "1" for r in rom), "ROM or timeout case missing")
    nscan = 2 if quick else 256
    require(len(scan) == len({r["tx"] for r in scan}) == nscan and
            (quick or len({r["start"] for r in scan}) == 16) and
            all(r["end"] == "Idle" and r["tck"] == "64" for r in scan), "scan coverage")
    require(len(hs) == (5 if quick else 19) and
            [r["first_ack_delay"] for r in hs[:3]] == ["253", "254", "9999"] and
            [r["status"] for r in hs] == ["32", "4", "4"]+["32"]*(len(hs)-3),
            "handshake coverage")
    crosses = sum(r["boundary"] in {"byte", "pixel"} for r in bits)
    return [f"8A PASS | {len(bits)} bits, {len(bits)-len(frames)} periods, {crosses} byte boundaries, "
            f"max error 0 clocks, {len(faults)}/{len(faults)} mutations detected, TX_EMPTY recovered",
            f"8B PASS | ROM reads with host CRC = {len(rom)-1}, 1 missing-device timeout",
            f"8C PASS | {len(scan)} IDCODE and BYPASS scans, {len({r['start'] for r in scan})} start states",
            f"8D PASS | {len(hs)-2} handshakes, 2 timeouts, last legal ACK accepted"]


def write_report(dest, kind, scope=None):
    def read(name):
        with (dest / (name+".csv")).open(newline="") as f:
            return list(csv.DictReader(f))
    frames = defaultdict(list)
    for r in read("ws2812/reuse") + read("ws2812/stream"):
        frames[r["frame"]].append([int(r["rise"]), int(r["fall"]), int(r["decoded"]),
                                   int(r["low"]) if r["low"] else None, r["boundary"],
                                   int(r["tail_low_to_done"]) if r["tail_low_to_done"] else None])
    view = dict(mode=kind, frames=frames, faults=read("ws2812/faults"), rom=read("onewire/rom"),
                scan=read("jtag/scan"), hs=read("custom/handshake"),
                scope=scope or ("Gate-level functional simulation without SDF." if "GL" in kind
                                else "RTL simulation."))
    payload = json.dumps(view, separators=(",", ":")).replace("<", r"\u003c")
    template = contents("tools/exp8_report.html").decode("utf-8")
    require(template.count("__DATA__") == 1, "Missing report placeholder.")
    (dest/"report.html").write_text(template.replace("__DATA__", payload), encoding="utf-8")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    g = p.add_mutually_exclusive_group()
    g.add_argument("--apply", action="store_true", help="stage the ZIP patch and exit")
    g.add_argument("--quick", action="store_true", help="use CI-sized stimuli")
    g.add_argument("--static-only", action="store_true", help="build images without a simulator")
    p.add_argument("--gates", action="store_true", help="functional simulation using local PDK and netlist")
    p.add_argument("--waves", action="store_true", help="retain tb.fst (can be large for gates)")
    a = p.parse_args()
    require(not ((a.apply or a.static_only) and (a.gates or a.waves)), "Select a simulation first.")
    require((ROOT/"src/pinseq24.sv").is_file(), "Run from the PinSeq24 repository root.")
    require(base_digest() == BASE_DIGEST, "Hardware, settings or assembler differ from 0df833b.")
    if a.apply:
        return install()
    if not a.static_only:
        for tool in ("make", "cocotb-config", "iverilog", "vvp"):
            require(shutil.which(tool), f"Missing {tool}. Check the test virtual environment and PATH.")
    if a.gates:
        require(os.environ.get("PDK_ROOT") and (ROOT/"test/gate_level_netlist.v").is_file(),
                "Set PDK_ROOT and provide test/gate_level_netlist.v for --gates.")
    suffix = "_static" if a.static_only else ("_quick" if a.quick else "") + ("_gl" if a.gates else "")
    dest = ROOT / "test/sim_build" / ("exp8"+suffix)
    dest.mkdir(parents=True, exist_ok=True)
    status = dest / "status.txt"
    status.write_text("INCOMPLETE\n")
    (dest/"report.html").unlink(missing_ok=True)
    (dest/"tb.fst").unlink(missing_ok=True)
    with tempfile.TemporaryDirectory(prefix="pinseq8_") as tmp:
        work = Path(tmp)
        hashes = snapshot(work, a.gates)
        meta = dict(base=BASE, frozen_digest=BASE_DIGEST, quick=a.quick, gates=a.gates,
                    static_only=a.static_only, sha256=hashes)
        (dest/"manifest.json").write_text(json.dumps(meta, indent=2)+"\n")
        lines = [static_check(work, dest/"build")]
        print(lines[0], flush=True)
        if not a.static_only:
            simulate(work, dest, a.quick, a.gates, a.waves)
            lines += check_tables(dest, a.quick)
        require(all(sha256(contents(n)).hexdigest() == h for n, h in hashes.items()),
                "Inputs changed during the run. Retry with a stable checkout.")
    kind = "STATIC" if a.static_only else ("QUICK" if a.quick else "FULL") + (" GL" if a.gates else " RTL")
    verdict = f"Experiment 8 {kind} PASS"
    if not a.static_only:
        write_report(dest, kind)
    status.write_text("\n".join([verdict, *lines])+"\n")
    print(*lines[1:], verdict, status, sep="\n")


if __name__ == "__main__":
    main()
