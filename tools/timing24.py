# SPDX-License-Identifier: Apache-2.0
"""Assemble PinSeq24 timing contracts and recheck the emitted 24-bit words."""
import argparse
from dataclasses import dataclass, field
import json
from pathlib import Path

from asm24 import assemble
from paths24 import TimingError, VariableTime, analyze, successors

LIMITS = {"DELAY": 65536, "PIN": 4096, "SHIN": 4096, "SHOUT": 4096,
          "OUTM": 8, "DIRM": 8, "ODM": 8, "SETIO": 8}


@dataclass
class Instruction:
    op: str
    args: list
    names: list
    auto: bool = False
    before: int = 0
    after: int = 0


@dataclass
class Contract:
    line: int
    kind: str
    start: str
    endpoints: list
    request: str = ""
    target: int = 0
    info: dict = field(default_factory=dict)


@dataclass
class Image:
    source: str
    words: list
    body: dict
    report: list


def parse(text):
    ops, pending, labels, requests = [], [], {}, []
    hz = None
    for n, line in enumerate(text.splitlines(), 1):
        s = line.partition("#")[0].strip()
        if not s:
            continue
        fields = s.replace(",", " ").split()
        if s.startswith("."):
            kind = fields[0][1:]
            args = fields[1:]
            if kind == "clock":
                if hz is not None or len(args) != 1 or not args[0].isdecimal() or int(args[0]) < 1:
                    raise TimingError(f"line {n} expected one positive .clock in Hz")
                hz = int(args[0])
            elif kind == "report" and len(args) >= 2:
                requests.append(Contract(n, kind, args[0], args[1:]))
            elif kind in ("balance", "check", "period") and len(args) >= 3:
                requests.append(Contract(n, kind, args[0], args[2:], args[1]))
            else:
                raise TimingError(f"line {n} invalid directive or missing endpoint")
            continue
        if ":" in s:
            label, s = s.split(":", 1)
            label = label.strip()
            if not label.isidentifier() or label in labels:
                raise TimingError(f"line {n} invalid or duplicate label {label!r}")
            labels[label] = len(ops)
            pending.append(label)
        fields = s.replace(",", " ").split()
        if fields:
            op, args = fields[0].upper(), fields[1:]
            auto = bool(op in LIMITS and args and args[-1].upper() == "AUTO")
            if auto:
                args[-1] = "1"
            ops.append(Instruction(op, args, pending, auto))
            pending = []
    if pending:
        raise TimingError("trailing label needs an instruction")
    for c in requests:
        start = c.start.removeprefix("@")
        for name in [start, *c.endpoints]:
            if name not in labels:
                raise TimingError(f"line {c.line} unknown label {name!r}")
        if len({labels[name] for name in c.endpoints}) != len(c.endpoints):
            raise TimingError(f"line {c.line} duplicate endpoint")
        c.info = dict(line=c.line, kind=c.kind, start=c.start, endpoints=c.endpoints)
        if c.kind == "report" or (c.kind == "balance" and c.request.lower() == "auto"):
            continue
        request = c.request.lower()
        if request.endswith("baud"):
            if not hz or not request[:-4].isdecimal() or int(request[:-4]) < 1:
                raise TimingError(f"line {c.line} need .clock and a positive integer baud rate")
            rate = int(request[:-4])
            c.target = (2*hz + rate) // (2*rate)  # nearest, positive ties round up
            if c.target:
                c.info.update(clock_hz=hz, baud=rate, actual_baud=hz/c.target,
                              error_percent=100*(hz/(rate*c.target)-1))
        elif request.isdecimal():
            c.target = int(request)
        if c.target < 1:
            raise TimingError(f"line {c.line} target must be at least 1 clock")
    return ops, labels, requests


def emit(ops, extended):
    """Keep labels on the first padding instruction. Record actual operation PCs."""
    lines, body = [], {}
    pc = 0

    def delay(total):
        nonlocal pc
        if total > 128*65536:
            raise TimingError("delay alone exceeds the entire instruction memory")
        while total:
            part = min(65536, total)
            lines.append(f"    DELAY {part}")
            total -= part
            pc += 1

    for item in ops:
        lines.extend(label + ":" for label in item.names)
        delay(item.before)
        for label in item.names:
            body[label] = pc
        lines.append("    " + " ".join([item.op, *item.args]))
        pc += 1
        delay(item.after)
    source = "\n".join(lines) + "\n"
    # The original assembler owns all instruction encodings and label relocation.
    words = assemble(source, extended=extended)
    return Image(source, words, body, [])


def measure(img, c):
    first = img.body[c.start.removeprefix("@")]
    ends = [img.body[label] for label in c.endpoints]
    a = analyze(img.words, first, ends, matched=c.start.startswith("@"))
    return {name: a.ranges[img.body[name]] for name in c.endpoints}, a.visited


def compile_text(text, *, extended=False):
    ops, labels, requests = parse(text)
    img = emit(ops, extended)
    # Periods are solved first, in source order, then local endpoint padding.
    # A final independent pass over every contract catches interacting edits.
    for kind in ("period", "balance"):
        for c in requests:
            if c.kind != kind:
                continue
            times, region = measure(img, c)
            c.info["before"] = times
            if any(lo != hi for lo, hi in times.values()):
                raise TimingError(f"line {c.line} unequal paths to a shared endpoint {times}")
            costs = {label: t[0] for label, t in times.items()}
            if c.kind == "period":
                item = ops[labels[c.start.removeprefix("@")]]
                if not item.auto or len(set(costs.values())) != 1:
                    raise TimingError(f"line {c.line} need one AUTO duration and uniform overhead")
                overhead = next(iter(costs.values())) - 1
                duration = c.target - overhead
                if duration < 1:
                    raise TimingError(f"line {c.line} period too short for overhead {overhead}")
                native = min(duration, LIMITS[item.op])
                item.args[-1] = str(native)
                item.after = duration - native
                item.auto = False
                c.info.update(overhead=overhead, duration=duration, extra_delay=item.after)
            else:
                c.target = c.target or max(costs.values())
                padding = {label: c.target-cost for label, cost in costs.items()}
                if min(padding.values()) < 0:
                    raise TimingError(f"line {c.line} deadline {c.target} shorter than {costs}")
                for label, amount in padding.items():
                    if not amount:
                        continue
                    item, dest = ops[labels[label]], img.body[label]
                    if item.before or dest == 0 or dest in region:
                        raise TimingError(f"line {c.line} cannot pad this entry {label}")
                    for pc, word in enumerate(img.words):
                        if pc not in region and any(p == dest for p, _ in successors(pc, word)):
                            raise TimingError(f"line {c.line} extra predecessor PC {pc} to {label}")
                    item.before = amount
                c.info["padding"] = padding
            img = emit(ops, extended)
    if any(op.auto for op in ops):
        raise TimingError("unresolved AUTO duration needs a .period directive")
    for c in requests:
        try:
            ranges, _ = measure(img, c)
        except VariableTime as exc:
            if c.kind != "report":
                raise TimingError(f"line {c.line} cannot certify {exc}") from exc
            c.info.update(status="UNRESOLVED", reason=str(exc))
        else:
            if c.kind != "report":
                if any(pair != (c.target, c.target) for pair in ranges.values()):
                    raise TimingError(f"line {c.line} expected {c.target} clocks, got {ranges}")
                c.info["target"] = c.target
            all_times = {t for pair in ranges.values() for t in pair}
            c.info.update(status="FIXED" if len(all_times) == 1 else "RANGE", cycles=ranges)
        img.report.append(c.info)
    return img


def write_image(img, prefix):
    prefix = Path(prefix)
    prefix.parent.mkdir(parents=True, exist_ok=True)
    Path(str(prefix)+".asm").write_text(img.source, encoding="utf-8")
    Path(str(prefix)+".bin").write_bytes(b"".join(w.to_bytes(3, "little") for w in img.words))
    doc = dict(words=len(img.words), operation_pc=img.body, contracts=img.report)
    Path(str(prefix)+".json").write_text(json.dumps(doc, indent=2)+"\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--extended", action="store_true", help="allow 128 words")
    parser.add_argument("-o", "--prefix", help="prefix for .asm, .bin and .json")
    args = parser.parse_args()
    try:
        img = compile_text(args.source.read_text(encoding="utf-8"), extended=args.extended)
        if args.prefix:
            if args.source.resolve() in [Path(args.prefix+s).resolve() for s in (".asm", ".bin", ".json")]:
                raise TimingError("output prefix would overwrite input")
            write_image(img, args.prefix)
        print(f"{len(img.words)} words")
        for c in img.report:
            print(json.dumps(c))
    except (OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
