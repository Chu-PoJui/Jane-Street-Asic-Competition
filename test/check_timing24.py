# SPDX-License-Identifier: Apache-2.0
"""Static controls for the timing assembler. No HDL tools required."""
import csv
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from asm24 import assemble
from paths24 import analyze, clocks
from timing24 import compile_text, write_image


def program(name):
    return (ROOT / "programs" / name).read_text(encoding="utf-8")


def save(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)


def rejection_inputs():
    resp = program("responder.tasm")
    uart = program("uart_tx.tasm")
    cross = (".balance @fall auto slow fast\nWAIT 0 RISE START 1\n"
             "fall: WAIT 0 FALL STOP 1\nBGEW 120 fast\nDELAY 1\n"
             "slow: BR AL tail\nfast: BR AL tail\ntail: BGEW 1 last\n")
    suffix = "last: HALT HOLD"
    cases = [
        ("unbalanced", resp.replace(".balance @fall auto", ".check @fall 3"), "expected 3"),
        ("infeasible", resp.replace("auto", "2"), "deadline 2"),
        ("wait_issue", resp.replace("@fall", "fall"), "WAIT latency"),
        ("blocking_pull", ".check a 1 b\na: PULL WAIT\nb: HALT HOLD", "blocking FIFO"),
        ("blocking_push", ".balance a auto b\na: PUSH WAIT\nb: HALT HOLD", "blocking FIFO"),
        ("internal_wait", ".check a 2 b\na: DELAY 1\nWAIT 0 HIGH NONE 1\nb: HALT HOLD", "WAIT latency"),
        ("poll_loop", ".check a 1 b\na: BR LO 0 a\nb: HALT HOLD", "control-flow cycle"),
        ("reset_loop", ".check a 2 b\na: COUNT 2\nLOOP a\nb: HALT HOLD", "control-flow cycle"),
        ("merged", ".balance a auto b\na: BR HI 0 b\nDELAY 1\nb: HALT HOLD", "shared endpoint"),
        ("external_entry", ".balance a 3 b\nBR AL b\na: DELAY 1\nb: HALT HOLD", "extra predecessor"),
        ("unknown", ".check a 1 typo\na: DELAY 1\nb: HALT HOLD", "unknown label"),
        ("missing_path", ".check a 1 b\na: HALT HOLD\nb: HALT HOLD", "before a declared"),
        ("unreachable", ".check a 1 b c\na: BR AL b\nb: HALT HOLD\nc: HALT HOLD", "unreachable"),
        ("bad_anchor", ".check @a 1 b\na: DELAY 1\nb: HALT HOLD", "WAIT anchor"),
        ("bad_threshold", resp.replace("120 long", "8192 long"), "outside"),
        ("bit_too_short", uart.replace("data 115200baud", "data 1"), "period too short"),
        ("baud_without_clock", uart.replace(".clock 60000000", ""), "need .clock"),
        ("dangling_auto", "a: PIN 0 1 AUTO\nb: HALT HOLD", "unresolved AUTO"),
        ("duplicate", ".check a 1 b b\na: DELAY 1\nb: HALT HOLD", "duplicate endpoint"),
        ("interacting", ".period a 4 b\n.period c 3 b\na: DELAY AUTO\nc: DELAY AUTO\nb: HALT HOLD",
         "expected 4"),
        ("legacy_overflow", cross + "DELAY 1\n"*56 + suffix, "1..64"),
        ("extended_overflow", cross + "DELAY 1\n"*120 + suffix, "1..128"),
    ]
    return cases


def run(out=None):
    if not __debug__:
        raise RuntimeError("Python assertions must be enabled")
    legacy = sorted((ROOT / "programs").glob("*.asm"))
    for path in legacy:
        src = path.read_text(encoding="utf-8")
        assert compile_text(src, extended=True).words == assemble(src, extended=True), path
    resp = compile_text(program("responder.tasm"))
    uart = compile_text(program("uart_tx.tasm"))
    bounds = compile_text(program("event_bounds.tasm"))
    assert resp.words == assemble(program("responder.asm"))
    assert uart.words == assemble(program("uart_tx.asm"))
    assert resp.report[0]["padding"] == {"long": 1, "medium": 0, "short": 0}
    assert uart.report[-1]["cycles"] == {"done": (5211, 5211)}
    assert [x["status"] for x in bounds.report] == ["UNRESOLVED", "FIXED"]
    assert compile_text(".report a b\na: BR HI 0 b\nDELAY 8\nb: HALT HOLD").report[0][
        "cycles"] == {"b": (1, 9)}
    # Counted loops, conditional fall-through, high target bit and delay splitting.
    for n in (1, 2, 8, 255):
        image = assemble(f"COUNT {n}\nloop: PIN 1 0 3\nLOOP loop\nHALT HOLD")
        assert analyze(image, 0, [3]).ranges[3] == (4*n+1, 4*n+1)
    for op, length in [("OUTM 1 1 8", 8), ("SHIN 1 LSB 4096", 4096),
                       ("PIN 0 1 1", 1), ("DELAY 65536", 65536), ("TMO 65536", 1),
                       ("WAIT 1 FALL STOP 7", 7), ("BR AL a", 1), ("SETIO 255 0 6", 6)]:
        assert clocks(assemble("a: "+op)[0], matched=True) == length
    large = compile_text(".period a 135169 b\na: PIN 0 0 AUTO\nb: HALT HOLD")
    assert large.words == assemble("PIN 0 0 4096\nDELAY 65536\nDELAY 65536\nDELAY 1\nHALT HOLD")
    cross = dict((k, s) for k, s, _ in rejection_inputs())["legacy_overflow"]
    moved = compile_text(cross, extended=True)
    assert moved.body["last"] == 64 and moved.words[7] >> 19 == 19
    assert moved.words[7] & 63 == 0
    assert analyze(moved.words, 7, [64]).ranges[64] == (1, 57)
    # Last PC 127 is legal. A high target cannot lose the 13-bit comparator.
    final = compile_text(cross.replace("last:", "DELAY 1\n"*63 + "last:").replace(
        "BGEW 1 last", "BGEW 8191 last"), extended=True)
    assert len(final.words) == 128 and final.words[7] == (19 << 19 | 8191 << 6 | 63)
    controls = []
    for name, source, expected in rejection_inputs():
        try:
            compile_text(source, extended=(name == "extended_overflow"))
        except ValueError as exc:
            assert expected in str(exc), (name, expected, exc)
            controls.append(dict(case=name, result="REJECT", diagnostic=str(exc)))
        else:
            raise AssertionError(f"unexpected acceptance of {name}")
    if out is not None:
        for name, data in [("responder", resp), ("uart_tx", uart), ("event_bounds", bounds)]:
            write_image(data, out/"build"/name)
        save(out/"rejected.csv", controls)
    return len(legacy), len(controls)


if __name__ == "__main__":
    n, bad = run(Path(sys.argv[1]) if len(sys.argv) == 2 else None)
    print(f"Static PASS | {n} legacy sources | {bad} expected rejections | both binaries match")
