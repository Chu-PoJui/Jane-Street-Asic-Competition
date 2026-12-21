"""PinSeq24 24-bit word assembler. Numbers decimal/hex. Labels are case sensitive."""

import argparse
from pathlib import Path

OPS = ["HALT", "PIN", "OUTM", "DIRM", "ODM", "SETIO", "SHOUT", "SHIN", "DELAY", "TMO", "WAIT", "COUNT", "LOOP", "LDI", "BR", "CMPW", "BGEW", "PULL", "PUSH"]
BGEW_HI = 19  # Keep all 13 immediate bits when branching to words 64..127.
CONDS = ["AL", "GE", "LT", "EQ", "HI", "LO", "TXNE", "RXSPACE"]
EVENTS = ["LOW", "HIGH", "RISE", "FALL"]
CAP = ["NONE", "START", "STOP"]


def encode(op, args, symbols, depth):
    base = OPS.index(op) << 19

    def integer(x, limit, low=0):
        n = int(x, 0)
        if not low <= n <= limit:
            raise ValueError(f"{n} outside {low}..{limit}")
        return n

    def dest(label):
        addr = symbols.get(label, depth)
        if addr >= depth:
            raise ValueError("undefined branch target " + label)
        return addr

    if op in ("PULL", "PUSH"):
        if not args:
            return base
        if args == ["WAIT"]:
            return base | 1
        raise ValueError(f"{op} accepts only optional WAIT")
    if op == "HALT":
        (mode,) = args
        return base | ["RELEASE", "HOLD"].index(mode)
    if op in ("PIN", "SHOUT", "SHIN"):
        p, mode, d = args
        f = integer(mode, 1) if op == "PIN" else ["LSB", "MSB"].index(mode)
        return base | (integer(p, 7) << 16) | (f << 15) | (integer(d, 4096, 1) - 1)
    if op in ("OUTM", "DIRM", "ODM", "SETIO"):
        a, v, d = args
        return (
            base
            | (integer(a, 255) << 11)
            | (integer(v, 255) << 3)
            | (integer(d, 8, 1) - 1)
        )
    if op in ("DELAY", "TMO"):
        (n,) = args
        return base | (integer(n, 65536, 1) - 1)
    if op == "WAIT":
        p, event, cap, d = args
        return (
            base
            | (integer(p, 7) << 16)
            | (EVENTS.index(event) << 14)
            | (CAP.index(cap) << 12)
            | (integer(d, 4096, 1) - 1)
        )
    if op == "COUNT":
        (n,) = args
        return base | integer(n, 255, 1)
    if op == "LOOP":
        (target,) = args
        return base | dest(target)
    if op == "LDI":
        reg, value = args
        return base | (["TX", "RX"].index(reg) << 18) | integer(value, 255)
    if op == "BR":
        if args[0] in ("HI", "LO"):
            cond, p, target = args
        else:
            cond, target = args
            p = "0"
        return base | (integer(p, 7) << 16) | (CONDS.index(cond) << 13) | dest(target)
    if op == "CMPW":
        (n,) = args
        return base | integer(n, 65535)
    if op == "BGEW":
        n, target = args
        addr = dest(target)
        if addr >= 64:
            base = BGEW_HI << 19
        return base | (integer(n, 8191) << 6) | (addr & 63)
    raise ValueError(op)


def assemble(text, *, extended=False):
    """Default to 64 words. --extended changes assembly only, not the host protocol."""
    limit = 128 if extended else 64
    ops = []
    labels = {}
    for n, line in enumerate(text.splitlines(), 1):
        s = line.partition("#")[0].strip()
        if ":" in s:
            a, s = s.split(":", 1)
            if not a.isidentifier() or a in labels:
                raise ValueError(f"line {n} invalid label")
            labels[a] = len(ops)
        fields = s.replace(",", " ").split()
        if fields:
            ops.append((n, fields[0].upper(), fields[1:]))
    if not 1 <= len(ops) <= limit:
        raise ValueError(f"1..{limit} words required")
    image = []
    for n, op, args in ops:
        try:
            image.append(encode(op, args, labels, len(ops)))
        except (ValueError, IndexError) as exc:
            raise ValueError(f"line {n} {op} {args} - {exc}") from exc
    return image


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("source", type=Path)
    ap.add_argument("-o", type=Path)
    ap.add_argument("--extended", action="store_true",
                    help="allow 128 words (host must send command 7 data 3 before LOAD)")
    a = ap.parse_args()
    words = assemble(a.source.read_text(encoding="utf8"), extended=a.extended)
    if a.o:
        a.o.write_bytes(b"".join(w.to_bytes(3, "little") for w in words))
    for pc, w in enumerate(words):
        print(f"{pc:02d}  {w:06X}")
