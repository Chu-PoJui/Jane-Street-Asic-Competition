#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""PinSeq24 stop-and-wait transmitter and optional 74HC595 receiver backend."""
import argparse
import json
from pathlib import Path

from learn13 import image

ROOT = Path(__file__).resolve().parents[1]
LEVELS = (16, 36, 64)
BARS = (0x01, 0x0f, 0xff)


def sender(symbol, attempts=3):
    """P0 output. P1..3 echo the accepted class, P7 is NACK. P4..6 are local."""
    if type(symbol) is not int or not 1 <= symbol <= 3:
        raise ValueError("symbol must be 1..3")
    if type(attempts) is not int or not 1 <= attempts <= 255:
        raise ValueError("attempts must be 1..255, including the initial transmission")
    return f"""SETIO 0x71 0 8
DELAY 8
COUNT {attempts}
send: PIN 0 1 100
PIN 0 0 10
PIN 0 1 {LEVELS[symbol-1]}
PIN 0 0 10
PIN 0 1 {LEVELS[symbol%3]}
PIN 0 0 10
BR HI 7 negative
BR HI {symbol} positive
OUTM 0x70 0x20 3
BR AL retry
negative: DELAY 1
OUTM 0x70 0x10 4
retry: OUTM 0x70 0 1
DELAY 112
LOOP send
OUTM 0x70 0x30 4
HALT RELEASE
positive: OUTM 0x70 0x40 4
HALT RELEASE
"""


def indicator(unroll=1, ticks=4):
    """Keep the Exp 16 handshake. Each accepted command writes one full bar state."""
    if type(unroll) is not int or unroll not in (1,2,4,8):
        raise ValueError("unroll must divide eight")
    if type(ticks) is not int or not 2 <= ticks <= 5:
        raise ValueError("ticks must be 2..5")
    src = (ROOT/"programs/pair16.asm").read_text()
    for pin, bar in enumerate(BARS,1):
        before = f"ok{pin}: OUTM 0xfe {1<<pin} 3\nBR AL clear\n"
        if src.count(before) != 1:
            raise ValueError("unexpected Exp 16 reply block")
        src = src.replace(before, before.replace("AL clear",f"AL show{pin}"))
        src += f"show{pin}: OUTM 0xfe 0 1\nLDI TX {bar}\nBR AL shift\n"
    body = []
    if unroll < 8:
        body.append(f"COUNT {8//unroll}")
    for i in range(unroll):
        body.extend([("bit: " if i==0 and unroll<8 else "")+f"SHOUT 4 MSB {ticks}",
                     f"PIN 5 1 {ticks}", "PIN 5 0 1"])
    if unroll < 8:
        body.append("LOOP bit")
    body.extend(["PIN 6 1 3","OUTM 0xfe 0 1","BR AL seek"])
    return src + "shift: " + "\n".join(body) + "\n"


def export(out, symbol=1, attempts=3, unroll=1, ticks=4):
    programs = {"sender":sender(symbol,attempts),
                "pair":(ROOT/"programs/pair16.asm").read_text(),
                "indicator":indicator(unroll,ticks)}
    blobs = {k:image(s) for k,s in programs.items()}
    out.mkdir(parents=True, exist_ok=False)
    manifest = {}
    for k,s in programs.items():
        (out/(k+".asm")).write_text(s)
        (out/(k+".bin")).write_bytes(blobs[k])
        manifest[k] = dict(words=len(blobs[k])//3,extended=len(blobs[k])>192)
    (out/"manifest.json").write_text(json.dumps(manifest,indent=2)+"\n")
    return manifest


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--symbol",type=int,default=1)
    p.add_argument("--attempts",type=int,default=3)
    p.add_argument("--unroll",type=int,default=1)
    p.add_argument("--ticks",type=int,default=4)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    try:
        print(export(a.out,a.symbol,a.attempts,a.unroll,a.ticks))
    except (ValueError,OSError) as exc:
        p.error(str(exc))
