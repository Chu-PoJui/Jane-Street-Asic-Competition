#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Select the lowest-latency measured indicator image under explicit constraints."""
import argparse
import csv
import json
from pathlib import Path
from link17 import indicator
from learn13 import image


def choose(rows,budget=128,minimum=4,deadline=None):
    if type(budget) is not int or not 1<=budget<=128 or type(minimum) is not int or not 2<=minimum<=5:
        raise ValueError("word budget 1..128, minimum ticks 2..5")
    if deadline is not None and (type(deadline) is not int or deadline<=0):
        raise ValueError("positive deadline required")
    if len(rows)!=16 or {(r["unroll"],r["ticks"]) for r in rows}!={(u,h) for u in (1,2,4,8) for h in range(2,6)}:
        raise ValueError("need all 16 measured configurations")
    for r in rows:
        u,h=r["unroll"],r["ticks"]
        cycles=13+8*(2*h+1)+(1+8//u if u<8 else 0)
        if (r["words"]*3!=len(image(indicator(u,h))) or r["fall_to_latch"]!=cycles or
                r["updates"]!=3 or r["max_bit_period"]!=2*h+1+(u<8)):
            raise ValueError("inconsistent schedule")
    fits=[r for r in rows if r["words"]<=budget and r["ticks"]>=minimum and
          (deadline is None or r["fall_to_latch"]<=deadline)]
    if not fits:
        raise ValueError("no measured design meets the constraints")
    return min(fits,key=lambda r:(r["fall_to_latch"],r["words"]))


def save(csv_path,out,budget,minimum,deadline):
    with csv_path.open(newline="") as f:
        rows=[{k:int(v) for k,v in r.items()} for r in csv.DictReader(f)]
    choice=choose(rows,budget,minimum,deadline)
    src=indicator(choice["unroll"],choice["ticks"])
    out.mkdir(parents=True,exist_ok=False)
    (out/"selected.asm").write_text(src)
    (out/"selected.bin").write_bytes(image(src))
    (out/"choice.json").write_text(json.dumps(choice,indent=2)+"\n")
    return choice


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("schedules",type=Path)
    p.add_argument("--budget",type=int,default=128)
    p.add_argument("--min-ticks",type=int,default=4)
    p.add_argument("--deadline",type=int)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    try:
        print(save(a.schedules,a.out,a.budget,a.min_ticks,a.deadline))
    except (ValueError,OSError) as exc:
        p.error(str(exc))
