# SPDX-License-Identifier: Apache-2.0
"""Review Exp 10 from committed image bytes and a capture at the seven data/control ports."""
import csv
import gzip
from hashlib import sha256
import xml.etree.ElementTree as ET
from vote10 import vectors, oracle, compile_b, ROOT
from timing24 import compile_text
from schedule10 import schedules, scaled

B = [f"B{d}" for d in range(6)]
C = [f"C{k}" for k in range(3)]
FULL = [n+"-full" for n in B+C+["S"]]
REPLAY = [n+"-rtl" for n in B+C]
GATES = [n+"-gl" for n in B+C]


def need(test, why):
    if not test:
        raise ValueError(why)


def read(p):
    with p.open(newline="") as f:
        return list(csv.DictReader(f))


def save(p, rows):
    with p.open("w",newline="") as f:
        w=csv.DictWriter(f,fieldnames=rows[0])
        w.writeheader()
        w.writerows(rows)


def binary(img):
    return b''.join(w.to_bytes(3,"little") for w in img.words)


def load(path):
    key = path.name
    typ,kind = key.split("-")
    cases=ET.parse(path/"results.xml").findall(".//testcase")
    need(len(cases)==1 and cases[0].get("name")==("speed10" if typ=="S" else "lab10")
         and not any(cases[0].find(q) is not None for q in ("failure","skipped","error")),key+" XML failed")
    data=read(path/"frames.csv")
    count=66 if typ=="S" else ((3328 if kind=="full" else 32) if typ in B
                              else (1762 if kind=="full" else 34))
    need(len(data)==count and len({r["case"] for r in data})==count,key+" frame set")
    if typ=="S":
        for d in range(6):
            img=compile_text(scaled(d,50),extended=bool(d))
            need(binary(img)==(path/f"speed{d}.bin").read_bytes(),key+" speed binary")
    else:
        img=(compile_b(int(typ[1])) if typ in B else
             compile_text((ROOT/"programs/uart_spi_auto10.tasm").read_text(),extended=True))
        need(binary(img)==(path/"image.bin").read_bytes(),key+" image mismatch")
    for r in data:
        w=int(r["period"])
        want=(38,w//2+14,w+w//2+10,8*w+w//2+10,9*w+18)
        got=tuple(int(r[x]) for x in ("cs","tx_start","first_rise","last_rise","release"))
        need(want==got and r["min_lead"] in ("",str(7-int(r["spacing"]))),key+" timing "+r["case"])
        need(r["reply"]==r["uart_out"] and r["receipt"]==("" if int(r["bad_stop"]) else r["reply"]),
             key+" TX or receipt mismatch")
        need(int(r["silent"])==int(r["uart_in"]!=r["spi_out"] and r["bad_stop"]=="0"),key+" silent error flag")
    clocks,digest=(path/"pin_hash.txt").read_text().split()
    pins=gzip.decompress((path/"pins.bin.gz").read_bytes())
    need(len(pins)==7*int(clocks) and sha256(pins).hexdigest()==digest,key+" pin digest")
    marks=read(path/"marks.csv")
    starts={r["case"]:int(r["start"]) for r in marks}
    need(len(starts)==len(marks) and len(set(starts.values()))==len(starts),key+" markers")
    # Independently decode the wire at every selected positive SCK edge and
    # UART center from the compact port recording. No PC or internal state.
    for r in data:
        a=7*starts[r["case"]]
        n=int(r["clocks"])
        segment=pins[a:a+n*7]
        sel=32 if int(r["mode"])==0 else 16
        bus=segment[5::7]
        start,stop=int(r["cs"]),int(r["release"])
        need(len(bus)==n and segment[6::7]==b"\x7a"*n and
             segment[2::7]==bytes([segment[2]])*n and
             segment[3::7]==bytes([(segment[2]&128)|64])*(n-1)+bytes([segment[-4]]),
             key+" host, BUSY or OE")
        need(segment[-4] in ((segment[2]&128)|32,(segment[2]&128)|64),key+" terminal state")
        need(bus[start-1]&48==48 and bus[stop]&48==48 and
             all((p&48)==sel for p in bus[start:stop]),key+" chip select")
        rises=[i for i in range(start,stop) if bus[i]&8 and not bus[i-1]&8]
        w=int(r["period"])
        need(rises==[int(r["first_rise"])+j*w for j in range(8)],key+" SCK")
        spi=sum(((bus[t]>>1)&1)<<j for j,t in enumerate(rises))
        uart=sum(((bus[int(r["tx_start"])+(j+1)*w+w//2]>>6)&1)<<j for j in range(8))
        need(spi==int(r["spi_out"]) and uart==int(r["uart_out"]),key+" pin decoder "+r["case"])
    return data,pins,starts


def audit_b(rows,d):
    for r,case in zip(rows,vectors()):
        got=(r["kind"],*(int(r[x]) for x in ("a","b","mode","uart_in","bit")))
        need(case==got and int(r["spacing"])==d and r["period"]=="60","unpaired B case")
        need(int(r["spi_out"]) == (case[4] ^ (oracle(case,d)<<case[5])) and
             r["bad_stop"]=="0","B vote oracle "+r["case"])
    single=[r for r in rows if r["kind"]=="single"]
    split=[r for r in rows if r["kind"]=="split"]
    need(len(single)==2496 and len(split)==800,"B coverage")
    errors=[sum(int(r["silent"]) for r in single if int(r["b"])==k) for k in range(1,7)]
    return dict(d=d,words=len(compile_b(d).words),lead=7-d,tx=44,
                **{f"width{k+1}":n for k,n in enumerate(errors)},single=sum(errors),single_n=len(single),
                split=sum(int(r["silent"]) for r in split),split_n=len(split),
                all_taps=len({r["taps"] for r in rows}))


def audit_c(root,groups,full):
    rows=[]
    allspans=set()
    for name,data in groups.items():
        typ=name[:2]
        tr=read(root/name/"training.csv")
        expected=225 if full else 9
        need(len(tr)==expected and [r["outcome"] for r in tr[:3]]==["low","high","low-stop"]
             and tr[-1]["outcome"]==("missing" if typ=="C2" else "timeout"),name+" negative controls")
        valid={r["tag"]:int(r["span"]) for r in tr if r["outcome"]=="accepted"}
        allspans.update(valid.values())
        for r in data:
            span=valid[r["case"].split(".")[0]]
            need(int(r["span"])==span and (span+4)//9==int(r["period"])==int(r["wire"]),
                 name+" profile or training span")
            need(int(r["silent"])==int(r["case"] in ("noise.3","noise.4")) and
                 int(r["bad_stop"])==int(r["case"]=="broken.1"),name+" unexpected error")
        rows+=data
    need(allspans==(set(range(500,581)) if full else {9*w for w in range(56,65)}),"training coverage")
    summary=[]
    for w in range(56,65):
        group=[r for r in rows if int(r["period"])==w and r["group"] in ("clean","edge","all_bytes")]
        need(len(group)==(584 if full else 8),"clean frame count")
        if full:
            for mode in ("0","3"):
                for col in ("uart_in","spi_out","reply","receipt","uart_out"):
                    values=[int(r[col]) for r in group if r["mode"]==mode and r["group"]=="all_bytes"]
                    need(sorted(values)==list(range(256)),f"coverage W{w} mode {mode} {col}")
        summary.append(dict(w=w,baud=round(60_000_000/w,3),frames=len(group),
                            errors=sum(int(r["silent"]) for r in group),tx=w//2+14,
                            rise=w+w//2+10,lead=4,low=w//2,high=(w+1)//2))
    return summary


def compare(root,n):
    a,b=root/(n+"-rtl"),root/(n+"-gl")
    rtl,x,marks=load(a)
    gate,y,_=load(b)
    if x!=y:
        offset=next((i for i,(u,v) in enumerate(zip(x,y)) if u!=v),min(len(x),len(y)))
        tick,col=divmod(offset,7)
        label=max((k for k,v in marks.items() if v<=tick),key=marks.get,default="load")
        port=("ena","rst_n","ui_in","uo_out","uio_in","uio_out","uio_oe")[col]
        raise ValueError(f"{n} first difference tick {tick} {port} at {label}, byte {offset}")
    for f in ["frames.csv","image.bin","marks.csv"]+(["training.csv"] if n in C else []):
        need((a/f).read_bytes()==(b/f).read_bytes(),n+" mismatch "+f)
    return dict(run=n,frames=len(rtl),cycles=len(x)//7,differences=0,sha256=sha256(x).hexdigest())


def summarize(root,full,replay,gl):
    timing,speed,mutants=schedules()
    save(root/"adaptive_contracts.csv",timing)
    save(root/"speed_contracts.csv",speed)
    save(root/"mutation_checks.csv",mutants)
    lines=["Static checks passed for 81 spans, 72 fixed schedules and 8 negative controls."]
    if full:
        datasets={name:load(root/name)[0] for name in FULL}
        b=[audit_b(datasets[n+"-full"],d) for d,n in enumerate(B)]
        save(root/"sampling.csv",b)
        best=min((r for r in b if r["lead"]>=4),key=lambda r:(r["single"],r["split"],r["words"]))
        need(best["d"]==3,"review sample spacing in the adaptive image")
        c=audit_c(root,{n+"-full":datasets[n+"-full"] for n in C}, True)
        save(root/"autobaud.csv",c)
        fast=datasets["S-full"]
        need(all(r["period"]=="50" and r["uart_in"]==r["spi_out"] for r in fast[:48]),"speed failure")
        for d in (0,3):
            block=[r for r in fast[48:] if int(r["spacing"])==d]
            need([int(r["wire"]) for r in block]==list(range(56,65)) and
                 [int(r["spi_out"]) for r in block]==[149]+[85]*7+[213] and
                 [int(r["bad_stop"]) for r in block]==[0]*8+[1],"rate control")
        lines += [f'10B RTL   19,968 frames. MV-3 recorded {best["single"]}/2496 single and {best["split"]}/800 split errors.',
                  'Rate controls   48 fast frames and 18 fixed-receiver drift probes.',
                  '10C RTL   5,256 clean frames including all bytes at nine rates in two modes. 30 injected frames.',
                  'The campaign deliberately includes silent errors and bad stops. PASS means the expected outcomes.']
    if replay:
        rsets={n+"-rtl":load(root/(n+"-rtl"))[0] for n in B+C}
        audit_c(root,{n+"-rtl":rsets[n+"-rtl"] for n in C},False)
        for d,n in enumerate(B):
            data=rsets[n+"-rtl"]
            for r,v in zip(data,vectors()):
                need(int(r["silent"])==oracle(v,d),"short replay oracle")
        if full:
            for n in B+C:
                r=rsets[n+"-rtl"]
                need(datasets[n+"-full"][:len(r)]==r,n+" replay differs from full stimulus")
        lines.append("Short RTL   294 frames in nine independent simulations.")
    if gl:
        checks=[compare(root,n) for n in B+C]
        save(root/"gate_comparison.csv",checks)
        cycles=sum(r["cycles"] for r in checks)
        lines.append(f"10D functional gates   294 paired frames, {cycles:,} sampled cycles, zero port differences. No SDF.")
    return lines
