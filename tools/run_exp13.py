#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Exp 13: independent source -> sampled FIFO bytes -> generated replay -> pin oracle."""
import argparse
import csv
import hashlib
import gzip
import json
import random
import subprocess
import sys
from pathlib import Path
from learn13 import capture, replay, unpack, image
from report13 import render_report

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "test"))
from check_host_loader import Sim, Host, check

BASE_SHA = "4ab20df75ff6c04a6cf9a7b054747c0d18be2e00"
PDK_SHA = "e73adb4045731ddec21634146d536380057f6a26"
NETLIST_SHA = "03e0db7307534dd2186cfd8ca34d05759afc76d432a4c6b3ca967510d8868294"
GATE_FILES = {
    "gate_level_netlist.v": NETLIST_SHA,
    "sg13cmos5l_io.v": "ae986803821a9d6c3af9c221c33c3aa58ca23c283d3ad93ed4b3a2c45d6ccb4d",
    "sg13cmos5l_stdcell.v": "485945f1b167daa68354548f46c95bdbff7d931516fc5b4edd47f2e2cd555735",
    "sg13cmos5l_udp.v": "5491a3edf7468792b5222e7abe057e0583a407c01b2086d4fd44a55b6cf88055",
}
def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def table(path, rows):
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)

def compile_sim(out, gate=None):
    exe = out / ("gate_sim" if gate else "rtl_sim")
    args = ["iverilog", "-g2012", "-s", "tb_host_loader", "-o", str(exe)]
    if gate:
        for name, digest in GATE_FILES.items():
            check(sha(gate/name)==digest, "unexpected gate input: "+name)
        args += ["-DFUNCTIONAL", "-DSIM", "-DGL_TEST"] + [str(gate/n) for n in GATE_FILES]
    else:
        args += ["-I", str(ROOT/"src")] + [str(ROOT/"src"/n) for n in (
            "tt_um_pj_pinseq24.v","pinseq24.sv","pinseq_host.sv","pinseq_fifo8.sv")]
    subprocess.run(args+[str(ROOT/"test/tb_host_loader.sv")], check=True)
    return exe

def expect_error(fn, kind):
    try:
        fn()
    except kind:
        return
    raise AssertionError("negative control failed: expected "+kind.__name__)

def program(host, text):
    raw = image(text)
    host.load_binary(raw, extended=len(raw)>64*3)
    return len(raw)//3

def settle(sim, count, pins=0):
    sim.pins = pins
    for _ in range(count):
        sim.settle()

def source(period, kind, seed):
    """Independent cycle-domain source. No program output is consulted."""
    rnd = random.Random(seed)
    if kind == "low":
        return [0]*(64*period)
    if kind == "high":
        return [1]*(64*period)
    if kind == "glitch":
        x = [0]*(64*period)
        x[9*period+1] = 1
        return x
    if kind in ("alternating","grid"):
        bits = [i%2 for i in range(64)] if kind=="alternating" else [rnd.randrange(2) for _ in range(64)]
        return [b for b in bits for _ in range(period)]
    if kind=="offgrid":
        # At most one transition in each interval between successive samples.
        x = [0]*(64*period)
        toggles = {j*period+rnd.randrange(1,period) for j in range(63) if rnd.randrange(3)==0}
        bit = 0
        for i in range(len(x)):
            if i in toggles:
                bit ^= 1
            x[i] = bit
        return x
    if kind=="dense":
        return [rnd.randrange(2) for _ in range(64*period)]
    raise ValueError(kind)

def edges(seq):
    return [i for i in range(1,len(seq)) if seq[i]!=seq[i-1]]

def scores(wave, actual, period):
    reference = wave[::period]
    check(actual==reference, "sample-grid mismatch")
    held = [v for v in actual for _ in range(period)]
    e0,e1 = edges(wave),edges(held)
    # On each complete interval, parity alone determines the sampled transition.
    # Only a singleton transition can be paired unambiguously to that output.
    lags=[]; hidden=0
    for j in range(1,64):
        first,last=(j-1)*period,j*period
        inside=[e for e in e0 if first<e<=last]
        changed=int(reference[j]!=reference[j-1])
        hidden+=len(inside)-changed
        if len(inside)==1:
            lags.append(last-inside[0])
    hidden+=sum(e>63*period for e in e0)
    check(hidden==len(e0)-len(e1),"edge score accounting")
    return held, dict(source_edges=len(e0),reconstructed_edges=len(e1),
                      unresolved_edges=hidden, max_single_edge_lag=max(lags,default=0),
                      source_cycle_disagreements=sum(a!=b for a,b in zip(wave,held)))

def begin(sim):
    sim.trace.clear()
    sim.pins=0
    sim.reset()
    return Host(sim,max_polls=30)

def acquire(sim, host, wave, period, asm=None, *, verify=True):
    words=program(host,asm if asm is not None else capture(period))
    host.start()
    settle(sim,8) # WAIT armed, trigger remains low
    trig=len(sim.trace)
    # Capture input P0 is assigned independently of marker. Trigger is P1.
    # First sample is synchronized P0 from trigger+2.
    for i,b in enumerate([wave[0]]*2+wave+[wave[-1]]*8):
        settle(sim,1,b | (2 if i<4 else 0))
    marker=[i for i,(_,v,oe) in enumerate(sim.trace) if oe&128 and v&128]
    if verify:
        check(marker==list(range(trig+3,trig+4+64*period)), "capture marker timing")
    check(host.wait_done(max_polls=200)>=0,"capture termination")
    check(host.read_page(12)==8,"expected full RX FIFO")
    payload=bytes(host.pop_rx() for _ in range(8))
    check(host.pop_rx() is None,"unexpected extra RX byte")
    check(sim.trace[-1][2]==0,"capture release")
    return words,payload,trig

def transmit(sim,host,asm,held,*,verify=True):
    words=program(host,asm)
    start=len(sim.trace)
    host.command(4) # START, without the convenience wrapper's status transaction.
    # No subsequent host command during replay.
    settle(sim,len(held)+16)
    host.wait_done(max_polls=200)
    out=[(i,v,oe) for i,(_,v,oe) in enumerate(sim.trace[start:],start) if oe]
    check(bool(out),"missing replay")
    if verify:
        check(all(oe==0x81 and v&128 for _,v,oe in out),"replay pin ownership")
        check([i for i,_,_ in out]==list(range(out[0][0],out[0][0]+len(held))),"replay duration or gap")
        check([v&1 for _,v,_ in out]==held,"replay waveform")
    check(sim.trace[-1][2]==0,"replay pin release")
    return words,out

def vcd(path,wave,held,period):
    # Aligned logical windows; source and ideal sample-grid hold and actual replay.
    with path.open("w") as f:
        f.write("$timescale 1ns $end\n$scope module experiment13 $end\n")
        for code,name in zip("abc",["source","replayed","sample_tick"]):
            f.write(f"$var wire 1 {code} {name} $end\n")
        f.write("$upscope $end\n$enddefinitions $end\n")
        old=None
        for t,(a,b) in enumerate(zip(wave,held)):
            vals=(a,b,int(t%period==0))
            if vals!=old:
                # Each unit is a logical clock represented as 16 ns in this view.
                f.write(f"#{16*t}\n"+"".join(f"{v}{c}\n" for v,c in zip(vals,"abc")))
            old=vals
        f.write(f"#{16*len(wave)}\n")

def run_case(sim,case,folder=None):
    period,kind,seed=case
    wave=source(period,kind,seed)
    host=begin(sim)
    cw,payload,trig=acquire(sim,host,wave,period)
    held,result=scores(wave,unpack(payload),period)
    # The replay compiler receives ONLY FIFO bytes plus sample spacing.
    asm=replay(payload,period)
    rw,io=transmit(sim,host,asm,held)
    observed=[v&1 for _,v,_ in io]
    check(observed==held,"gate-independent replay oracle")
    if kind in ("grid","alternating","high","low"):
        check(result["source_cycle_disagreements"]==0,"grid source not reconstructed")
    if kind=="offgrid":
        check(result["unresolved_edges"]==0 and result["max_single_edge_lag"]<period,"offgrid bounds")
    if kind=="glitch":
        check(result["unresolved_edges"]==2 and result["source_cycle_disagreements"]==1,"aliasing control")
    if folder:
        folder.mkdir()
        (folder/"capture.asm").write_text(capture(period))
        (folder/"capture.bin").write_bytes(image(capture(period)))
        (folder/"captured.bin").write_bytes(payload)
        (folder/"replay.asm").write_text(asm)
        (folder/"replay.bin").write_bytes(image(asm))
        table(folder/"samples.csv",[dict(index=i,clock=i*period,expected=wave[i*period],captured=b) for i,b in enumerate(unpack(payload))])
        table(folder/"cycles.csv",[dict(clock=i,source=a,replayed=b) for i,(a,b) in enumerate(zip(wave,observed))])
        vcd(folder/"wave.vcd",wave,observed,period)
    return dict(period=period,profile=kind,seed=seed,capture_words=cw,replay_words=rw,
                captured_hex=payload.hex(),samples=64,sample_errors=0,replay_cycle_errors=0,
                **result,port_cycles=len(sim.trace)), list(sim.trace)

def timestamp_case(sim,width):
    host=begin(sim)
    program(host,"TMO 8192\nWAIT 0 RISE START 1\nWAIT 0 FALL STOP 1\nHALT RELEASE\n")
    host.start();settle(sim,8)
    settle(sim,width,1);settle(sim,8)
    host.wait_done()
    got=host.elapsed()
    check(got==width,"timestamp readback")
    return dict(width=width,readback=got,error=got-width),list(sim.trace)

def controls(sim):
    results=[]
    def record(name): results.append(dict(control=name,result="PASS"))
    expect_error(lambda:capture(1),ValueError);record("reject_d1")
    expect_error(lambda:replay(b"\x00"*7,2),ValueError);record("reject_short_payload")
    h=begin(sim);program(h,capture(3,timeout=32));h.start();settle(sim,50)
    check(h.status()["fault"]==4 and sim.trace[-1][2]==0,"missing trigger timeout")
    record("missing_trigger_timeout")
    h=begin(sim);program(h,"COUNT 9\nLDI RX 0x65\nwr: PUSH\nLOOP wr\nHALT RELEASE\n")
    h.start();settle(sim,40)
    check(h.status()["fault"]==10 and h.read_page(12)==8,"FIFO overflow must fault")
    check([h.pop_rx() for _ in range(8)]==[0x65]*8 and h.pop_rx() is None,"overflow loses committed bytes")
    record("ninth_push_fault_retention")
    # Actual negative microprograms exercise independent oracles.
    h=begin(sim);wave=source(3,"alternating",0)
    bad=capture(3).replace("SHIN 0 LSB 1\nPUSH","SHIN 0 LSB 2\nPUSH")
    _,badbytes,_=acquire(sim,h,wave,3,bad,verify=False)
    expect_error(lambda:scores(wave,unpack(badbytes),3),AssertionError)
    record("uncompensated_capture_detected")
    good=bytes([0xaa]*8)
    held=[b for b in unpack(good) for _ in range(3)]
    bad=replay(good,3).replace("PIN 0 1 3","PIN 0 1 4",1)
    expect_error(lambda:transmit(sim,h,bad,held),AssertionError)
    record("replay_duration_mutation_detected")
    bad=replay(good,3).replace("PIN 0 1 3","PIN 0 0 3",1)
    expect_error(lambda:transmit(sim,h,bad,held),AssertionError)
    record("replay_value_mutation_detected")
    return results

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out",type=Path,default=ROOT/"test/sim_build/exp13")
    p.add_argument("--gate-bundle",type=Path,help="version-pinned netlist and PDK models")
    p.add_argument("--quick",action="store_true",help="short RTL campaign")
    a=p.parse_args();out=a.out.resolve()
    out.mkdir(parents=True,exist_ok=False)
    status=out/"status.txt";status.write_text("INCOMPLETE\n")
    gate=a.gate_bundle.resolve() if a.gate_bundle else None
    frozen=json.loads((ROOT/"tools/exp13_frozen.json").read_text())
    for name,digest in frozen.items():
        check(sha(ROOT/name)==digest,"frozen hardware or host input changed: "+name)
    if gate:
        for tool in ("iverilog","vvp"):
            ver=subprocess.run([tool,"-V"],capture_output=True,text=True,check=True)
            check("version 13." in (ver.stdout+ver.stderr).splitlines()[0],"use matching Icarus and vvp 13")
    meta={"base_commit":BASE_SHA,"clock_model":"16 ns functional steps; metrics in cycles","seed":130024,"sdf":False}
    meta["frozen_inputs"]=frozen
    meta["gate_inputs"]=GATE_FILES if gate else None
    versions={}
    for tool in ("iverilog","vvp"):
        v=subprocess.run([tool,"-V"],capture_output=True,text=True)
        versions[tool]=(v.stdout+v.stderr).splitlines()[0]
    meta["simulator_versions"]=versions
    (out/"metadata.json").write_text(json.dumps(meta,indent=2)+"\n")
    cases=[(d,k,130024+s) for d in (2,3,4,8,16,32) for k in ("low","high","alternating","glitch","grid","offgrid","dense") for s in range(1 if k in ("low","high","alternating","glitch") else 8)]
    if a.quick: cases=[(d,k,130024) for d in (2,3,8) for k in ("alternating","glitch","offgrid","dense")]
    # Gate subset includes fast unrolled, looped, alias, off-grid, and dense cases.
    selected={(d,k,130024) for d,k in ((2,"alternating"),(2,"glitch"),(3,"offgrid"),(3,"dense"),(8,"grid"),(16,"offgrid"))}
    if a.quick: selected &= set(cases)
    rtl=Sim(compile_sim(out));rows=[];expected={};ts=[];expected_ts={}
    try:
        for case in cases:
            row,trace=run_case(rtl,case,out/"example" if case==(3,"offgrid",130024) else None)
            rows.append(row)
            if case in selected: expected[case]=trace
        for width in (1,2,3,7,8,31,64,255,1024,4096):
            row,trace=timestamp_case(rtl,width);ts.append(row)
            if width in (1,31,255):expected_ts[width]=trace
        ctl=controls(rtl)
    finally: rtl.close()
    table(out/"capture_replay.csv",rows);table(out/"timestamp.csv",ts);table(out/"controls.csv",ctl)
    files=[]
    def paired(name,reference,actual):
        check(actual==reference,"RTL/GL port mismatch: "+name)
        def raw(trace):
            return ("uo_out,uio_out,uio_oe\n"+"".join(f"{u:02x},{v:02x},{oe:02x}\n" for u,v,oe in trace)).encode()
        data=raw(reference)
        target=out/"paired_traces"
        target.mkdir(exist_ok=True)
        stem=name.replace(" ","_").replace(",","").replace("'","").replace("(","").replace(")","")
        for mode,t in (("rtl",reference),("gl",actual)):
            (target/f"{stem}.{mode}.csv.gz").write_bytes(gzip.compress(raw(t),mtime=0))
        files.append(dict(case=name,cycles=len(reference),port_differences=0,trace_sha256=hashlib.sha256(data).hexdigest()))
    if gate:
        gl=Sim(compile_sim(out,gate))
        try:
            for case,trace in expected.items():
                _,actual=run_case(gl,case)
                paired(str(case),trace,actual)
            for width,trace in expected_ts.items():
                _,actual=timestamp_case(gl,width)
                paired("timestamp_"+str(width),trace,actual)
        finally: gl.close()
        table(out/"gate_compare.csv",files)
    msg=(f"Exp 13 {'RTL + TARGETED FUNCTIONAL GL' if gate else 'RTL'} PASS\n"
         f"{len(rows)} finite windows; {sum(r['samples'] for r in rows)} samples; "
         f"{sum(r['samples']*r['period'] for r in rows)} checked replay cycles; zero sample-grid and replay mismatches.\n"
         f"{len(ts)} single-pulse timestamp readbacks; {len(ctl)} expected controls.\n"
         f"Source-grid differences and hidden edges are reported, not treated as reconstruction success.\n"
         + (f"{len(files)} paired GL trials, {sum(r['cycles'] for r in files)} port cycles, zero differences; no SDF.\n" if gate else "Gate replay not run.\n"))
    render_report(out,rows,ts,ctl,files,msg)
    status.write_text(msg);print(msg,end="")
if __name__=="__main__":
    main()
