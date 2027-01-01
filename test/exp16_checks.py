#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Independently execute the generated width decisions, waits and pad schedule."""
import json
import sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools"))
from run_exp13 import check, expect_error
from code16 import compile_pair


def step(words, start, width):
    # Start at the RISE/FALL pair. Clock zero is the synchronized FALL match.
    check(words[start:start+2]==[0x509000,0x50e000],"capture instructions")
    pc,clk,value=start+2,1,0
    active=[]
    for _ in range(24):
        w=words[pc]
        op=w>>19
        if op==10:
            check(value==0 and w==0x509000,"rearm")
            return pc,tuple(active),clk
        pc+=1
        ticks=1
        if op in (16,19):
            if width >= (w>>6)&8191:
                pc=(w&63)+(64 if op==19 else 0)
        elif op==8:
            ticks=(w&65535)+1
        elif op==14:
            check(w&0x7ff80==0,"unconditional branch")
            pc=w&127
        elif op==2:
            check((w>>11)&255==254,"output mask")
            value=(w>>3)&255
            ticks=(w&7)+1
        else:
            raise AssertionError("bad opcode")
        if value:
            active.extend((i,value) for i in range(clk,clk+ticks))
        clk+=ticks
    raise AssertionError("no rearm")


def main():
    total=0
    for k in range(2,7):
        centres=[12,25,39,55,69,86][:k]
        data=[c+j for c in centres for j in (-2,-1,0,1,2)]
        _,blob,m=compile_pair(data)
        words=[int.from_bytes(blob[i:i+3],"little") for i in range(0,len(blob),3)]
        check(len(words)==11*k+19 and words[:2]==[0x481fff,0x2ff000],"header")
        check(m["extended"]==(k>=5),"bank selection")
        def classify(w):
            return next((i for i,c in enumerate(centres) if abs(w-c)<=3),None)
        first,empty,delay=step(words,2,96)
        check(not empty and first!=2 and delay<=m["low_clocks"],"marker")
        pending=set()
        for x in range(1,96):
            check(step(words,2,x)[:2]==(2,()),"unframed pulse")
            pc,out,delay=step(words,first,x)
            check(not out and delay<=m["low_clocks"],"first symbol")
            pending.add(pc)
            a=classify(x)
            for y in range(1,96):
                b=classify(y)
                pin=a+1 if a is not None and b==(a+1)%k else 7
                end,active,time=step(words,pc,y)
                check(end==2 and active==tuple((t,1<<pin) for t in range(4,8))
                      and time==10,"classification, output or rearm")
                total+=1
        check(len(pending)==k+1,"missing pending states")
        for pc in pending|{2,first}:
            for w in (96,100,8191,8192):
                check(step(words,pc,w)==(first,(),2),"resynchronization")
    widths=json.loads((ROOT/"programs/widths15.json").read_text())
    check(compile_pair(widths)[0]==(ROOT/"programs/pair16.asm").read_text(),"stale example")
    expect_error(lambda:compile_pair([12,95]*5),ValueError)
    expect_error(lambda:compile_pair([20]*5),ValueError)
    print(f"Exp 16 static PASS: {total} ordered width pairs, 2..6 classes, marker restart and both banks.")


if __name__=="__main__":
    main()
