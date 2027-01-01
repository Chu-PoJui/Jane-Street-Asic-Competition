#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Rebuild handshakes and indicator updates from the recorded top-level pins."""
import argparse
import csv
import gzip
import hashlib
import json
from pathlib import Path

from run_exp13 import GATE_FILES, check, table
from run_exp17 import BASE, SEED, campaign, selected


def read(path):
    with path.open(newline="") as f:
        return list(csv.DictReader(f))


def pulse(buf,start,count,value):
    check(0<=start and start+count<=len(buf),"response outside recording")
    buf[start:start+count]=bytes([value])*count


def indicator_model(ports, expected, u, h):
    """SER=P4, SRCLK=P5, RCLK=P6. Decode actual edges with OE active and SRCLR inactive."""
    shift=0
    edges=[]
    writes=[]
    prev=0
    for t,v in enumerate(ports):
        if v&32 and not prev&32:
            check(not (v^prev)&16,"data changed at shift edge")
            shift=((shift<<1)|((v>>4)&1)) & 255
            edges.append(t)
        if v&64 and not prev&64:
            check(len(edges)==8 and not v&32,"not eight clocks before latch")
            writes.append((t,shift,edges))
            edges=[]
        prev=v
    check(not edges and len(writes)==len(expected),"extra or missing indicator update")
    latencies=[]
    for (fall,symbol),(at,byte,rises) in zip(expected,writes):
        check(byte==[0,1,15,255][symbol],"incorrect latched bar")
        begin=fall+13+int(u<8)
        times=[begin+i*(2*h+1)+(i//u if u<8 else 0)+h for i in range(8)]
        check(rises==times,"shift edge timing")
        for t in rises:
            check(all(v&32 for v in ports[t:t+h]) and not ports[t+h]&32,"SRCLK high time")
        check(at==begin+8*(2*h+1)+(8//u if u<8 else 0),"latch time")
        check(all(v&64 for v in ports[at:at+3]) and not ports[at+3]&64,"latch length")
        latencies.append(at-fall)
    return latencies


def check_link(raw,lab,p,name,plan):
    check(len(raw)%10==0,"incomplete link record")
    tui,feedback,_,tx,toe,rui,wire,_,rx,roe=(raw[i::10] for i in range(10))
    n=len(tx)
    check(len(set(tui))==len(set(rui))==1 and set(roe)=={254},"host activity or receiver OE")
    a,b=[(16,36),(36,64),(64,16)][p-1]
    series=[bytearray(n) for _ in range(4)]
    send,recv,reply,ack=series
    updates=[]
    t=0
    success=False
    reasons=[]
    for i,kind in enumerate(plan):
        f=t+120+a+b
        for offset,w in ((0,100),(110,a),(120+a,b)):
            pulse(send,t+offset,w,1)
            if kind not in ("drop","forge"):
                lost=6 if kind=="bad" and offset==110 else 0
                pulse(recv,t+offset+1+lost,w-lost,1)
        if kind not in ("drop","forge"):
            code=128 if kind=="bad" else 1<<p
            pulse(reply,f+7,4,code)
            if kind!="bad":
                updates.append((f+1,p))
            if kind!="lost":
                pulse(ack,f+(12 if kind=="late" else 8),4,code)
        if kind=="forge":
            pulse(ack,1,n-1,14)
        if kind in ("ok","forge"):
            success=True
            pulse(send,f+12,4,64)
            done=f+16
            break
        reasons.append("NACK" if kind=="bad" else "TIMEOUT")
        pulse(send,f+12,4,16 if kind=="bad" else 32)
        t=f+130
    if not success:
        check(len(plan)==3,"retry budget")
        pulse(send,t,4,48)
        done=t+4
    check(n==done+111,"wrong completion or tail length")
    check(toe==bytes([113])*done+bytes(n-done),"sender did not release")
    check(send[:done]==tx[:done],"symbol, retry, or completion timing")
    check(recv==wire and feedback==ack,"injected fault differs from plan")
    check(reply==bytes(v&142 for v in rx),"receiver accepted wrong class or wrong timing")
    if lab==18:
        indicator_model(rx,updates,1,4)
    else:
        check(rx==reply,"unexpected indicator drive")
    return dict(lab=lab,symbol=p,name=name,attempts=i+1,outcome="ACK" if success else "LIMIT",
                reasons=" ".join(reasons),accepted=len(updates),latches=len(updates) if lab==18 else 0,
                marker_to_release=done,cycles=n)


def check_sweep(raw,u,h,words):
    ui,wire,_,rx,oe=(raw[i::5] for i in range(5))
    check(len(raw)==5*len(ui) and len(set(ui))==1 and set(oe)=={254},"schedule pins")
    ref=bytearray()
    reply=bytearray(len(ui))
    updates=[]
    for symbol,(a,b) in enumerate([(16,36),(36,64),(64,16),(16,64)],1):
        ref.extend(bytes([1])*100+bytes(10)+bytes([1])*a+bytes(10)+bytes([1])*b)
        pulse(reply,len(ref)+6,4,1<<symbol if symbol<4 else 128)
        if symbol<4:
            updates.append((len(ref),symbol))
        ref.extend(bytes(140))
    check(ref==wire and reply==bytes(v&142 for v in rx),"schedule input or response")
    lat=indicator_model(rx,updates,u,h)
    check(len(set(lat))==1 and words==64+3*u+2*(u<8),"DSE cost")
    return dict(unroll=u,ticks=h,words=words,fall_to_latch=lat[0],max_bit_period=2*h+1+int(u<8),
                updates=len(lat),cycles=len(ui))


def audit(root,create=False):
    meta=json.loads((root/"metadata.json").read_text())
    check(meta["base"]==BASE and meta["seed"]==SEED and not meta["sdf"],"metadata")
    check(meta["gate_inputs"] in (None,GATE_FILES),"wrong physical inputs")
    quick=meta["quick"]
    rows=[]
    design=[]
    pairs=[]
    ref={}
    for mode in (["rtl","gate"] if meta["gate_inputs"] else ["rtl"]):
        gate=mode=="gate"
        raw=gzip.decompress((root/(mode+".gz")).read_bytes())
        offset=0
        for group in ("link","sweep"):
            records=read(root/(mode+"_"+group+".csv"))
            if group=="link":
                tests=[t for t in campaign(quick) if not gate or selected(*t[:3])]
            else:
                tests=[(u,h) for u in (1,2,4,8) for h in (2,3,4,5)
                       if not gate or (u,h) in ((1,4),(8,2))]
            check(len(records)==len(tests),"test list")
            for item,test in zip(records,tests):
                check(offset==int(item["start"]),"bad trace offset")
                end=offset+int(item["size"])
                blob=raw[offset:end]
                offset=end
                if group=="link":
                    check((int(item["lab"]),int(item["symbol"]),item["name"],tuple(item["plan"].split()))==test,
                          "stimulus plan")
                    result=check_link(blob,*test)
                    if not gate:
                        rows.append(result)
                else:
                    check((int(item["unroll"]),int(item["ticks"]))==test,"DSE inputs")
                    result=check_sweep(blob,*test,int(item["words"]))
                    if not gate:
                        design.append(result)
                key="-".join(map(str,test[:3]))
                if gate:
                    check(blob==ref[key],"paired difference "+key)
                    pairs.append(dict(case=key,cycles=result["cycles"],differences=0,
                                      sha256=hashlib.sha256(blob).hexdigest()))
                else:
                    ref[key]=blob
        check(offset==len(raw),"extra trace bytes")

    def output(filename,data):
        if create:
            table(root/filename,data)
        else:
            check(read(root/filename)==[{k:str(v) for k,v in r.items()} for r in data],
                  "changed summary "+filename)
    output("transactions.csv",rows)
    output("schedules.csv",design)
    if pairs:
        output("pairs.csv",pairs)
    rand=[r for r in rows if r["name"].startswith("seed")]
    app=[r for r in rows if r["lab"]==18]
    lines=["Exp 17-19 "+("QUICK" if quick else "FULL")+" RTL"+(" + TARGETED GL" if pairs else "")+" PASS",
           f"17: {len(rows)-len(app)} link trials. Maximum three attempts. "
           "Three false ACK controls succeeded at the sender without delivery.",
           f"18: {len(app)} trials, {sum(r['latches'] for r in app)} latched writes, "
           f"{sum(r['latches']>1 for r in app)} trials with repeated writes.",
           "19: 16 designs, 48 verified writes and 16 NACKs. All reply edges at +6 clocks."]
    if rand:
        check(len(rand)==96,"missing randomized cases")
        lines.insert(2,f"Randomized 17: {sum(r['outcome']=='ACK' for r in rand)}/96 confirmed, "
                     f"{sum(bool(r['accepted']) for r in rand)}/96 delivered at least once, "
                     f"{sum(r['accepted']>1 for r in rand)} repeated deliveries.")
    lines.append(f"{len(pairs)} paired traces, {sum(r['cycles'] for r in pairs)} cycles, zero differences. No SDF."
                 if pairs else "Gate comparisons excluded.")
    summary="\n".join(lines)+"\n"
    if create:
        (root/"status.txt").write_text(summary)
    else:
        check((root/"status.txt").read_text()==summary,"status mismatch")
    from report17 import render
    render(root,rows,design,summary)
    print(summary,end="")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("results",type=Path)
    audit(p.parse_args().results)
