#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Explore all three-slot feedback histories in a restricted word decoder."""
from itertools import product
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools"))
from run_exp13 import check,expect_error
from learn13 import image
from link17 import sender,indicator
from select19 import choose


def decode(blob,feedback):
    words=[int.from_bytes(blob[i:i+3],"little") for i in range(0,len(blob),3)]
    pc=count=v=0
    attempt=-1
    pins=[]
    for _ in range(5000):
        w=words[pc]
        pc+=1
        op=w>>19
        duration=1
        if op==0:
            check(w==0,"release")
            return pins
        if op==5:
            check(w>>11&255==113,"bad OE")
            v=w>>3&255
            duration=(w&7)+1
        elif op==1:
            check((w>>16)&7==0,"wrong pin")
            duration=(w&4095)+1
            v=(v&254)|((w>>15)&1)
            if duration==100:
                attempt+=1
        elif op==2:
            mask=w>>11&255
            v=(v&~mask)|((w>>3)&mask)
            duration=(w&7)+1
        elif op==8:
            duration=(w&65535)+1
        elif op==11:
            count=w&255
        elif op==12:
            count-=1
            if count:
                pc=w&127
        elif op==14:
            cond=w>>13&7
            check(cond in (0,4),"unexpected branch")
            if cond==0 or feedback[attempt]&(1<<(w>>16&7)):
                pc=w&127
        else:
            raise AssertionError("bad opcode")
        pins.extend([v]*duration)
    raise AssertionError("unbounded retry")


def main():
    tested=0
    for p,(a,b) in enumerate(((16,36),(36,64),(64,16)),1):
        frame=[1]*100+[0]*10+[1]*a+[0]*10+[1]*b
        for limit in (1,2,3):
            blob=image(sender(p,limit))
            # No reply, NACK, correct echo, different echo, or conflicting NACK and echo.
            for responses in product([0,128,1<<p,1<<(p%3+1),128|(1<<p)],repeat=limit):
                exp=[0]*17
                for response in responses:
                    exp+=frame+[0]*12
                    if response==1<<p:
                        exp+=[64]*4
                        break
                    exp+=[16 if response&128 else 32]*4+[0]*114
                else:
                    exp+=[48]*4
                check(decode(blob,responses)==exp,"invalid transmission or retry")
                tested+=1
        check(decode(image(sender(p,255)),[0]*255)[-4:]==[48]*4,"maximum attempts")
    for args in [(0,1),(4,1),(1,0),(1,256),(1,True)]:
        expect_error(lambda:sender(*args),ValueError)
    for args in [(3,2),(8,1),(2,6)]:
        expect_error(lambda:indicator(*args),ValueError)
    check(sender(1)==(ROOT/"programs/retry17.asm").read_text(),"stale sender")
    check(indicator()==(ROOT/"programs/indicator18.asm").read_text(),"stale indicator")
    rows=[]
    for u,w in zip((1,2,4,8),(69,72,78,88)):
        for h in range(2,6):
            rows.append(dict(unroll=u,ticks=h,words=w,updates=3,max_bit_period=2*h+1+int(u<8),
                fall_to_latch={1:62,2:58,4:56,8:53}[u]+16*(h-2)))
    check(choose(rows,72,4,90)["unroll"]==2,"constrained optimum")
    check(choose(rows,128,2)["fall_to_latch"]==53,"fastest")
    for fn in [lambda:choose(rows,68),lambda:choose(rows,72,4,89),lambda:choose(rows[:-1])]:
        expect_error(fn,ValueError)
    print(f"PASS: {tested} feedback histories, retry limits 1..3 and 255, generator and selector controls.")


if __name__=="__main__":
    main()
