#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Exp 15: measured training widths -> host compiler -> autonomous pin tests."""
import argparse
import gzip
import hashlib
import json
import random
import subprocess
from pathlib import Path

from learn15 import MEASURE, build, export
from run_exp13 import ROOT, GATE_FILES, Sim, begin, check, compile_sim, program, settle, sha, table

BASE = "c80621f14da65b9e4e461314904b33dc7cfc74b7"
SEED = 150024
PROFILES = {"initial": (16,36,64), "shifted": (24,48,76), "six": (12,25,39,55,69,86)}


def training(centres):
    values = [c+j for c in centres for j in (-2,-1,0,0,0,1,2)]
    random.Random(SEED+centres[0]).shuffle(values)
    return values


def oracle(centres, w):
    # Independent source contract. No generated thresholds or output PCs.
    return next((p for p,c in enumerate(centres,1) if abs(w-c)<=3), 7)


def probes(name, short):
    centres = PROFILES[name]
    low = 11 if len(centres)>3 else 10
    rng = random.Random(SEED + centres[0])
    rows = []
    def add(kind, width, gap=None, intended=None):
        rows.append((kind, width, low if gap is None else gap, intended))

    for i,c in enumerate(centres,1):
        for delta in (-4,-3,0,3,4):
            add("edge",c+delta)
        for delta in (-1,0,1):
            add("gap",c,low+delta)
            add("follow",c,low+2)
    add("glitch",1)
    add("glitch",2)
    if name in ("initial","shifted"):
        for p,c in enumerate(PROFILES["shifted"],1):
            for j in range(-3,4):
                add("transfer",c+j,low+2,p)
    if short:
        return rows
    for w in range(1,97):
        add("sweep",w)
    for _ in range(512):
        p=rng.randrange(len(centres))
        add("jitter",centres[p]+rng.randint(-3,3),rng.randint(low,low+20),p+1)
    for _ in range(128):
        p=rng.randrange(len(centres))
        add("outlier",centres[p]+rng.choice([-6,-5,-4,4,5,6]),rng.randint(low,low+20),p+1)
    # A corrupted symbol that lands inside a different class is indistinguishable.
    for p,c in enumerate(centres):
        add("alias",centres[(p+1)%len(centres)],low,p+1)
    return rows


def train(sim, name):
    host=begin(sim)
    program(host,MEASURE)
    got=[]
    for w in training(PROFILES[name]):
        host.start()
        settle(sim,8)
        settle(sim,w,1)
        settle(sim,8)
        host.wait_done()
        value=host.elapsed()
        check(value==w,"training readback")
        got.append(value)
    check(not any(oe for _,_,oe in sim.trace),"training drove a pin")
    return got


def stimulus(name, short):
    centres=PROFILES[name]
    latency=6 if len(centres)<=3 else 7
    wave=[0]*8
    rows=[]
    armed=True
    for kind,width,gap,intended in probes(name,short):
        wave.extend([1]*width)
        fall=len(wave)
        wave.extend([0]*gap)
        pin=oracle(centres,width) if armed else 0
        rows.append(dict(profile=name,case=len(rows),kind=kind,width=width,low_after=gap,
                         fall=fall,intended=intended or 0,expected=pin))
        # A rise before the next WAIT is lost. A missed pulse cannot extend busy time
        # in these directed pairs (the next fall is well beyond the rearm point).
        armed=not pin or gap>=latency+4
    wave.extend([0]*24)
    return bytes(wave),rows


def score(name, wave, rows, port):
    latency=7 if name=="six" else 6
    check(len(port)==len(wave),"trace length")
    expected=bytearray(len(wave))
    for row in rows:
        if row["expected"]:
            i=row["fall"]+latency
            expected[i:i+4]=bytes([1<<row["expected"]])*4
    for t,(_,v,oe) in enumerate(port):
        check(oe==254 and v==expected[t],
              f"{name} clock {t}: expected {expected[t]:02x}/fe, got {v:02x}/{oe:02x}")
    edges=[(i,v.bit_length()-1) for i,(_,v,_) in enumerate(port)
           if v and (i==0 or not port[i-1][1])]
    check(len(edges)==sum(bool(r["expected"]) for r in rows),"edge count")
    it=iter(edges)
    for row in rows:
        t,pin=next(it) if row["expected"] else (None,0)
        row.update(observed=pin, latency=t-row["fall"] if pin else "")
    return rows


def run_profile(sim, name, out, short, gate=False):
    widths=train(sim,name)
    train_ports=bytes(b for triple in sim.trace for b in triple)
    if gate:
        model,_,img=build(widths)
        check(widths==json.loads((out/name/"widths.json").read_text()),"GL training")
        check(img.source==(out/name/"respond.asm").read_text(),"GL program")
    else:
        model,img=export(out/name,widths)
    host=begin(sim)
    program(host,img.source)
    host.command(4)
    settle(sim,8)
    start=len(sim.trace)
    ui=sim.ui
    wave,rows=stimulus(name,short)
    for bit in wave:
        sim.pins=bit
        sim.settle()
        check(sim.ui==ui,"host intervention")
    port=sim.trace[start:]
    score(name,wave,rows,port)
    check(host.require_ok()["busy"],"responder stopped")
    if not gate:
        # Save all observed outputs and stimulus for independent offline checking.
        raw=bytes(b for bit,values in zip(wave,port) for b in (bit,ui,*values))
        (out/name/"stream.gz").write_bytes(gzip.compress(raw,mtime=0))
    # Pair the same training, reset, load, START and directed prefix even in full mode.
    prefix=stimulus(name,True)[1]
    stop=prefix[-1]["fall"]+prefix[-1]["low_after"]
    trace=train_ports+bytes(b for triple in sim.trace[:start+stop] for b in triple)
    return rows,trace,dict(profile=name,classes=len(model["bands"]),train=len(widths),
                           words=len(img.words),latency=model["external_latency"],
                           min_low=model["min_low"],cycles=len(wave),pulses=len(rows),
                           missed=sum(not r["observed"] for r in rows),
                           unknown=sum(r["observed"]==7 for r in rows))


def controls(sim, out):
    source=(out/"initial"/"respond.asm").read_text()
    controls=[]
    for kind,level in (("idle_timeout",0),("stuck_high",1)):
        h=begin(sim)
        program(h,source)
        h.start()
        settle(sim,8)
        settle(sim,8200,level)
        s=h.status()
        check(s["fault"]==4 and not s["busy"] and not s["host_error"] and
              not sim.trace[-1][2] and not any(v for _,v,_ in sim.trace),"timeout")
        sim.pins=0
        program(h,source)
        h.start()
        settle(sim,8)
        settle(sim,16,1)
        i=len(sim.trace)
        settle(sim,18)
        check([x for _,*x in sim.trace[i:]]==[[0,254]]*6+[[2,254]]*4+[[0,254]]*8,
              "CLEAR and reload recovery")
        controls.append(kind+" fault 4, released, recovered")
    # Change one word at a time. The same independent checker must reject each.
    for kind,old,new in (("threshold","BGEW 13 ","BGEW 14 "),
                         ("padding","DELAY 1","DELAY 2"),
                         ("pin","OUTM 0xfe 2 3","OUTM 0xfe 4 3")):
        mutant=source.replace(old,new,1)
        check(mutant!=source,"missing mutant")
        h=begin(sim)
        program(h,mutant)
        h.start()
        settle(sim,8)
        wave,rows=stimulus("initial",True)
        start=len(sim.trace)
        for bit in wave:
            settle(sim,1,bit)
        try:
            score("initial",wave,rows,sim.trace[start:])
        except AssertionError as err:
            check("clock" in str(err),"unexpected mutant failure")
            controls.append(kind+" detected: "+str(err))
        else:
            raise AssertionError("undetected "+kind)
    (out/"controls.txt").write_text("\n".join(controls)+"\n")


def execute(out, short=False, bundle=None):
    out=out.resolve()
    out.mkdir(parents=True,exist_ok=False)
    status=out/"status.txt"
    status.write_text("INCOMPLETE\n")
    frozen=json.loads((ROOT/"tools/exp13_frozen.json").read_text())
    for file,digest in frozen.items():
        check(sha(ROOT/file)==digest,"frozen input changed: "+file)
    versions={}
    for name in ("iverilog","vvp"):
        proc=subprocess.run([name,"-V"],capture_output=True,text=True,check=True)
        versions[name]=(proc.stdout+proc.stderr).splitlines()[0]
        if bundle:
            check("version 13." in versions[name],"use matching Icarus 13 and vvp 13")
    meta=dict(base=BASE,quick=short,seed=SEED,versions=versions,sdf=False,
              frozen=frozen,gate_inputs=GATE_FILES if bundle else None)
    (out/"metadata.json").write_text(json.dumps(meta,indent=2)+"\n")
    rows,summary,pairs,reference=[],[],[],{}
    rtl=Sim(compile_sim(out))
    try:
        for name in PROFILES:
            events,reference[name],record=run_profile(rtl,name,out,short)
            rows+=events
            summary.append(record)
            print(record,flush=True)
        controls(rtl,out)
    finally:
        rtl.close()
    table(out/"events.csv",rows)
    table(out/"profiles.csv",summary)
    if bundle:
        gl=Sim(compile_sim(out,bundle.resolve()))
        try:
            for name in PROFILES:
                _,actual,_=run_profile(gl,name,out,True,True)
                check(actual==reference[name],"GL mismatch: "+name)
                for ext,data in (("rtl",reference[name]),("gl",actual)):
                    (out/name/(ext+".gz")).write_bytes(gzip.compress(data,mtime=0))
                pairs.append(dict(profile=name,cycles=len(actual)//3,differences=0,
                                  sha256=hashlib.sha256(actual).hexdigest()))
                print("GL match",name,len(actual)//3,flush=True)
        finally:
            gl.close()
        table(out/"gate.csv",pairs)
    def count(kind,pred):
        return sum(r["kind"]==kind and pred(r) for r in rows)
    transfer=[count("transfer",lambda r:r["profile"]==p and r["observed"]==r["intended"])
              for p in ("initial","shifted")]
    check(transfer==[0,21],"transfer control")
    lines=[f"Exp 15 {'QUICK' if short else 'FULL'} RTL"+(" + TARGETED GL" if pairs else "")+" PASS",
           f"{sum(r['train'] for r in summary)} measured widths, {len(rows)} pulses, "
           f"{sum(r['cycles'] for r in summary)} host-quiet clocks.",
           "21 shifted probes: 0 correct before, 21 after retraining. Three classes: 6 clocks. Six classes: 7 clocks.",
           f"{sum(r['missed'] for r in summary)} expected missed rises at one clock below minimum gap. "
           "Two timeouts recovered. Three code mutations detected."]
    if not short:
        check(count("jitter",lambda r:r["observed"]==r["intended"])==1536 and
              count("outlier",lambda r:r["observed"]==7)==384 and
              count("alias",lambda r:r["observed"]!=r["intended"] and r["observed"]!=7)==12,
              "robustness totals")
        lines.append("1536/1536 in-band jitter probes correct, 384/384 outliers rejected, 12/12 aliases silently misclassified.")
    lines.append(f"{sum(r['cycles'] for r in pairs)} paired RTL/GL cycles, zero differences. No SDF."
                 if pairs else "Gate comparison not run.")
    status.write_text("\n".join(lines)+"\n")
    print(status.read_text(),end="")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--quick",action="store_true")
    p.add_argument("--gate-bundle",type=Path)
    a=p.parse_args()
    execute(a.out,a.quick,a.gate_bundle)
