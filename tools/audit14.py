#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Recalculate the adaptive experiment's metrics from archived FIFO bytes."""
import argparse
import csv
import gzip
import hashlib
import json
from pathlib import Path
from run_exp13 import check
from run_exp14 import GATES, stimuli


def read_csv(file):
    with file.open(newline="") as f:
        return list(csv.DictReader(f))


def audit(root):
    meta=json.loads((root/"metadata.json").read_text())
    label="QUICK" if meta["quick"] else "FULL"
    gl=" + TARGETED GL" if meta["gate_inputs"] else ""
    check((root/"status.txt").read_text().splitlines()[0]==f"Exp 14 {label} RTL{gl} PASS",
          "incomplete run or wrong mode")
    cases=read_csv(root/"cases.csv")
    waves=dict(stimuli(meta["quick"]))
    check([r["case"] for r in cases]==list(waves),"missing trial")
    samples={}
    for r in read_csv(root/"captures.csv"):
        key=(r["case"],r["stage"],int(r["phase"]))
        check(key not in samples,"duplicate phase")
        samples[key]=bytes.fromhex(r["fifo_hex"])
    plans=read_csv(root/"frontier.csv")
    check(len(plans)==3*(len(cases)-1),"candidate count")
    seen=set()
    for row in cases:
        name=row["case"]
        check(row["cal_passes"]=="8","wrong calibration cost")
        if row["outcome"]!="EXACT":
            check(row["fresh_passes"]=="0" and not row["replay_errors"],"rejected trial replay")
        def reconstruct(stage,d):
            out=[None]*256
            for p in range(0,4,d):
                key=(name,stage,p)
                data=samples[key]
                seen.add(key)
                check(len(data)==8,"FIFO length")
                for bit in range(64):
                    i=p+bit*4
                    out[i:i+d]=[(data[bit//8]>>(bit%8))&1]*d
            return tuple(out)
        ref=reconstruct("calibration0",1)
        check(ref==waves[name],"source mismatch")
        again=reconstruct("calibration1",1)
        if ref!=again:
            check(name=="unstable_0" and row["outcome"]=="REJECT_UNSTABLE","unstable data")
            continue
        group=[r for r in plans if r["case"]==name]
        check(sorted(int(r["spacing"]) for r in group)==[1,2,4],"incomplete spacing sweep")
        for r in group:
            d=int(r["spacing"])
            check(int(r["passes"])==4//d and int(r["words"])<=int(r["flat"]),"invalid costs")
            check(int(r["errors"])==sum(x!=y for x,y in zip(ref,reconstruct("calibration0",d))),
                  "incorrect candidate error")
        check(next(r["errors"] for r in group if r["spacing"]=="4")==row["fixed4_errors"],
              "fixed model mismatch")
        legal=[int(r["spacing"]) for r in group if int(r["words"])<=128 and int(r["errors"])==0]
        if not legal:
            check(row["outcome"]=="REJECT_BUDGET","unexpected replay despite overflow")
        else:
            d=max(legal)
            check(row["outcome"]=="EXACT" and int(row["spacing"])==d and
                  int(row["fresh_passes"])==4//d and int(row["replay_errors"])==0,"wrong choice")
            selected=next(r for r in group if int(r["spacing"])==d)
            check((selected["flat"],selected["words"],selected["loops"])==
                  (row["flat_words"],row["optimized_words"],row["loops"]),"selected costs")
            check(reconstruct("fresh",d)==ref,"fresh selection mismatch")
    check(seen==set(samples),"extra captures")
    paired=[]
    if meta["gate_inputs"]:
        paired=read_csv(root/"gate.csv")
        check(len(paired)==len(GATES) and {r["case"] for r in paired}==GATES,"incomplete GL trials")
        for r in paired:
            a,b=[gzip.decompress((root/(r["case"]+"."+k+".bin.gz")).read_bytes()) for k in ("rtl","gl")]
            check(r["differences"]=="0" and r["cycles"]==next(
                c["trace_cycles"] for c in cases if c["case"]==r["case"]),"reported GL totals")
            check(a==b and len(a)==int(r["cycles"])*3 and hashlib.sha256(a).hexdigest()==r["sha256"],
                  "paired trace mismatch")
    exact=[r for r in cases if r["outcome"]=="EXACT"]
    # Policy-only sweep over the same measured calibration data. No lossy image is loaded.
    policy=[]
    for budget in (16,32,64,128):
        for limit in (0,1,8,32,64):
            accepted=[]
            for name in waves:
                valid=[r for r in plans if r["case"]==name and int(r["words"])<=budget
                       and int(r["errors"])<=limit]
                if valid:
                    accepted.append(min(valid,key=lambda r:int(r["passes"])))
            policy.append(dict(budget=budget,tolerance=limit,accepted=len(accepted),
                               stable=len(waves)-1,passes=sum(int(r["passes"]) for r in accepted),
                               mismatches=sum(int(r["errors"]) for r in accepted)))
    with (root/"policy.csv").open("w",newline="") as f:
        writer=csv.DictWriter(f,fieldnames=list(policy[0]))
        writer.writeheader()
        writer.writerows(policy)
    if not meta["quick"]:
        check(len(exact)==34 and len(samples)==429,"reference population changed")
        check(sum(int(r["optimized_words"]) for r in exact)==1047,"reference word count changed")
        check(sum(int(r["flat_words"])>128 for r in exact)==7,"compression rescue changed")
    print(f"Audit PASS: {len(samples)} FIFO payloads, {len(plans)} candidates, "
          f"{len(policy)} policy settings, {len(paired)} GL pairs.")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("results",type=Path)
    audit(p.parse_args().results)
