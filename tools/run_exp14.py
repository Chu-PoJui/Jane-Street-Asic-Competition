#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Exp 14: repeated triggered acquisitions, adaptive selection and replay."""
import argparse
import gzip
import hashlib
import json
import random
import subprocess
from pathlib import Path

from adapt14 import PHASES, WINDOW, NoFit, Unstable, sampler, candidates, choose, compile_fresh
from run_exp13 import ROOT, GATE_FILES, Sim, begin, check, compile_sim, expect_error, program, settle, sha, table, transmit

BASE = "437046a5c78879ea039e306a610ce507f4ba1c9a"
SEED = 140024
GATES = {"grid4_0", "grid2_0", "narrow_0", "periodic_0", "overflow_0", "unstable_0"}


def stimuli(short):
    # Each generator is independent of the selector and trigger/marker response.
    for i in range(1 if short else 6):
        rnd = random.Random(SEED+i)
        for d in (4,2):
            bits = [0,1]+[rnd.randrange(2) for _ in range(WINDOW//d-2)]
            yield f"grid{d}_{i}", tuple(v for v in bits for _ in range(d))
        motif = ((0,1,1,1), (1,1,0,0,1,0,0,0), (0,0,0,1,1,0,1,1))[i%3]
        yield f"periodic_{i}", motif*(WINDOW//len(motif))
        pulse = 4*rnd.randrange(1,62)+rnd.choice((1,3))
        yield f"narrow_{i}", tuple(int(j == pulse) for j in range(WINDOW))
        wave = []
        while len(wave)<WINDOW:
            wave.extend([int(not wave or not wave[-1])]*rnd.randrange(2,12))
        yield f"irregular_{i}", tuple(wave[:WINDOW])
        yield f"random_{i}", tuple(rnd.randrange(2) for _ in range(WINDOW))
    yield "fast_0", (0,0,1,1)*64
    yield "tail_0", (0,)*255+(1,)
    yield "constant_0", (1,)*256
    yield "overflow_0", (0,1)*128
    yield "unstable_0", (0,0,0,1)*64


def read_phase(sim, phase, wave):
    h = begin(sim)
    check(program(h, sampler(phase))==15, "unexpected capture cost")
    h.start()
    settle(sim, 8)
    t = len(sim.trace)
    for k,v in enumerate(wave[:1]*2+wave+wave[-1:]*10):
        settle(sim, 1, v | (2 if k<4 else 0))
    # Marker start is delayed by the phase; acquisition lasts 257 clocks.
    active = [(i,v,oe) for i,(_,v,oe) in enumerate(sim.trace) if oe]
    check(active==[(j,128,128) for j in range(t+3+phase,t+260+phase)], "capture marker")
    check(h.wait_done()==14 and h.read_page(12)==8,"capture did not fill queue")
    raw = bytes(h.pop_rx() for _ in range(8))
    check(h.pop_rx() is None and sim.trace[-1][2]==0,"FIFO length or pad release")
    # Independent pin oracle checks bit positions, ordering and phase origin.
    expected = bytes(sum(wave[phase+32*b+4*k] << k for k in range(8)) for b in range(8))
    check(raw==expected,"sample mismatch")
    return raw


def cycles(seq, d):
    return tuple(seq[i-i%d] for i in range(WINDOW))


def run_case(sim, name, wave, example=None):
    trace, reads = [], []
    def measure(phase, seq, stage):
        raw = read_phase(sim, phase, seq)
        trace.extend(sim.trace)
        reads.append(dict(case=name,stage=stage,phase=phase,fifo_hex=raw.hex()))
        return raw
    sweeps = []
    for r in range(2):
        sweep = {}
        for phase in range(4):
            seq = wave
            if name=="unstable_0" and r==1 and phase==3:
                seq = wave[:7]+(1-wave[7],)+wave[8:]
            sweep[phase] = measure(phase,seq,f"calibration{r}")
        sweeps.append(sweep)
    summary = dict(case=name, outcome="", spacing="", cal_passes=8, fresh_passes=0,
                   flat_words="", optimized_words="", loops="", fixed4_errors="",
                   replay_errors="", trace_cycles=len(trace))
    try:
        rows = candidates(*sweeps)
    except Unstable:
        check(name=="unstable_0","unexpected calibration failure")
        summary["outcome"]="REJECT_UNSTABLE"
        return summary,[],reads,trace
    check(name!="unstable_0", "expected repeatability failure")
    frontier=[]
    for row in rows:
        d=row["spacing"]
        err=sum(x!=y for x,y in zip(wave,cycles(wave,d)))
        check(row["errors"]==err,"source error misreported")
        frontier.append(dict(case=name,**{k:v for k,v in row.items() if k!="asm"}))
    summary["fixed4_errors"]=frontier[0]["errors"]
    try:
        chosen = choose(rows)
    except NoFit:
        check(not any(r["errors"]==0 and r["words"]<=128 for r in frontier),"false rejection")
        summary["outcome"]="REJECT_BUDGET"
        return summary,frontier,reads,trace
    d=chosen["spacing"]
    check(d==max(r["spacing"] for r in frontier if r["errors"]==0 and r["words"]<=128),
          "selector did not minimize passes")
    fresh={p:measure(p,wave,"fresh") for p in PHASES[d]}
    asm,raw=compile_fresh(sweeps[0],fresh,chosen)
    h=begin(sim)
    words,out=transmit(sim,h,asm,list(wave))
    trace.extend(sim.trace)
    check(len(raw)==3*words and words<=chosen["flat"],"word count regression")
    actual=[v&1 for _,v,_ in out]
    check(tuple(actual)==wave,"replay differs from original stimulus")
    summary.update(outcome="EXACT",spacing=d,fresh_passes=len(fresh),flat_words=chosen["flat"],
                   optimized_words=words,loops=chosen["loops"],replay_errors=0,trace_cycles=len(trace))
    if example:
        example.mkdir()
        (example/"sweeps.json").write_text(json.dumps([[s[p].hex() for p in range(4)] for s in sweeps],indent=2)+"\n")
        (example/"replay.asm").write_text(asm)
        (example/"replay.bin").write_bytes(raw)
        table(example/"wave.csv",[dict(clock=i,source=wave[i],fixed4=wave[i-i%4],replay=actual[i]) for i in range(WINDOW)])
    return summary,frontier,reads,trace


def mutation_checks(sim):
    # Detect duration errors and bad loop count using the independent port oracle.
    good = "COUNT 64\nbody: SETIO 129 128 2\nPIN 0 1 1\nLOOP body\nHALT RELEASE\n"
    expected = [0,0,1,1]*64
    transmit(sim,begin(sim),good,expected)
    for mutant in (good.replace("1 1\nLOOP","1 2\nLOOP"),good.replace("64","63")):
        h=begin(sim)
        # Capture full malformed window, including long mutant, before checking.
        _,ports=transmit(sim,h,mutant,[0]*330,verify=False)
        check(len(ports) in (320,252),"unexpected mutant length")
        expect_error(lambda:check([v&1 for _,v,_ in ports]==expected,"mutant rejected"),AssertionError)
    # Demonstrate a repeatable phase-correlated failure that duplicate sweeps cannot detect.
    first={p:read_phase(sim,p,tuple(int(i%4!=p) for i in range(256))) for p in range(4)}
    second={p:read_phase(sim,p,tuple(int(i%4!=p) for i in range(256))) for p in range(4)}
    check(choose(candidates(first,second))["spacing"]==4 and not any(map(any,first.values())),
          "phase-correlated negative control changed")
    return ["missing LOOP compensation detected","wrong COUNT detected","phase-correlated drift silently accepted (expected)"]


def raw_trace(values):
    return bytes(x for row in values for x in row)


def execute(a):
    dest=a.out.resolve()
    dest.mkdir(parents=True,exist_ok=False)
    status=dest/"status.txt"
    status.write_text("INCOMPLETE\n")
    frozen=json.loads((ROOT/"tools/exp13_frozen.json").read_text())
    for name,digest in frozen.items():
        check(sha(ROOT/name)==digest,"frozen input changed: "+name)
    versions={}
    for tool in ("iverilog","vvp"):
        v=subprocess.run([tool,"-V"],capture_output=True,text=True,check=True)
        versions[tool]=(v.stdout+v.stderr).splitlines()[0]
        if a.gate_bundle:
            check("version 13." in versions[tool],"gate mode requires Icarus and vvp 13")
    meta=dict(base=BASE,versions=versions,seed=SEED,sdf=False,quick=a.quick,
              gate_inputs=GATE_FILES if a.gate_bundle else None,frozen=frozen)
    (dest/"metadata.json").write_text(json.dumps(meta,indent=2)+"\n")
    cases=list(stimuli(a.quick))
    rtl=Sim(compile_sim(dest))
    rows,frontier,readbacks,ref=[],[],[],{}
    try:
        for name,wave in cases:
            example=dest/name if name in ("fast_0","periodic_0","narrow_0") else None
            row,choices,reads,trace=run_case(rtl,name,wave,example)
            rows.append(row)
            frontier.extend(choices)
            readbacks.extend(reads)
            if name in GATES:
                ref[name]=raw_trace(trace)
        controls=mutation_checks(rtl)
    finally:
        rtl.close()
    check(rows[-1]["outcome"]=="REJECT_UNSTABLE" and rows[-2]["outcome"]=="REJECT_BUDGET","controls")
    check({r["spacing"] for r in rows if r["outcome"]=="EXACT"}=={1,2,4},"missing adaptive choice")
    table(dest/"cases.csv",rows)
    table(dest/"frontier.csv",frontier)
    table(dest/"captures.csv",readbacks)
    (dest/"controls.txt").write_text("\n".join(controls)+"\n")
    pairs=[]
    if a.gate_bundle:
        gl=Sim(compile_sim(dest,a.gate_bundle.resolve()))
        try:
            for name,wave in cases:
                if name not in GATES:
                    continue
                print("Functional gate replay",name,flush=True)
                _,_,_,trace=run_case(gl,name,wave)
                data=raw_trace(trace)
                check(data==ref[name],"port mismatch "+name)
                for kind,blob in (("rtl",ref[name]),("gl",data)):
                    (dest/f"{name}.{kind}.bin.gz").write_bytes(gzip.compress(blob,mtime=0))
                pairs.append(dict(case=name,cycles=len(trace),differences=0,sha256=hashlib.sha256(data).hexdigest()))
        finally:
            gl.close()
        check(len(pairs)==len(GATES),"gate coverage incomplete")
        table(dest/"gate.csv",pairs)
    exact=[r for r in rows if r["outcome"]=="EXACT"]
    def total(field):
        return sum(r[field] for r in exact)
    summary=(f"Exp 14 {'QUICK' if a.quick else 'FULL'} RTL"+(" + TARGETED GL" if pairs else "")+" PASS\n"
             f"{len(rows)} trials, {len(exact)} exact replays ({len(exact)*256} clocks), "
             f"{sum(r['outcome']=='REJECT_BUDGET' for r in rows)} budget rejections, 1 unstable rejection.\n"
             f"Exact trials: {total('fresh_passes')} fresh passes vs {len(exact)*4} full interleaves, "
             f"plus 8 calibration captures per trial.\n"
             f"Exact trials: {total('flat_words')} flat RLE words -> {total('optimized_words')} compiled words. "
             f"{total('fixed4_errors')} fixed-D4 source mismatches -> 0 replay mismatches.\n"
             "Expected blind spot: phase-correlated drift passed duplicate calibration.\n")
    if pairs:
        summary+=f"{len(pairs)} RTL/GL pairs, {sum(r['cycles'] for r in pairs)} port cycles, zero differences. No SDF.\n"
    else:
        summary+="Gate replay not run.\n"
    from report14 import render
    render(dest,rows,frontier,summary)
    status.write_text(summary)
    print(summary,end="")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--quick",action="store_true")
    p.add_argument("--out",type=Path,default=ROOT/"test/sim_build/exp14")
    p.add_argument("--gate-bundle",type=Path)
    execute(p.parse_args())
