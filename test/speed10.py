# SPDX-License-Identifier: Apache-2.0
"""Additional RTL probes. Six fixed images at W=50 and drift on the original grid."""
import cocotb
from cocotb.clock import Clock
from test_lab10 import OUT, arm, ObservedHost, payload, drain, save
from timing24 import compile_text, write_image
from imem128 import load_extended
from schedule10 import scaled
from vote10 import source


@cocotb.test()
async def speed10(dut):
    if not __debug__:
        raise RuntimeError("Use Python with assertions enabled")
    OUT.mkdir(exist_ok=True)
    cocotb.start_soon(Clock(dut.clk,16666,unit="ps").start())
    h=ObservedHost(dut)
    await h.reset()
    rows=[]
    for d in range(6):
        program=scaled(d,50)
        image=compile_text(program,extended=bool(d))
        write_image(image,OUT/f"speed{d}")
        (OUT/f"speed{d}.tasm").write_text(program)
        dut.uio_in.value=1
        if d:
            await load_extended(h.send,image.words)
        else:
            await h.program(image.words)
        held=await arm(h)
        for j in range(8):
            r=await payload(h,held,f"fast{d}.{j}",3*(j%2),(0x55,0xaa)[(j//2)%2],
                            j*19,50,50,d,j,(),last=j==7)
            assert not r["silent"] and not r["bad_stop"]
            rows.append(r)
        await drain(h,image,rows[-8:])
    for d in (0,3):
        image=compile_text(source(d),extended=bool(d))
        dut.uio_in.value=1
        if d:
            await load_extended(h.send,image.words)
        else:
            await h.program(image.words)
        for rates in (list(range(56,64)),[64]):
            held=await arm(h)
            for w in rates:
                r=await payload(h,held,f"fixed{d}.{w}",3 if w==64 else 3*(w%2),0x55,
                                0xA6,w,60,d,0,(),last=w==rates[-1],spacing=660)
                assert r["spi_out"]=={56:0x95,64:0xD5}.get(w,0x55)
                assert r["bad_stop"]==int(w==64)
                rows.append(r)
            await drain(h,image,rows[-len(rates):])
    save("frames.csv",rows)
    h.finish()
