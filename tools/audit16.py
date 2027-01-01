#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Decode recorded pins, independently validate protocol outcomes and compare GL."""
import argparse
import csv
import gzip
import hashlib
import json
from pathlib import Path

from code16 import compile_pair
from learn15 import build
from run_exp13 import ROOT, GATE_FILES, check, table
from run_exp16 import BASE, SEED, SETS, schedule


def read(path):
    with path.open(newline="") as f:
        return list(csv.DictReader(f))


def decode(widths, centres, mode):
    classes=[next((i for i,c in enumerate(centres) if abs(w-c)<=3),None) for w in widths]
    if mode=="single":
        return [(0,classes[0]+1 if classes[0] is not None else 7)]
    # Decode the wire grammar without using the generated program or expected pin.
    active=False
    payload=[]
    replies=[]
    for i,(w,symbol) in enumerate(zip(widths,classes)):
        if w>=96:
            active=True
            payload=[]
        elif active:
            payload.append(symbol)
            if len(payload)==2:
                a,b=payload
                replies.append((i,a+1 if a is not None and b==(a+1)%len(centres) else 7))
                active=False
    return replies


def audit(root):
    meta=json.loads((root/"metadata.json").read_text())
    quick=meta["quick"]
    gate=meta["gate_inputs"]
    check(meta["base"]==BASE and meta["seed"]==SEED and not meta["sdf"],"metadata")
    check(gate in (None,GATE_FILES),"gate inputs")
    head="Exp 16 "+("QUICK" if quick else "FULL")+" RTL"+(" + TARGETED GL" if gate else "")+" PASS"
    check((root/"status.txt").read_text().splitlines()[0]==head,"run incomplete")
    records=read(root/"events.csv")
    stats=read(root/"profiles.csv")
    pairs=read(root/"gate.csv") if gate else []
    keys=[(n,m) for n in SETS for m in ("single","pair")]
    for group in [stats]+([pairs] if gate else []):
        check([(r["profile"],r["mode"]) for r in group]==keys,"missing experiment")
    check(len(records)==(78 if quick else 1130),"record count")
    controls=(root/"controls.txt").read_text().splitlines()
    check(len(controls)==3 and all(r.startswith(k+" detected at") for r,k in
          zip(controls,("threshold","balance","sync"))),"mutation controls")
    results=[]
    for idx,(name,mode) in enumerate(keys):
        centres,file=SETS[name]
        widths=json.loads((ROOT/"programs"/file).read_text())
        path=root/name
        source,blob,model=compile_pair(widths)
        check((path/"pair.bin").read_bytes()==blob and (path/"pair.asm").read_text()==source and
              json.loads((path/"model.json").read_text())==model,"compiled image")
        img=build(widths)[2]
        check((path/"single.asm").read_text()==img.source,"baseline")
        stream=gzip.decompress((path/(mode+".gz")).read_bytes())
        data,ui,uo,values,oe=(stream[i::5] for i in range(5))
        n=len(data)
        stim,_,plan=schedule(name,mode,quick)
        check(len(stream)==5*n and len(set(ui))==1 and set(oe)=={254} and
              data==stim,"raw stream input, host traffic or OE")
        rows=[r for r in records if (r["profile"],r["mode"])==(name,mode)]
        check(len(rows)==len(plan),"record count by group")
        expected=bytearray(n)
        latency=7 if (name,mode)==("six","single") else 6
        for row,item in zip(rows,plan):
            check(all(row[k]==str(v) for k,v in item.items()),"changed schedule")
            start,stop=item["start"],item["stop"]
            rises=[t for t in range(start,stop) if data[t]>data[t-1]]
            falls=[t for t in range(start,stop) if data[t]<data[t-1]]
            pulses=[b-a for a,b in zip(rises,falls)]
            check(len(rises)==len(falls) and pulses==list(map(int,row["widths"].split())),"pulse count")
            replies=decode(pulses,centres,mode)
            check(len(replies)<=1,"unexpected second reply")
            pin=0
            if replies:
                slot,pin=replies[0]
                t=falls[slot]+latency
                check(falls[slot]==item["fall"],"wrong response anchor")
                expected[t:t+4]=bytes([1<<pin])*4
            check(pin==item["expected"]==int(row["observed"]) and
                  row["latency"]==(str(latency) if pin else "") and int(row["clocks"])==stop-start,
                  "unexpected classification")
        check(expected==values,"raw pin mismatch")
        clean=[int(r["clocks"]) for r in rows if r["kind"]=="clean"]
        s=stats[idx]
        check(int(s["cycles"])==n and int(s["records"])==len(rows) and int(s["latency"])==latency and
              int(s["words"])==(len(img.words) if mode=="single" else len(blob)//3) and
              float(s["mean_clean_clocks"])==round(sum(clean)/len(clean),3),"profile summary")
        if gate:
            p=pairs[idx]
            a,b=[gzip.decompress((path/(mode+"."+ext+".gz")).read_bytes()) for ext in ("rtl","gl")]
            check(a==b and len(a)==3*int(p["cycles"]) and p["differences"]=="0" and
                  hashlib.sha256(a).hexdigest()==p["sha256"],"gate traces")
            end=schedule(name,mode,True)[2][-1]["stop"]
            check(a.endswith(bytes(v for triple in zip(uo[:end],values[:end],oe[:end]) for v in triple)),
                  "gate prefix alignment")
        for kind in sorted(set(r["kind"] for r in rows)):
            group=[r for r in rows if r["kind"]==kind]
            results.append(dict(profile=name,mode=mode,kind=kind,total=len(group),
                correct=sum(r["observed"]==r["intended"] for r in group),
                reject=sum(r["observed"]=="7" for r in group),
                silent=sum(r["observed"] not in ("7","0",r["intended"]) for r in group),
                no_reply=sum(r["observed"]=="0" for r in group)))
    table(root/"breakdown.csv",results)
    from report16 import render
    render(root,stats,records)
    print(f"Audit PASS: {len(records)} records, {sum(int(r['cycles']) for r in stats)} clocks, "
          f"{len(pairs)} gate pairs. Open {root/'report.html'}")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("results",type=Path)
    audit(parser.parse_args().results)
