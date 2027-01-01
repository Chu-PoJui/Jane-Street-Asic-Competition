#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Audit archived stimuli, pin responses, labels and gate pairs without Icarus."""
import argparse
import csv
import gzip
import hashlib
import json
from collections import Counter
from pathlib import Path

from run_exp13 import check, GATE_FILES, table
from run_exp15 import BASE, SEED, PROFILES, probes, training
from learn15 import build


def read(path):
    with path.open(newline="") as f:
        return list(csv.DictReader(f))


def audit(root):
    meta=json.loads((root/"metadata.json").read_text())
    short=meta["quick"]
    gate=meta["gate_inputs"]
    check(meta["base"]==BASE and meta["seed"]==SEED and not meta["sdf"],"metadata")
    check(gate in (None,GATE_FILES),"gate inputs")
    mode="QUICK" if short else "FULL"
    headline=f"Exp 15 {mode} RTL"+(" + TARGETED GL" if gate else "")+" PASS"
    check((root/"status.txt").read_text().splitlines()[0]==headline,"run incomplete")
    events=read(root/"events.csv")
    stats=read(root/"profiles.csv")
    pairs=read(root/"gate.csv") if gate else []
    for group in [stats]+([pairs] if gate else []):
        check([r["profile"] for r in group]==list(PROFILES),"missing profile")
    check(len(events)==(180 if short else 2400),"event count")
    controls=(root/"controls.txt").read_text().splitlines()
    check(len(controls)==5 and all(row.startswith(key) for key,row in zip(
        ("idle_timeout fault 4","stuck_high fault 4","threshold detected","padding detected","pin detected"),
        controls)),"negative controls")
    summary=[]
    for index,(name,centres) in enumerate(PROFILES.items()):
        folder=root/name
        latency=7 if len(centres)==6 else 6
        widths=json.loads((folder/"widths.json").read_text())
        check(widths==training(centres),"training values")
        model,tasm,img=build(widths)
        check(json.loads((folder/"model.json").read_text())==model and
              (folder/"respond.asm").read_text()==img.source and
              (folder/"respond.tasm").read_text()==tasm and
              (folder/"respond.bin").read_bytes()==b"".join(w.to_bytes(3,"little") for w in img.words),
              "compiler artifacts")
        check([(b["lo"],b["hi"]) for b in model["bands"]]==[(c-3,c+3) for c in centres],
              "training bands")
        trace=gzip.decompress((folder/"stream.gz").read_bytes())
        data,ui,uo,values,oe=(trace[i::5] for i in range(5))
        n=len(data)
        check(len(trace)==n*5 and len(set(ui))==1 and set(oe)=={254} and set(data)=={0,1},
              "stream length, host activity, direction or input")
        starts=[i for i in range(1,n) if data[i]>data[i-1]]
        falls=[i for i in range(1,n) if data[i]<data[i-1]]
        rows=[r for r in events if r["profile"]==name]
        plan=probes(name,short)
        check(len(starts)==len(falls)==len(rows)==len(plan) and starts[0]==8,"pulse count")
        expected=bytearray(n)
        ready=0
        counts=Counter()
        for i,(rise,fall,row,trial) in enumerate(zip(starts,falls,rows,plan)):
            w=fall-rise
            low=(starts[i+1] if i+1<len(starts) else n-24)-fall
            kind,tw,tl,intended=trial
            check((w,low)==(tw,tl) and row["kind"]==kind and
                  [int(row[k]) for k in ("case","width","low_after","fall","intended")]==
                  [i,w,low,fall,intended or 0],"stimulus or annotation")
            pin=0
            if rise>=ready:
                pin=7
                for b in model["bands"]:
                    if b["lo"]<=w<=b["hi"]:
                        pin=b["pin"]
                at=fall+latency
                expected[at:at+4]=bytes([1<<pin])*4
                ready=at+4
            check(int(row["observed"])==int(row["expected"])==pin and
                  row["latency"]==(str(latency) if pin else ""),"wrong classification")
            counts[pin]+=1
            if kind=="transfer":
                check(pin==(7 if name=="initial" else intended),"transfer control")
            if kind=="alias":
                check(pin not in (7,intended,0),"silent alias control")
        check(values==expected,"raw response waveform differs")
        actual=[len(centres),len(widths),len(img.words),latency,latency+4,n,len(rows),counts[0],counts[7]]
        check([int(stats[index][key]) for key in ("classes","train","words","latency","min_low",
              "cycles","pulses","missed","unknown")]==actual,"summary disagrees with trace")
        if gate:
            pair=pairs[index]
            a,b=[gzip.decompress((folder/(kind+".gz")).read_bytes()) for kind in ("rtl","gl")]
            check(a==b and len(a)==3*int(pair["cycles"]) and pair["differences"]=="0" and
                  hashlib.sha256(a).hexdigest()==pair["sha256"],"mismatched paired traces")
            end=len(probes(name,True))-1
            stop=falls[end]+int(rows[end]["low_after"])
            check(a.endswith(b"".join(bytes(x) for x in zip(uo[:stop],values[:stop],oe[:stop]))),
                  "paired stream not aligned")
        for kind in sorted({r["kind"] for r in rows}):
            group=[r for r in rows if r["kind"]==kind]
            summary.append(dict(profile=name,kind=kind,pulses=len(group),
                unknown=sum(r["observed"]=="7" for r in group),
                missed=sum(r["observed"]=="0" for r in group),
                wrong_known=sum(r["intended"]!="0" and r["observed"] not in ("0","7",r["intended"])
                                for r in group)))
    table(root/"breakdown.csv",summary)
    from report15 import render
    render(root,stats,events)
    print(f"Audit PASS: {len(events)} events, {sum(int(r['cycles']) for r in stats)} clocks, "
          f"{len(pairs)} gate pairs. Open {root/'report.html'}")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("results",type=Path)
    audit(parser.parse_args().results)
