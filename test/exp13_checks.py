#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Static boundary checks for the capture and replay generators."""
import sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools"))
from learn13 import capture,replay,image,unpack

def main():
    patterns=[bytes([b]*8) for b in (0x00,0xff,0xaa,0x55,0x81,0xe7)]
    count=0
    # Includes mask-duration boundary and maximum PIN duration with long DELAY chains.
    for d in (2,3,4,8,9,16,32,4095,4096):
        cap=capture(d)
        assert len(image(cap))//3 == (76 if d==2 else 15)
        for raw in patterns:
            source=replay(raw,d)
            words=image(source)
            assert len(words)//3<=66
            # Decode assembled words independently of the generator.
            # Only SETIO, PIN, DELAY, HALT can appear.
            output=[];direction=0;value=0
            for i in range(0,len(words),3):
                w=int.from_bytes(words[i:i+3],"little")
                op=w>>19
                if op==5:
                    assert i==0
                    direction=(w>>11)&0xff;value=(w>>3)&1
                    duration=(w&7)+1
                elif op==1:
                    assert (w>>16)&7==0
                    value=(w>>15)&1;duration=(w&4095)+1
                elif op==8:
                    duration=(w&65535)+1
                elif op==0:
                    assert w==0 and i+3==len(words)
                    break
                else:
                    raise AssertionError("unexpected opcode")
                assert direction==0x81
                output.extend([value]*duration)
            assert output==[v for v in unpack(raw) for _ in range(d)]
            count+=1
    assert (ROOT/"programs/capture13.asm").read_text()==capture(3)
    # The generated image must reject spacings outside the supported range.
    for d in (0,1,4097):
        try:
            capture(d)
        except ValueError:
            continue
        raise AssertionError("out-of-range spacing accepted")
    print(f"Exp 13A PASS: {count} decoded replay schedules, 9 capture configurations, 3 rejected spacings")
if __name__=="__main__":
    main()
