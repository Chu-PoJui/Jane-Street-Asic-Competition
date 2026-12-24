# SPDX-License-Identifier: Apache-2.0
"""Single-image 0x55 training, stimulus and fault controls at external pins."""
from test import BUSY, DONE, READ, ROOT
from test_bridge import arm, quiet_tick, OE, IDLE
from fifo_host import FifoHost
from imem128 import load_extended
from timing24 import compile_text, write_image


def train_bits(total, corrupt=False):
    # Nine successive intervals, alternating low/high. Their sum sets the
    # recovered baud. No assumed fine alignment with the nominal bit center.
    edges = [(i*total+4)//9 for i in range(10)]
    for i in range(9):
        yield from [i&1]*(edges[i+1]-edges[i])
    yield from [1]*((total+4)//9)
    if corrupt:
        raise ValueError("invalid use")


async def adaptive(h, small, name, api):
    out, save, payload, drain = api
    idx = int(name[1:])
    rates = [56+idx,59+idx,62+idx]
    src = (ROOT/"programs/uart_spi_auto10.tasm").read_text()
    image = compile_text(src, extended=True)
    assert len(image.words)==115
    write_image(image, out/"image")
    (out/"image.tasm").write_text(src)
    h.dut.uio_in.value = 1
    await load_extended(h.send, image.words)
    frames, events = [], []

    async def train(tag, span, bad=None):
        held = await arm(h)
        h.mark(tag+".sync")
        bits = list(train_bits(span))
        expected = DONE
        pc = "reject"
        if bad == "timeout":
            # Stuck-low start with no rising edge in the allowed window.
            expected, pc, bits = 4, "pair", [0]*72
        elif bad == "low-stop":
            bits[span+20:] = [0]*(len(bits)-span-20)
        elif bad == "missing":
            # No start edge. WAIT first executes 4 clocks after START ACK.
            expected, pc, bits = 4, "sync", [1]*1020
        seen = None
        for t, v in enumerate(bits):
            h.dut.uio_in.value = v
            st = await quiet_tick(h, held)
            if st == BUSY:
                assert h.pins()==(IDLE,OE), (tag,t,h.pins())
            else:
                assert bad and st==expected, (tag,t,st)
                assert h.pins()==(IDLE,0 if st==4 else OE)
                seen=t
                break
        if bad:
            assert seen is not None, (tag,"missing rejection")
            assert await h.send(READ,1)==image.body[pc], tag
            if expected==DONE:
                assert seen == span+(27 if span>580 else 28 if span<500 else 29), (tag,seen)
                assert await h.read(4,6)==span
            else:
                assert seen == (71 if pc=="pair" else 1019), (tag,seen)
            assert await FifoHost(h.send).rx_level()==0
        events.append(dict(tag=tag, span=span if expected==DONE else "",
                           period="" if bad else (span+4)//9,
                           outcome=bad or "accepted", terminal=pc if bad else "",
                           t=seen if bad else len(bits)-1))
        return held

    async def run(tag, w, skew=0, group="clean", batch=0):
        span=9*w+skew
        held=await train(tag,span)
        n=2 if group=="bad_stop" else 8
        rows=[]
        for j in range(n):
            mode = (0,3,3,0,0,3,0,3)[j]
            k=4*batch + (0,0,1,1,2,2,3,3)[j]
            if group=="all_bytes":
                data,reply=(197*k+0x96)&255,(73*k+0x35)&255
            else:
                data=(0x55,0x55,0,255,0xaa,0xaa,0x81,0x7e)[j]
                reply=(0xA6+j*73+w)&255
            noise = ()
            if group=="glitch":
                noise = [(0,),(-1,0),(-1,0,1),(-3,3),(0,1,2,3),(-3,),(-2,2),(2,3)][j]
            r=await payload(h,held,f"{tag}.{j}",mode,data,reply,w,w,3,j,noise,
                            last=j==n-1,adaptive=True,corrupt=group=="bad_stop" and j==1)
            assert r["silent"]==int(group=="glitch" and j in (3,4))
            assert r["bad_stop"]==int(group=="bad_stop" and j==1)
            r.update(group=group, span=span, sync_delta=skew)
            rows.append(r)
        await drain(h,image,rows,elapsed=span)
        frames.extend(rows)

    # Each simulation loads just once. STARTs train at different rates.
    # The replay below is also an exact prefix of the full sweep.
    await train("reject_low",499,"low")
    await train("reject_high",581,"high")
    await train("invalid_stop",540,"low-stop")
    await run("broken",rates[1],group="bad_stop")
    for w in rates:
        await run(f"nominal{w}",w)
    await run("noise",rates[idx],group="glitch")
    if not small:
        for w in rates:
            for delta in (-4,-3,-2,-1,1,2,3,4):
                await run(f"edge{w}_{delta}",w,delta,"edge")
            for b in range(64):
                await run(f"all{w}_{b:02}",w,group="all_bytes",batch=b)
            group=[r for r in frames if r["period"]==w and r["group"]=="all_bytes"]
            for mode in (0,3):
                for key in ("uart_in","spi_out","reply","receipt","uart_out"):
                    assert sorted(r[key] for r in group if r["mode"]==mode)==list(range(256))
            h.dut._log.info("C%d  W=%d both modes complete",idx,w)
    await train("last",540,"missing" if idx==2 else "timeout")
    save("frames.csv",frames)
    save("training.csv",events)
