# SPDX-License-Identifier: Apache-2.0
"""Cycle contracts for the adaptive program and a bounded fixed-rate speed probe."""
from pathlib import Path
from paths24 import analyze
from timing24 import compile_text
from vote10 import source, ROOT


def scaled(d, t):
    """Constant even period. Keep SELECT at +31, CS at +38 and the Exp 9 SPI phase."""
    if t%2 or not (50<=t<=72):
        raise ValueError("this sweep uses even periods 50..72, TX start must follow CS")
    h=t//2
    s=source(d)
    def change(old, new, n=1):
        nonlocal s
        if s.count(old)!=n:
            raise ValueError("unmatched bridge edit: "+old)
        s=s.replace(old,new)
    for m in (0,3):
        change(f".check select{m} 6 start{m}",f".check select{m} {h-24} start{m}")
        change(f".check start{m} 26 bit{m}",f".check start{m} {h-4} bit{m}")
        change(f".period bit{m} 1000000baud",f".period bit{m} {t}")
        change(f".check bit{m} {22-d} sample{m}",f".check bit{m} {h-8-d} sample{m}")
        change(f".check bit{m} 30 rise{m}",f".check bit{m} {h} rise{m}")
        change(f"PIN {4+(m==3)} 0 6",f"PIN {4+(m==3)} 0 {h-24}")
        change(f"rest{m}:    DELAY 23",f"rest{m}:    DELAY {h-7}")
    change(".check route 527 finish",f".check route {9*t-13} finish")
    change(".check finish 12 stop",f".check finish {h-18} stop")
    change(".check tail 58 full", f".check tail {t-2} full")
    change(".check bad 120 framing", f".check bad {2*t} framing")
    change("PIN 6 0 25", f"PIN 6 0 {h-5}",2)
    change("OUTM 0x0A 0 8          # Both CS lines are high. Restore SCK and MOSI.\n          DELAY 4",
           f"OUTM 0x0A 0 {min(h-18,8)}"+(f"\n          DELAY {h-26}" if h>26 else ""))
    change("tail:     DELAY 58", f"tail:     DELAY {t-2}")
    for level in (0,1):
        change(f"PIN 6 {level} 60",f"PIN 6 {level} {t}")
    return f"# Exp 10B fixed speed sweep. {t} clocks per bit.\n"+"\n".join(
        line.split('#')[0].rstrip() for line in s.splitlines() if line.split('#')[0].strip())+"\n"


def audit_c(img, span):
    """Condition BGEW edges on the measured span. Keep both SPI mode paths.
    This is valid only after a successful STOP capture with no further
    timestamp writes. All untaken/forced replacements keep the same issue cost.
    """
    if not 500<=span<=580:
        raise ValueError("rejected span")
    words=img.words[:]
    addr=img.body
    w=(span+4)//9
    half=w//2
    for pc in range(addr["listen"],len(words)):
        word=words[pc]
        op=word>>19
        if op==10 and ((word>>12)&3):
            raise ValueError("capture would invalidate width specialization")
        if op in (16,19):
            dest=(word&63)+(64 if op==19 else 0)
            words[pc]=((14<<19)|dest) if span>=((word>>6)&8191) else 8<<19
    def check(start, goals):
        pc=addr[start.lstrip("@")]
        ends={addr[label]:(v,v) for label,v in goals.items()}
        got=analyze(words,pc,ends,matched=start.startswith("@")).ranges
        if got!=ends:
            raise ValueError(f"span {span}, {start} wanted {ends} but got {got}")
    check("@listen",{"listen":31, "start":half+12})
    check("route",{"select0":5,"select3":5})
    check("route",{"finish":9*w-13})
    check("start",{"bit":w-half-4})
    check("bit",{"sample":half-11})
    check("sample",{"mosi0_":7,"mosi1_":7})
    check("bit",{"rise":half})
    check("bit",{"bit":w,"end0":w,"end3":w})
    check("rise",{"capture":2})
    check("rise",{"lo":4,"hi":4})
    check("finish",{"stop":half-18})
    check("stop",{"good":12,"bad":12})
    check("good",{"listen":2,"tail":2})
    check("tail",{"full":62})
    check("bad",{"framing":128})
    return dict(span=span,w=w,tx=half+14,first_sck=w+half+10,period=w,mosi_lead=4,
                stop=9*w+half,checks=15)


def schedules():
    text=(ROOT/"programs/uart_spi_auto10.tasm").read_text()
    image=compile_text(text,extended=True)
    rows=[audit_c(image,n) for n in range(500,581)]
    speed=[]
    for d in range(6):
        for w in range(50,73,2):
            cfg=compile_text(scaled(d,w),extended=bool(d))
            speed.append(dict(d=d,period=w,words=len(cfg.words),tx=w//2+14,
                              lead=7-d,baud=round(60_000_000/w,3)))
    # Negative controls on launch thresholds at every profile boundary.
    bad=[]
    for n in (509,518,527,536,545,554,563,572):
        mutated=compile_text(text.replace(f"BGEW {n} ",f"BGEW {n+1} "),extended=True)
        try:
            audit_c(mutated,n)
        except ValueError as err:
            bad.append(dict(span=n,changed_to=n+1,rejected=str(err)))
        else:
            raise ValueError("missed forced schedule error")
    return rows,speed,bad
