# SPDX-License-Identifier: Apache-2.0
"""PinSeq24 Exp 9. Build the image and audit changes on the external pins."""
from collections import defaultdict
import csv

from timing24 import TimingError, compile_text, write_image


def require(ok, why):
    if not ok:
        raise ValueError(why)


def build(root, out):
    text = (root / "programs/uart_spi_bridge.tasm").read_text()
    image = compile_text(text)
    require(len(image.words) == 61 and len(image.report) == 25 and
            all(c["status"] == "FIXED" for c in image.report), "size or timing contract")
    require([c["duration"] for c in image.report if c["kind"] == "period"] == [22, 22],
            "bit duration")
    require(image.body["listen"] == 3 and image.body["full"] == 56 and
            image.body["framing"] == 60, "terminal PC changed")
    write_image(image, out / "bridge")
    changes = [
        ("early route", "FALL NONE 30", "FALL NONE 29"),
        ("mode 0 start", "PIN 4 0 6", "PIN 4 0 5"),
        ("mode 3 start", "PIN 5 0 6", "PIN 5 0 7"),
        ("unbalanced data", "mosi1_0:  PIN 1 1 2", "mosi1_0:  PIN 1 1 3"),
        ("unbalanced reply", "hi3:      PIN 6 1 2", "hi3:      PIN 6 1 1"),
        ("early capture", "rise3:    PIN 3 1 2", "rise3:    PIN 3 1 1"),
        ("short frame", "COUNT 8", "COUNT 7"),
        ("short error flag", "bad:      PIN 6 0 60", "bad:      PIN 6 0 59"),
    ]
    with (out / "mutations.csv").open("w", newline="") as f:
        rows = csv.writer(f)
        rows.writerow(["mutation", "before", "after", "diagnostic"])
        for name, before, after in changes:
            require(before in text, "missing mutation site " + name)
            try:
                compile_text(text.replace(before, after, 1))
            except TimingError as err:
                require("expected " in str(err) or "unequal paths" in str(err), str(err))
                rows.writerow([name, before, after, str(err)])
            else:
                raise ValueError("undetected timing mutation " + name)
    return "61 words (183 bytes), 25 fixed contracts, 8/8 timing mutations rejected"


def read(out, name):
    with (out / (name + ".csv")).open(newline="") as f:
        return [{k: (v if k == "burst" or v == "" else int(v)) for k, v in r.items()}
                for r in csv.DictReader(f)]


SETS = {"frames": "edges", "rates": "rate_edges", "restart": "restart_edges",
        "deadline": "deadline_edges", "probes": "probe_edges"}


def audit_edges(r, events):
    """Separate offline decoder. Use edge tables, never the simulator's internals."""
    key = r["burst"], r["frame"]
    require(events and events[0][0] == 0, f"{key}: no initial pin values")
    wire, prev = [], -1
    for t, inp, out in events:
        require(prev < t < r["cycles"] and (inp & ~0x85) == (out & ~0x7a) == 0,
                f"{key}: malformed edge at {t}")
        if prev >= 0:
            require((inp | out) != word, f"{key}: redundant event")
            wire.extend([word] * (t - prev))
        prev, word = t, inp | out
    wire.extend([word] * (r["cycles"] - prev))

    def changes(pin, level):
        mask = 1 << pin
        return [i for i in range(1, len(wire))
                if (wire[i] ^ wire[i-1]) & mask and bool(wire[i] & mask) == level]

    def byte(pin, times):
        return sum(((wire[t] >> pin) & 1) << i for i, t in enumerate(times))

    mode = 3 if wire[31] & 128 else 0
    cs = 5 if mode else 4
    require(r["mode"] == mode and changes(cs, 0) == [r["cs"]] == [38] and
            changes(cs, 1) == [r["cs_release"]] == [558]
            and all(v & (1 << (9-cs)) for v in wire), f"{key}: CS")
    rises = [i for i in changes(3, 1) if not wire[i] & (1 << cs)]
    falls = [i for i in changes(3, 0) if not wire[i] & (1 << cs)]
    require(rises == list(range(100, 521, 60)) and
            falls == [i + (-30 if mode else 30) for i in rises] and
            (r["sck_first"], r["sck_last"]) == (rises[0], rises[-1]), f"{key}: SCK")
    require(byte(0, [i-10 for i in rises]) == byte(1, rises) == r["spi_out"], f"{key}: MOSI")
    require(byte(0, [r["rx_ticks"] * (1+i) + 20 for i in range(8)]) == r["uart_in"],
            f"{key}: input stimulus")
    start = changes(6, 0)[0]
    require(start == r["tx_start"] == 44 and
            byte(2, [i+1 for i in rises]) == byte(6, [i+34 for i in rises]) == r["uart_out"],
            f"{key}: UART reply")
    require((wire[570] & 1) == r["input_stop"] == (wire[594] >> 6 & 1),
            f"{key}: framing")
    require(r["rx_fifo"] == (byte(2, rises) if r["input_stop"] else ""), f"{key}: FIFO")


def audit(out, quick=False):
    groups, ticks = {}, {}
    for group, filename in SETS.items():
        rows = groups[group] = read(out, group)
        trace = defaultdict(list)
        for e in read(out, filename):
            trace[e["burst"], e["frame"]].append((e["t"], e["uio_in"], e["uio_out"]))
        for r in rows:
            key = r["burst"], r["frame"]
            events = trace.pop(key)
            audit_edges(r, events)
            require(key not in ticks, f"duplicate frame {key}")
            ticks[key] = events
        require(not trace, f"unexpected traces for {group}")
    normal = groups["frames"]
    n = 1 if quick else 64
    require([(r["burst"], r["frame"]) for r in normal] ==
            [(f"run{i:02d}", j) for i in range(n) for j in range(8)], "missing traffic")
    for r in normal:
        require(r["uart_in"] == r["spi_out"] and
                r["target_byte"] == r["uart_out"] == r["rx_fifo"] and
                r["cycles"] == (645 if r["frame"] == 7 else 600), "traffic or spacing")
    for mode in (0, 3):
        part = [r for r in normal if r["mode"] == mode]
        require(len(part) == 4*n and all(len({r[c] for r in part}) == 4*n
                for c in ("uart_in", "target_byte")), "insufficient mode or byte coverage")
    require({(a["mode"], b["mode"]) for a, b in zip(normal, normal[1:])
             if a["burst"] == b["burst"]} == {(0, 0), (0, 3), (3, 0), (3, 3)}, "route transitions")
    rates, restart, deadline, probes = (groups[g] for g in ("rates", "restart", "deadline", "probes"))
    require([r["rx_ticks"] for r in rates] == list(range(56, 65)) and
            [r["spi_out"] for r in rates] == [0x95] + [0x55]*7 + [0xd5] and
            [r["input_stop"] for r in rates] == [1]*8 + [0], "rate margins")
    require(len(restart) == 10 and [r["rx_fifo"] for r in restart[:2]] == [0x73, ""] and
            restart[1]["spi_out"] == 0xfd and all(r["input_stop"] for r in restart[2:]),
            "framing fault or restart")
    timeout = read(out, "timeout")
    require(timeout == [dict(first_sample=1026, fault_cycle=1027, fault=4, pc=3, oe=0,
                            accepted_sample=1025, recovered_frames=8)] and len(deadline) == 8,
            "timeout tie")
    unique = {(r["mode"], r["probe_bit"], r["probe_offset"]) for r in probes}
    splits = sum(r["rx_fifo"] != r["uart_out"] for r in probes)
    require(len(unique) == len(probes) == (8 if quick else 64) and splits*4 == len(probes) and
            all((r["probe_offset"] == 1) == (r["rx_fifo"] != r["uart_out"]) for r in probes),
            "MISO window")
    lines = [
        f"{n} x 8 frames, {8*n} nominal transfers, 1 load, no host commands inside bursts",
        f"Mode 0 and 3, {4*n} bytes per mode in each direction, {64*n} selected SCK rising edges",
        "CS at F+38, UART reply start F+44, first SCK rise F+100, zero latency spread",
        "RX 0x55: 57..63 clocks/bit correct, 56 silent corruption, 64 bad stop (isolated frames)",
        "Bad stop: SPI already sent, receipt suppressed, restart OK. Timeout: CLEAR/reload OK",
        f"MISO injection: {splits}/{len(probes)} expected splits, only at +1 clock",
    ]
    return lines, groups, ticks
