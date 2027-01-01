#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Experiments 17-19: clock two independently programmed devices over top-level pins."""
import argparse
import gzip
import json
import random
import subprocess
from pathlib import Path
from link17 import sender, indicator, export
from run_exp13 import ROOT, GATE_FILES, Sim, begin, check, compile_sim, program, settle, sha, table

BASE="e48bf6f2e94fd4a01275c30947ae0fd91ceb8b19"
SEED=170024
PAIR=(ROOT/"programs/pair16.asm").read_text()
DIRECTED = {
    "clean": ("ok",),
    "nack_recover": ("bad","ok"),
    "ack_loss": ("lost","ok"),
    "no_frame": ("drop","ok"),
    "last_chance": ("bad","drop","ok"),
    "limit": ("drop","drop","drop"),
    "lost_all": ("lost","lost","lost"),
    "late_ack": ("late","ok"),
    "nack_limit": ("bad","bad","bad"),
    "false_ack": ("forge",),
}


def campaign(quick):
    rng=random.Random(SEED)
    for lab in (17,18):
        for symbol in (1,2,3):
            for name,script in DIRECTED.items():
                yield lab,symbol,name,script
            if not quick and lab==17:
                for i in range(32):
                    script=tuple(rng.choices(["ok","bad","lost","drop"],[50,20,15,15],k=3))
                    yield lab,symbol,f"seed{i:02}",script


def selected(lab,symbol,name):
    return (lab,symbol,name) in {(17,1,"nack_recover"),(17,3,"limit"),
                                 (18,2,"ack_loss"),(18,1,"clean")}


def channel(kind,relative,prev_tx,prev_rx,delayed):
    # One clock in each direction. Truncate data at its front to preserve its final fall.
    sent=prev_tx & 1
    feedback=prev_rx & 0x8e
    if kind=="bad" and 111<=relative<117:
        sent=0
    if kind in ("drop","forge"):
        sent=0
    if kind=="lost":
        feedback=0
    if kind=="late":
        feedback=delayed & 0x8e
    if kind=="forge":
        feedback=0x0e
    return sent,feedback


def exchange(tx,rx,h,script):
    h.command(4)
    saved=(tx.ui,rx.ui)
    for _ in range(32):
        settle(tx,1)
        settle(rx,1)
        if tx.trace[-1][1]&1:
            break
    else:
        raise AssertionError("no initial marker")
    buf=bytearray()
    first=attempt=0
    pulses=1
    done=None
    for t in range(1600):
        if t:
            sent,feedback=channel(script[attempt],t-first,tx.trace[-1][1],
                                  rx.trace[-1][1],rx.trace[-5][1])
            settle(tx,1,feedback)
            settle(rx,1,sent)
            if tx.trace[-1][1]&1 and not tx.trace[-2][1]&1:
                pulses+=1
                if pulses%3==1:
                    attempt+=1
                    check(attempt<len(script),"unplanned retry")
                    first=t
        check((tx.ui,rx.ui)==saved,"host intervention")
        buf.extend((tx.ui,tx.pins,*tx.trace[-1],rx.ui,rx.pins,*rx.trace[-1]))
        if not tx.trace[-1][2] and done is None:
            done=t
        if done is not None and t>=done+110:
            break
    else:
        raise AssertionError("sender did not stop")
    check(h.require_ok()["done"],"sender not done")
    return bytes(buf)


def matrix(rx,unroll,ticks):
    h=begin(rx)
    words=program(h,indicator(unroll,ticks))
    h.command(4)
    settle(rx,8)
    raw=bytearray()
    for a,b in ((16,36),(36,64),(64,16),(16,64)):
        for width,gap in ((100,10),(a,10),(b,140)):
            for j in range(width+gap):
                settle(rx,1,int(j<width))
                raw.extend((rx.ui,rx.pins,*rx.trace[-1]))
    check(h.require_ok()["busy"],"DSE receiver stopped")
    return words,bytes(raw)


def run_set(out,exe,quick,gl=False):
    tx,rx=Sim(exe),Sim(exe)
    rows=[]
    traces=bytearray()
    previous=None
    manifest=[]
    try:
        for lab,symbol,name,script in campaign(quick):
            if gl and not selected(lab,symbol,name):
                continue
            if previous!=(lab,symbol) or selected(lab,symbol,name):
                th=begin(tx)
                rh=begin(rx)
                program(th,sender(symbol))
                program(rh,PAIR if lab==17 else indicator())
                rh.start()
                settle(rx,8)
                previous=(lab,symbol)
            data=exchange(tx,rx,th,script)
            check(rh.require_ok()["busy"],"receiver stopped")
            rows.append(dict(lab=lab,symbol=symbol,name=name,plan=" ".join(script),
                             start=len(traces),size=len(data)))
            traces.extend(data)
            if gl:
                print("Paired stimulus",lab,symbol,name,len(data)//10,flush=True)
        for unroll in (1,2,4,8):
            for ticks in (2,3,4,5):
                if gl and (unroll,ticks) not in ((1,4),(8,2)):
                    continue
                words,raw=matrix(rx,unroll,ticks)
                manifest.append(dict(unroll=unroll,ticks=ticks,words=words,
                                     start=len(traces),size=len(raw)))
                traces.extend(raw)
    finally:
        tx.close()
        rx.close()
    prefix="gate" if gl else "rtl"
    table(out/(prefix+"_link.csv"),rows)
    table(out/(prefix+"_sweep.csv"),manifest)
    (out/(prefix+".gz")).write_bytes(gzip.compress(traces,mtime=0))
    print(prefix,len(rows),"link trials,",len(manifest),"schedules",flush=True)


def execute(out,quick,bundle):
    out=out.resolve()
    out.mkdir(parents=True,exist_ok=False)
    status=out/"status.txt"
    status.write_text("INCOMPLETE\n")
    frozen=json.loads((ROOT/"tools/exp13_frozen.json").read_text())
    for path,digest in frozen.items():
        check(sha(ROOT/path)==digest,"frozen input changed: "+path)
    versions={}
    for exe in ("iverilog","vvp"):
        v=subprocess.run([exe,"-V"],text=True,capture_output=True,check=True)
        versions[exe]=(v.stdout+v.stderr).splitlines()[0]
        if bundle:
            check("version 13." in versions[exe],"gate mode requires Icarus and vvp 13")
    export(out/"example")
    meta=dict(base=BASE,seed=SEED,quick=quick,sdf=False,versions=versions,frozen=frozen,
              gate_inputs=GATE_FILES if bundle else None)
    (out/"metadata.json").write_text(json.dumps(meta,indent=2)+"\n")
    run_set(out,compile_sim(out),quick)
    if bundle:
        run_set(out,compile_sim(out,bundle.resolve()),quick,True)
    from audit17 import audit
    audit(out,create=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--quick",action="store_true")
    p.add_argument("--gate-bundle",type=Path)
    a=p.parse_args()
    execute(a.out,a.quick,a.gate_bundle)
