# SPDX-License-Identifier: Apache-2.0
"""Validate the full or quick RTL FST against all Exp 9 CSV frames using fst2vcd."""
from collections import defaultdict
import csv
from pathlib import Path
import subprocess
import sys

from bridge9 import audit, require


def samples(pipe):
    """Keep top-level ports only. Yield settled values for actual rising edges."""
    names, top, ps = {}, False, False
    for line in pipe:
        if line.strip() == b"1ps":
            ps = True
        if line.startswith(b"$scope"):
            top = line.split()[2] == b"tb"
        if line.startswith(b"$upscope"):
            top = False
        if top and line.startswith(b"$var"):
            parts = line.split()
            names[parts[3]] = parts[4].decode()
        if line.startswith(b"$enddefinitions"):
            break
    require(ps and set(names.values()) >= {"clk", "rst_n", "ui_in", "uo_out",
                                          "uio_in", "uio_out", "uio_oe"}, "FST header")
    values, edge = {}, False
    for line in pipe:
        if line.startswith(b"#"):
            if edge:
                yield time, values
            time, edge = int(line[1:]), False
        elif line.startswith(b"b"):
            raw, code = line[1:].split()
            if code in names:
                values[names[code]] = int(raw, 2) if raw.isdigit() else None
        elif line[0:1] in b"01" and line[1:].strip() in names:
            name = names[line[1:].strip()]
            values[name] = int(line[:1])
            if name == "clk" and values[name]:
                edge = True
    if edge:
        yield time, values


def check(folder, quick=False):
    _, rows, traces = audit(folder / "bridge", quick)
    targets = defaultdict(list)
    for group in rows.values():
        for row in group:
            targets[row["burst"]].append(row)
    # Each entry is one accepted START. The empty burst is the timeout case.
    plan = list(targets)
    plan.insert(plan.index("deadline"), "timeout")
    index, active, records, total, loads = 0, None, [], 0, 0
    previous_ack = 0
    wave = subprocess.Popen(["fst2vcd", str(folder / "tb.fst")], stdout=subprocess.PIPE)
    try:
        with wave.stdout as pipe:
            for t, v in samples(pipe):
                if not v.get("rst_n"):
                    previous_ack = 0
                    continue
                req, status = v["ui_in"], v["uo_out"]
                ack, value = status >> 7, status & 127
                if ack != previous_ack:
                    require(active is None and ack == req >> 7, f"unexpected host command {t}")
                    previous_ack = ack
                    if req & 112 == 16:
                        loads += 1
                    if req & 127 == 64:
                        require(index < len(plan) and value == 64, "unexpected START")
                        active, start, held = plan[index], t, req
                        seq = targets[active]
                        first = {"rate": 48, "deadline": 1025}.get(active, 8)
                        last = first + sum(r["cycles"] for r in seq) - 1 if seq else 1027
                        frame = step = checks = 0
                        require(loads == (0 if active in ("late", "restart") or
                                active.startswith(("run", "probe")) and active not in ("run00", "probe0")
                                else 366), f"{active}: unexpected LOAD count {loads}")
                if active is None:
                    continue
                delta, remainder = divmod(t-start, 16666)
                require(not remainder and held == req and delta <= last, f"{active}: clock or host")
                expected = 64 if delta < last else (32 if seq else 4)
                require(value == expected, f"{active}: status at {delta}")
                if delta and delta < first:
                    require((v["uio_out"], v["uio_oe"]) == (112, 122), f"{active}: idle {delta}")
                if not seq and delta == last:
                    require(v["uio_oe"] == 0, "timeout must release pins")
                if seq and delta >= first:
                    row = seq[frame]
                    events = traces[active, frame]
                    position = delta-first
                    if step+1 < len(events) and events[step+1][0] == position:
                        step += 1
                    _, inp, out = events[step]
                    require((v["uio_in"], v["uio_out"], v["uio_oe"]) == (inp, out, 122),
                            f"{active} frame {frame} cycle {position} at {t} ps")
                    checks += 1
                    if position+1 == row["cycles"]:
                        first += row["cycles"]
                        frame += 1
                        step = 0
                if delta == last:
                    require(frame == len(seq) and checks == sum(r["cycles"] for r in seq), "incomplete")
                    records.append([active, start, t, loads, len(seq), checks, 0])
                    index += 1
                    total += checks
                    active, loads = None, 0
    finally:
        wave.wait()
    require(wave.returncode == 0 and index == len(plan) and active is None, "incomplete FST")
    require(total == sum(r["cycles"] for group in rows.values() for r in group), "cycle count")
    return records


if __name__ == "__main__":
    folder = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("test/sim_build/exp9")
    checks = check(folder, "--quick" in sys.argv)
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(["burst", "start_ps", "end_ps", "load_digits", "frames", "frame_clocks",
                     "intervening_host_commands"])
    writer.writerows(checks)
