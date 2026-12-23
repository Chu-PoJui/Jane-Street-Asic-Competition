# SPDX-License-Identifier: Apache-2.0
"""PinSeq24 Experiment 7. Run in the project root with Python 3.10 or later."""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import csv
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import zipfile

HERE = Path(__file__).resolve().parent
ZIP = HERE.is_file()
ROOT = Path.cwd()
MONITORS = ("core.svh", "bank.svh", "host.svh", "fifo.svh", "top.svh",
            "responder.sv", "schedule.svh", "image.svh")
CORE = "pinseq24.sv"
HOST = "pinseq_host.sv"
FIFO = "pinseq_fifo8.sv"
TOP = "tt_um_pj_pinseq24.v"
SOURCES = [f"src/{f}" for f in (CORE, HOST, FIFO, TOP, "pinseq24.svh")] + [
    "formal/fifo8.ys", "formal/fifo8_properties.svh", "programs/responder.asm",
    "programs/responder.tasm", "tools/timing24.py", "tools/paths24.py", "tools/asm24.py"]
# Primary RTL file, minimum accepted assertion inventory, cover count and search depth.
GROUPS = {
    "core": (CORE, 57, 11, 12), "host": (HOST, 17, 4, 13),
    "fifo": (FIFO, 7, 4, 19), "top": (TOP, 10, 3, 14),
    "responder": (CORE, 27, 1, 34),
}
BASE = 4
BANK_READ = 'assign ins = pc[6] ? upper[hi_addr] : lower[lo_addr];'
MUTATIONS = [
    ('pc_limit', 'core', 'sequential >= words', 'sequential > words', 'no_falloff', 6),
    ('open_drain', 'core', 'pad_enable<=dir_d & ~(od_d & val_d);', 'pad_enable<=dir_d;', 'od_release', 10),
    ('late_timeout', 'core', 'state==EVENT && remaining<=1', 'state==EVENT && remaining==0', 'timeout_exact', 10),
    ('extra_tick', 'core', 'remaining<=duration_m1;', "remaining<=duration_m1+(op==PIN);", 'duration', 8),
    ('clobber_mask', 'core', 'val_d=(val & ~mask) | (data & mask);', 'val_d=data;', 'mask_data', 8),
    ('bad_imem', 'core', 'lower[words[5:0]] <= word_i;', "lower[words[5:0]] <= word_i ^ 24'd1;", 'word_intact', 5),
    ('partial_start', 'host', 'cmd == START && count == 0;', 'cmd == START;', 'start_complete', 9),
    ('reject_exchange', 'fifo', '!full || take;', '!full;', 'full_exchange', 12),
]


def require(ok, reason):
    if not ok:
        raise RuntimeError(reason)


def resource(name):
    if ZIP:
        with zipfile.ZipFile(HERE) as archive:
            return archive.read(name)
    return (ROOT / name).read_bytes()


def install():
    require(ZIP, "Run --apply with the ZIP from the repository root.")
    patch = resource("PinSeq24-Exp7.patch")

    def check(*extra):
        return subprocess.run(["git", "apply", "--check", "--index", *extra, "-"],
                              input=patch, capture_output=True)

    require(subprocess.check_output(["git", "rev-parse", "--show-prefix"]).strip() == b"",
            "Run in the Git root.")
    if check("--reverse").returncode == 0:
        print("Experiment 7 is already installed. No changes made.")
        return
    require(not subprocess.check_output(["git", "status", "--porcelain", "--untracked-files=no"]),
            "Preserve tracked changes and start with a clean Experiment 6 checkout.")
    result = check()
    require(result.returncode == 0, result.stderr.decode(errors="replace") +
            "Check the base revision. This patch targets Experiment 6 dd8f8b1.")
    subprocess.run(["git", "apply", "--index", "-"], input=patch, check=True)
    print("Experiment 7 staged. Review git diff --cached --stat. No commit or push.")


def once(source, old, new):
    require(source.count(old) == 1, f"Expected exactly one RTL anchor {old!r}")
    return source.replace(old, new)


def run(folder, name, command, timeout=600):
    log = folder / (name + ".log")
    with log.open("w") as f:
        print("$", *command, file=f, flush=True)
        proc = subprocess.Popen(command, cwd=folder, stdout=f, stderr=subprocess.STDOUT,
                                start_new_session=True)
        try:
            rc = proc.wait(timeout=timeout)
        except BaseException:
            if proc.poll() is None:
                os.killpg(proc.pid, signal.SIGTERM)
            proc.wait()
            raise
    return rc, log.read_text(errors="replace")


def make_image(work):
    sys.path.insert(0, str(ROOT / "tools"))
    from asm24 import assemble
    from timing24 import compile_text
    img = compile_text((ROOT / "programs/responder.tasm").read_text())
    ref = assemble((ROOT / "programs/responder.asm").read_text())
    require(len(ref) == 16 and img.words == ref, "Exp6 and Exp5 responder bytes differ")
    (work / "image.json").write_text(json.dumps({"words": img.words, "contracts": img.report},
                                                indent=2) + "\n")
    table = "".join(f"  5'd{i}: image = 24'h{word:06x};\n" for i, word in enumerate(img.words))
    return ("function [23:0] image(input [4:0] addr);\nbegin\n case(addr)\n" + table +
            "  default: image = 0;\n endcase\nend\nendfunction\n")


def prepare(folder, group, monitors, rom, mutation=None):
    folder.mkdir()
    primary, nassert, ncover, _ = GROUPS[group]
    files = [primary] if group != "top" else [TOP, CORE, HOST, FIFO]
    for name in files + ["pinseq24.svh"]:
        shutil.copyfile(ROOT / "src" / name, folder / name)
    rtl = (folder / primary).read_text()
    if mutation:
        rtl = once(rtl, *mutation)
    if group == "responder":
        # Observation only. Add the harness clock index and pulse width as monitor inputs.
        rtl = once(rtl, "input wire clk, input wire rst_n,",
                   "input wire [16:0] f_tick, f_width, input wire clk, input wire rst_n,")
        (folder / "rom.svh").write_text(rom)
        files.append("responder.sv")
        parts = ["schedule.svh", "image.svh", "responder.sv"]
    elif group == "core":
        parts = ["core.svh", "bank.svh"]
    else:
        parts = [group + ".svh"]
    for name in parts:
        (folder / name).write_bytes(monitors[name])
    if group in ("responder", "core"):
        rtl = once(rtl, BANK_READ, BANK_READ + '\n            `include "' + parts[1] + '"')
    rtl = once(rtl, "endmodule", '    `include "' + parts[0] + '"\nendmodule')
    (folder / primary).write_text(rtl)
    top = "responder" if group == "responder" else Path(primary).stem
    # Keep the stimulus ROM combinational in induction. The RTL RAMs remain real arrays.
    ys = (f"read_verilog -sv -formal {' '.join(files)}\nproc -norom\n"
          f"prep -top {top} -flatten\nasync2sync\ndffunmap\ncheck -assert\n"
          "write_smt2 -wires model.smt2\n")
    (folder / "build.ys").write_text(ys)
    rc, log = run(folder, "build", ["yosys", "-s", "build.ys"])
    require(rc == 0, f"{folder.name} elaboration failed. " + log[-480:])
    model = (folder / "model.smt2").read_text()
    def names(kind):
        return re.findall(rf"^; yosys-smt2-{kind} \d+ (\S+)", model, re.M)

    assertions, covers = names("assert"), names("cover")
    require(len(set(assertions)) >= nassert and len(set(covers)) == ncover,
            f"{folder.name} unexpected inventory {len(assertions)} assertions, {len(covers)} covers")
    require(len(names("assume")) == (0 if group == "responder" else 1),
            f"{folder.name} unexpected assumptions")
    if group in ("responder", "core"):
        require(all(re.search(rf"^; yosys-smt2-memory .*banks\.{b} 6 24 ", model, re.M)
                    for b in ("lower", "upper")), f"{folder.name} missing 64x24 bank")
        bits, symbol = (16, "width_code") if group == "responder" else (7, "f_addr")
        require(re.search(rf"^; yosys-smt2-anyconst \S+ {bits} .*{symbol}$", model, re.M),
                f"{folder.name} missing symbolic input {symbol}")
    return sorted(assertions), sorted(covers)


def solve(folder, phase, depth, mutation=None):
    args = ["yosys-smtbmc", "-s", "z3", "--presat", "--noprogress", "-t", str(depth)]
    if phase == "induction":
        args.append("-i")
    if phase == "cover":
        args.append("-c")
    if mutation:
        # Show the error during normal operation. This constraint applies only
        # to the deliberately corrupted copies, never to base/induction/cover.
        active = "always 1\nassume [rst_n]\n"
        if folder.name != "partial_start":
            active += "assume (not [clear_i])\n"
        (folder / "active.smtc").write_text(active)
        args.extend(["--smtc", "active.smtc"])
    filename = "cover%.vcd" if phase == "cover" else phase + ".vcd"
    rc, log = run(folder, phase, [*args, "--dump-vcd", filename, "model.smt2"])
    if mutation:
        hits = re.findall(r"Assert failed in .*?: (\S+)", log)
        steps = re.findall(r"Checking assertions in step (\d+)", log)
        require(rc == 1 and "BMC failed!" in log and "Status: FAILED" in log and
                mutation in hits and steps and (folder / filename).stat().st_size > 0,
                f"{folder.name} did not produce the expected {mutation} counterexample. " + log[-480:])
        return (folder.name, mutation, int(steps[-1]), ", ".join(hits),
                f"{folder.name}/{filename}")
    require(rc == 0 and "Status: PASSED" in log, f"{folder.name}/{phase} failed. " + log[-480:])
    if phase == "induction":
        require("Temporal induction successful" in log, "Missing induction success marker in log")
    if phase != "cover":
        return []
    reached, pending = [], []
    for line in log.splitlines():
        hit = re.search(r"Reached cover statement in step (\d+) at .*?: (\S+)", line)
        if hit:
            pending.append((hit[2], int(hit[1])))
        trace = re.search(r"Writing trace to VCD file: (cover\d+\.vcd)", line)
        if trace:
            require((folder / trace[1]).stat().st_size > 0, "Missing witness trace")
            reached.extend((folder.name, name, step, f"{folder.name}/{trace[1]}")
                           for name, step in pending)
            pending.clear()
    require(not pending, f"{folder.name} missing witness")
    return reached


def history(work):
    # Preserve the original SAT induction, including the independent shift history.
    folder = work / "history"
    for item in ("formal/fifo8.ys", "formal/fifo8_properties.svh", "src/" + FIFO):
        (folder / item).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / item, folder / item)
    rc, log = run(folder, "sat", ["yosys", "-s", "formal/fifo8.ys"])
    require(rc == 0 and "Induction step proven: SUCCESS!" in log and
            "Base case for induction length" in log and "Import proof for assert" in log,
            "Original FIFO induction failed. " + log[-540:])
    print("PROVED  original FIFO ordering and history (SAT induction)", flush=True)


def write_csv(path, fields, rows):
    with path.open("w", newline="", encoding="utf-8") as f:
        out = csv.writer(f)
        out.writerow(fields)
        out.writerows(rows)


def campaign(work, report, quick, jobs):
    versions = [subprocess.check_output(cmd, text=True).strip()
                for cmd in (["yosys", "-V"], ["z3", "--version"])]
    monitors = {name: resource("formal/exp7/" + name) for name in MONITORS}
    inputs = {path: (ROOT / path).read_bytes() for path in SOURCES}
    inputs.update({"formal/exp7/" + k: v for k, v in monitors.items()})
    inputs["tools/run_formal7.py"] = resource("tools/run_formal7.py")
    sha = subprocess.run(["git", "rev-parse", "HEAD^{tree}"], text=True, capture_output=True)
    manifest = dict(mode="quick" if quick else "full", tools=versions,
                    head_tree=sha.stdout.strip(), base_depth=BASE,
                    sha256={f: hashlib.sha256(v).hexdigest() for f, v in inputs.items()})
    (report / "manifest.json").write_text(json.dumps(manifest, indent=2)+"\n")
    print(*versions, sep="\n", flush=True)
    history(work)
    groups = [g for g in GROUPS if not quick or g != "responder"]
    rom = make_image(work) if not quick else None
    inventory, reached, caught = {}, [], []
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        tasks = {}
        # Submit the longest jobs first. Every command has an isolated log.
        for name in sorted(groups, key=lambda g: g != "responder"):
            folder = work / name
            inventory[name] = prepare(folder, name, monitors, rom)
            for phase in (["base", "induction"] if quick else ["base", "induction", "cover"]):
                depth = GROUPS[name][3] if phase == "cover" else BASE
                tasks[pool.submit(solve, folder, phase, depth)] = (name, phase)
        for future in as_completed(tasks):
            group, phase = tasks[future]
            data = future.result()
            if phase == "cover":
                require(sorted(r[1] for r in data) == inventory[group][1],
                        f"{group} missing or repeated coverage labels")
                reached.extend(data)
            print(f"PASS    {group}/{phase}", flush=True)
        if not quick:
            def control(m):
                key, kind, before, after, target, bound = m
                folder = work / key
                prepare(folder, kind, monitors, rom, (before, after))
                return solve(folder, "counterexample", bound, target)
            for future in as_completed([pool.submit(control, m) for m in MUTATIONS]):
                row = future.result()
                caught.append(row)
                print(f"CAUGHT  {row[0]} -> {row[1]} at step {row[2]}", flush=True)
    require(all(((ROOT / f).read_bytes() if f in SOURCES else resource(f)) == value
                for f, value in inputs.items()),
            "Inputs changed during the campaign. Rerun from a stable checkout.")
    proved = [(g, name, "PROVED") for g in groups for name in inventory[g][0]]
    write_csv(report / "properties.csv", ["group", "property", "result"], proved)
    if not quick:
        write_csv(report / "covers.csv", ["group", "cover", "step", "vcd"], sorted(reached))
        write_csv(report / "mutations.csv", ["mutation", "expected", "step", "observed", "vcd"], sorted(caught))
    mode = "QUICK" if quick else "FULL"
    verdict = f"Experiment 7 {mode} PASS | {len(proved)} assertions proved + FIFO history"
    verdict += (" | no responder, covers or mutations" if quick else
                f" | {len(reached)} covers reached | {len(caught)}/{len(MUTATIONS)} mutations detected")
    summary = [f"## {verdict}", "", "| Scope | Inductive assertions | Reached covers |",
               "| --- | ---: | ---: |"]
    for g in groups:
        summary.append(f"| {g} | {len(inventory[g][0])} | " +
                       ("skipped" if quick else str(len(inventory[g][1]))) + " |")
    summary.extend(["", "The original FIFO history property set passed separate SAT induction."])
    if not quick:
        summary.extend(["", "The 16-word responder was proved for a single sampled pulse of 1 to "
                        "65,536 clocks. First high at F+5, high for four clocks, then rearmed.",
                        "", "Mutation logs intentionally include FAILED. Each expected assertion "
                        "and its counterexample trace were checked.", "",
                        "| Temporary mutation | Detected by | BMC step |", "| --- | --- | ---: |"])
        summary.extend(f"| {key} | {prop} | {n} |" for key, prop, n, _, _ in sorted(caught))
    (report / "summary.md").write_text("\n".join(summary)+"\n")
    return verdict


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    opts = parser.add_mutually_exclusive_group()
    opts.add_argument("--quick", action="store_true", help="Induction only, omit the responder")
    opts.add_argument("--apply", action="store_true", help="ZIP only. Stage this lab without running it")
    parser.add_argument("--jobs", type=int, choices=range(1, 9), default=3)
    args = parser.parse_args()
    require(all((ROOT / f).is_file() for f in SOURCES),
            "Run from the PinSeq24 Experiment 6 or later root.")
    require((ROOT / "src" / TOP).read_text().count("localparam IMEM_BANKED = 1;") == 1,
            "Select the 128-word banked configuration.")
    if args.apply:
        install()
        return
    report = ROOT / "test/sim_build" / ("formal7_quick" if args.quick else "formal7")
    report.mkdir(parents=True, exist_ok=True)
    status = report / "status.txt"
    status.write_text("INCOMPLETE\n")
    for name in ("summary.md", "properties.csv", "covers.csv", "mutations.csv", "manifest.json"):
        (report / name).unlink(missing_ok=True)
    print("Evidence in", report, flush=True)
    missing = [tool for tool in ("git", "yosys", "yosys-smtbmc", "z3") if not shutil.which(tool)]
    require(not missing, f"Missing {', '.join(missing)}. See docs/formal7.md or use the formal workflow.")
    with tempfile.TemporaryDirectory(prefix="pinseq7-") as tmp:
        work = Path(tmp)
        try:
            verdict = campaign(work, report, args.quick, args.jobs)
        finally:
            # Only publish fresh evidence. No generated RTL ever enters src/.
            for folder in work.iterdir():
                if folder.is_dir():
                    dest = report / folder.name
                    dest.mkdir(exist_ok=True)
                    for old in list(dest.glob("*.vcd")) + list(dest.glob("*.log")):
                        old.unlink()
                    for item in folder.iterdir():
                        if item.is_file() and item.suffix in (".log", ".vcd", ".ys", ".sv", ".svh", ".v", ".smtc"):
                            shutil.copyfile(item, dest / item.name)
                elif folder.name == "image.json":
                    shutil.copyfile(folder, report / folder.name)
    status.write_text(verdict + "\n")
    print(verdict, flush=True)


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, OSError, subprocess.SubprocessError, ValueError) as exc:
        sys.exit(f"Experiment 7 did not complete. {exc}")
