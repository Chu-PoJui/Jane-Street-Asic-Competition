#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Independent assembled-word execution, limits and decision tests for Exp 14."""
from itertools import product
from pathlib import Path
import random
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools"))
from adapt14 import encode, candidates, choose, compile_fresh, sampler, Unstable, NoFit
from learn13 import image
from run_exp13 import check, expect_error


def decode(blob):
    """Decode final machine words, including clocks occupied by control flow."""
    words = [int.from_bytes(blob[j:j+3],"little") for j in range(0,len(blob),3)]
    active = False
    level = pc = count = 0
    output = []
    for _ in range(300):
        check(0<=pc<len(words),"bad PC")
        w=words[pc]
        pc+=1
        op=w>>19
        ticks=1
        if op==0:
            check(w==0 and pc==len(words),"HALT RELEASE must end the image")
            return tuple(output)
        if op==5:
            check(((w>>11)&255)==129 and ((w>>3)&254)==128,"SETIO mask or marker")
            active=True
            level=(w>>3)&1
            ticks=(w&7)+1
        elif op==1:
            check(active and (w>>16)&7==0,"wrong pin")
            level=(w>>15)&1
            ticks=(w&4095)+1
        elif op==8:
            ticks=(w&65535)+1
        elif op==11:
            count=w&255
            check(count>0,"zero counter")
        elif op==12:
            check(count>0,"loop underflow")
            count-=1
            if count:
                pc=w&127
        else:
            raise AssertionError("unexpected opcode")
        if active:
            output.extend([level]*ticks)
    raise AssertionError("no HALT")


def pack(seq):
    return {p:bytes(sum(seq[p+4*k+32*j]<<k for k in range(8)) for j in range(8))
            for p in range(4)}


def main():
    rng=random.Random(140024)
    fit=blocked=loops=0
    for d in range(4):
        blob=image(sampler(d))
        check(len(blob)==45 and (int.from_bytes(blob[6:9],"little")&4095)==d,"phase encoding")
    # Exhaustively vary 8-clock motifs, including runs that cross motif boundaries.
    seqs=[motif*32 for motif in product(range(2),repeat=8)]
    for _ in range(256):
        seqs.append(tuple(rng.randrange(2) for _ in range(256)))
        block=tuple(rng.randrange(2) for _ in range(rng.randrange(3,28)))
        seqs.append((block*86)[:256])
    for seq in seqs:
        flat,asm=encode(seq)
        words=len(asm.splitlines())
        check(words<=flat,"compiler expanded flat fallback")
        if words>128:
            expect_error(lambda:image(asm),ValueError)
            blocked+=1
        else:
            check(decode(image(asm))==seq,"decoded schedule differs")
            fit+=1
            loops+=int("LOOP" in asm)
    seq=(0,0,1,1)*64
    data=pack(seq)
    rows=candidates(data,data)
    exact=choose(rows)
    check((exact["spacing"],exact["words"],exact["flat"])==(2,5,129),"D2 and 5-word loop")
    example = Path(__file__).resolve().parents[1]/"programs/replay14.asm"
    check(exact["asm"]==example.read_text(),"example differs from generated image")
    expect_error(lambda:choose(rows,budget=4),NoFit)
    expect_error(lambda:choose(rows,budget=129),ValueError)
    expect_error(lambda:choose(rows,tolerance=-1),ValueError)
    check(choose(rows,budget=4,tolerance=128)["spacing"]==4,"explicit approximation")
    # One hidden input cycle changes the required setting and the selected image.
    pulse=pack((0,)*255+(1,))
    plans=candidates(pulse,pulse)
    check(choose(plans)["spacing"]==1,"missed trailing pulse")
    check(choose(plans,tolerance=1)["spacing"]==4,"explicit 1-cycle tolerance")
    altered=dict(data)
    altered[2]=bytes(8)
    expect_error(lambda:candidates(data,altered),Unstable)
    expect_error(lambda:compile_fresh(data,{0:data[0],2:altered[2]},exact),Unstable)
    expect_error(lambda:compile_fresh(data,{0:data[0]},exact),ValueError)
    expect_error(lambda:encode([0]*255),ValueError)
    expect_error(lambda:sampler(4),ValueError)
    print(f"Exp 14 controls PASS: {fit} decoded images ({loops} looped), "
          f"{blocked} oversized schedules rejected; {len(seqs)} tested sequences.")


if __name__=="__main__":
    main()
