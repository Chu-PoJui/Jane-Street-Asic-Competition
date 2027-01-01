#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Measure a single-pulse control and a framed two-symbol receiver on the same RTL."""
import argparse
import gzip
import hashlib
import json
import random
import subprocess
from pathlib import Path

from code16 import export
from learn15 import build
from run_exp13 import ROOT, GATE_FILES, Sim, begin, check, compile_sim, program, settle, sha, table

BASE = "77e832c723873061aa7a7465411b7b902898b5c0"
SEED = 160024
SETS = {"three": ((16,36,64), "widths15.json"), "six": ((12,25,39,55,69,86), "widths16_six.json")}


def schedule(name, mode, quick):
    """Independent protocol oracle. Each record contains at most one expected reply."""
    centres = SETS[name][0]
    k = len(centres)
    single = mode == "single"
    gap = (10 if k==3 else 11) if single else (10 if k==3 else 15)
    latency = 7 if single and k==6 else 6
    rows = []
    data = bytearray(8)
    expected = bytearray(8)

    def add(kind, intended, widths, pin, reply_at=-1):
        start = len(data)
        falls = []
        for w in widths:
            data.extend(bytes([1])*w)
            falls.append(len(data))
            data.extend(bytes(gap))
        expected.extend(bytes(len(data)-len(expected)))
        fall = falls[reply_at] if pin else -1
        if pin:
            expected[fall+latency:fall+latency+4] = bytes([1<<pin])*4
        rows.append(dict(case=len(rows),kind=kind,intended=intended,expected=pin,
                         widths=" ".join(map(str,widths)),start=start,stop=len(data),fall=fall))

    def clean(i, kind="clean", da=0, db=0):
        a,b = centres[i]+da, centres[(i+1)%k]+db
        add(kind,i+1,[a] if single else [100,a,b],i+1)

    def fault(kind, intended, widths, pin, reply_at=-1):
        add(kind,intended,widths,pin,reply_at)
        clean(intended%k,"recovery")

    for i in range(k):
        clean(i)
    a,b,c = centres[:3]
    if single:
        fault("demo_swap",1,[b],2)
    else:
        fault("demo_swap",1,[100,b,b],7)
        fault("demo_check",1,[100,a,c],7)
        fault("demo_alias",1,[100,b,c],2)
        fault("bad_first",1,[100,1,b],7)
        fault("bad_second",1,[100,a,95],7)
        fault("drop_first",1,[100,b],0)
        fault("drop_second",1,[100,a],0)
        fault("drop_marker",1,[a,b],0)
        fault("double_marker",1,[96,100,a,b],1)
        fault("restart",1,[100,a,96,a,b],1)
        fault("bad_restart",1,[100,1,96,a,b],1)
        fault("extra",1,[100,a,b,c],1,2)
        # Insert a predecessor before the intended data. The corrupted prefix is legal.
        fault("insert_alias",1,[100,centres[-1],a,b],k,2)
        fault("below_sync",1,[95,a,b],0)
    if not quick:
        for i in range(k):
            j=(i+1)%k
            for x in range(k):
                if x!=i:
                    fault("data_swap",i+1,[centres[x]] if single else
                          [100,centres[x],centres[j]],x+1 if single else 7)
                if single:
                    continue
                if x!=j:
                    fault("check_swap",i+1,[100,centres[i],centres[x]],7)
                if x!=i:
                    for y in range(k):
                        if y!=j:
                            fault("double_swap",i+1,[100,centres[x],centres[y]],
                                  x+1 if y==(x+1)%k else 7)
        rng=random.Random(SEED+k)
        for _ in range(128):
            clean(rng.randrange(k),"jitter",rng.randint(-3,3),rng.randint(-3,3))
    data.extend(bytes(16))
    expected.extend(bytes(16))
    return bytes(data),bytes(expected),rows


def score(name, mode, rows, expected, ports):
    check(len(ports)==len(expected),"stream length")
    for t,((_,v,oe),exp) in enumerate(zip(ports,expected)):
        check(v==exp and oe==254, f"{name}/{mode} clock {t}: expected {exp}/254, saw {v}/{oe}")
    for r in rows:
        start,stop = r["start"],r["stop"]
        active = [(i,ports[i][1]) for i in range(start,stop) if ports[i][1]]
        r.update(profile=name,mode=mode,observed=active[0][1].bit_length()-1 if active else 0,
                 latency=active[0][0]-r["fall"] if active else "",clocks=stop-start)
    return rows


def run(sim, root, name, mode, quick, gate=False):
    path=root/name
    src=(path/(mode+".asm")).read_text()
    h=begin(sim)
    program(h,src)
    h.command(4)
    settle(sim,8)
    start=len(sim.trace)
    data,expected,rows=schedule(name,mode,quick)
    ui=sim.ui
    for level in data:
        sim.pins=level
        sim.settle()
        check(sim.ui==ui,"host traffic")
    ports=sim.trace[start:]
    score(name,mode,rows,expected,ports)
    check(h.require_ok()["busy"],"receiver not armed")
    if not gate:
        stream=bytes(b for bit,triple in zip(data,ports) for b in (bit,ui,*triple))
        (path/(mode+".gz")).write_bytes(gzip.compress(stream,mtime=0))
    stop=schedule(name,mode,True)[2][-1]["stop"]
    prefix=bytes(b for p in sim.trace[:start+stop] for b in p)
    return rows,prefix


def mutants(sim, root):
    source=(root/"three/pair.asm").read_text()
    data,expected,rows=schedule("three","pair",True)
    log=[]
    for label,old,new in [("threshold","BGEW 33 ok1","BGEW 37 ok1"),
                          ("balance","pad: DELAY 1","pad: DELAY 2"),
                          ("sync","BGEW 96 first","BGEW 101 first")]:
        text=source.replace(old,new,1)
        check(text!=source,"missing control")
        h=begin(sim)
        program(h,text)
        h.command(4)
        settle(sim,8)
        start=len(sim.trace)
        for bit in data:
            settle(sim,1,bit)
        try:
            score("three","pair",rows,expected,sim.trace[start:])
        except AssertionError as e:
            check("clock" in str(e),"mutation failed before actual waveform")
            log.append(label+" detected at "+str(e))
        else:
            raise AssertionError("escaped mutation "+label)
    (root/"controls.txt").write_text("\n".join(log)+"\n")


def execute(out,quick,bundle):
    out=out.resolve()
    out.mkdir(parents=True,exist_ok=False)
    status=out/"status.txt"
    status.write_text("INCOMPLETE\n")
    frozen=json.loads((ROOT/"tools/exp13_frozen.json").read_text())
    for path,digest in frozen.items():
        check(sha(ROOT/path)==digest,"changed input "+path)
    versions={}
    for exe in ("iverilog","vvp"):
        v=subprocess.run([exe,"-V"],text=True,capture_output=True,check=True)
        versions[exe]=(v.stdout+v.stderr).splitlines()[0]
        if bundle:
            check("version 13." in versions[exe],"gate mode requires Icarus and vvp 13")
    meta=dict(base=BASE,seed=SEED,quick=quick,sdf=False,versions=versions,frozen=frozen,
              gate_inputs=GATE_FILES if bundle else None)
    (out/"metadata.json").write_text(json.dumps(meta,indent=2)+"\n")
    events,summary,ref,pairs=[],[],{},[]
    rtl=Sim(compile_sim(out))
    try:
        for name,(centres,file) in SETS.items():
            widths=json.loads((ROOT/"programs"/file).read_text())
            export(widths,out/name)
            _,_,img=build(widths)
            (out/name/"single.asm").write_text(img.source)
            for mode in ("single","pair"):
                rows,ref[name,mode]=run(rtl,out,name,mode,quick)
                events.extend(rows)
                nominal=[r["clocks"] for r in rows if r["kind"]=="clean"]
                summary.append(dict(profile=name,mode=mode,
                    words=sum(bool(s.strip()) and not s.endswith(":") for s in
                              (out/name/(mode+".asm")).read_text().splitlines()),
                    latency=rows[0]["latency"],records=len(rows),cycles=rows[-1]["stop"]+16,
                    mean_clean_clocks=round(sum(nominal)/len(nominal),3)))
                print(summary[-1],flush=True)
        mutants(rtl,out)
    finally:
        rtl.close()
    table(out/"events.csv",events)
    table(out/"profiles.csv",summary)
    if bundle:
        gl=Sim(compile_sim(out,bundle.resolve()))
        try:
            for (name,mode),before in ref.items():
                _,after=run(gl,out,name,mode,True,True)
                check(before==after,"RTL/GL divergence")
                for ext,blob in (("rtl",before),("gl",after)):
                    (out/name/(mode+"."+ext+".gz")).write_bytes(gzip.compress(blob,mtime=0))
                pairs.append(dict(profile=name,mode=mode,cycles=len(before)//3,differences=0,
                                  sha256=hashlib.sha256(before).hexdigest()))
                print("GL match",name,mode,len(before)//3,flush=True)
        finally:
            gl.close()
        table(out/"gate.csv",pairs)
    def group(kind,mode="pair"):
        return [r for r in events if r["kind"]==kind and r["mode"]==mode]
    lines=[f"Exp 16 {'QUICK' if quick else 'FULL'} RTL"+(" + TARGETED GL" if pairs else "")+" PASS",
           f"{len(events)} records, {sum(r['cycles'] for r in summary)} host-quiet cycles. "
           "Framed reply latency 6 clocks after the last data fall."]
    if not quick:
        errors=group("data_swap")+group("check_swap")
        alias=group("double_swap")
        check(len(errors)==72 and all(r["observed"]==7 for r in errors),"single swaps")
        check(len(alias)==162 and sum(r["observed"]!=7 for r in alias)==36,"double swaps")
        check(len(group("data_swap","single"))==36 and all(r["observed"]!=r["intended"]
              for r in group("data_swap","single")),"baseline swaps")
        lines.extend(["Single-pulse control: 36/36 data substitutions silent. Framed: 72/72 single substitutions rejected.",
                      "Double substitutions: 126/162 rejected, 36/162 silently accepted. 256/256 framed jitter cases correct."])
    recovery=group("recovery")
    check(all(r["observed"]==r["intended"] for r in recovery),"failed recovery")
    lines.append(f"{len(recovery)} framed follow-ups correct. Two inserted prefixes silently changed class. Three mutants detected.")
    lines.append(f"{sum(r['cycles'] for r in pairs)} paired cycles, zero differences. No SDF." if pairs
                 else "Gate comparison not run.")
    status.write_text("\n".join(lines)+"\n")
    print(status.read_text())


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--quick",action="store_true")
    p.add_argument("--gate-bundle",type=Path)
    a=p.parse_args()
    execute(a.out,a.quick,a.gate_bundle)
