#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Decode emitted words independently of the timing compiler and simulator."""
import json
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools"))
from learn15 import fit, build
from run_exp13 import check, expect_error


def execute(words, width):
    # Issue path after a successful FALL. Emulate this compiler's restricted subset.
    pc, clock = 4, 1
    response=[]
    for _ in range(20):
        w=words[pc]
        pc+=1
        op=w>>19
        ticks=1
        if op==16:
            if width >= ((w>>6)&8191):
                pc=w&63
        elif op==8:
            ticks=(w&65535)+1
        elif op==2:
            check(((w>>11)&255)==254,"bad output mask")
            value=(w>>3)&255
            ticks=(w&7)+1
        elif op==14:
            check((w&0x7ffc0)==0,"unexpected conditional branch")
            pc=w&63
        else:
            raise AssertionError("unexpected instruction")
        if op==2 or response:
            if value:
                response.extend((clock+i,value) for i in range(ticks))
        clock+=ticks
        if pc==2:
            return response,clock
    raise AssertionError("no rearm")


def main():
    total=0
    for k in range(2,7):
        centres=[5,20,48,93,800,8187][:k]
        data=[c+j for j in (0,-2,2,-1,1) for c in centres]
        model,src,img=build(data)
        check(build(data[::-1])[1]==src,"order dependence")
        check(len(img.words)<=64 and img.words[:4]==[
            (9<<19)|8191,(5<<19)|(254<<11),(10<<19)|(2<<14)|(1<<12),
            (10<<19)|(3<<14)|(2<<12)],"setup or capture")
        latency=6 if k<=3 else 7
        for w in range(1,8193):
            pin=next((i for i,c in enumerate(centres,1) if abs(c-w)<=3),7)
            pulse,ready=execute(img.words,w)
            check(pulse==[(i,1<<pin) for i in range(latency-2,latency+2)]
                  and ready==latency+4,"bad schedule")
            total+=1
    example=ROOT/"programs"
    measured=json.loads((example/"widths15.json").read_text())
    check(build(measured)[1]==(example/"respond15.tasm").read_text(),"stale example")
    check(fit(measured,0)[0]["lo"]==14 and fit(measured,2)[0]["lo"]==12,"margin")
    for bad in ([],[10]*5,[10]*5+[20]*4,[10,12,14,16,18]+[50]*5,
                list(range(10,80,10))*5,[2,10]*5,[10,8190]*5,
                [False,10]*5,[0,10]*5,[1.5,50]*5,[10,8193]*5):
        expect_error(lambda:fit(bad),ValueError)
    for margin in (-1,5,True,2):
        expect_error(lambda:fit([10,14]*5,margin),ValueError)
    print(f"Exp 15 static PASS: {total} width/image pairs, 2..6 classes, 15 rejected inputs.")


if __name__=="__main__":
    main()
