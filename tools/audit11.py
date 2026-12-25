# SPDX-License-Identifier: Apache-2.0
"""Decode recorded ports independently of the clock-by-clock expected file."""
from array import array
from bisect import bisect_right
from collections import Counter
from hashlib import sha256
import gzip
from itertools import product
import json
from pathlib import Path
import tempfile
from mix11 import PROTOCOLS, U,S,I, WRAP, WORDS, PROGRAM, check, table, plan, SEEDS, assemble

LONG=('B0','B1','B2','B3','Cx','D')
SHORT=('A','Bf','C')
MUTANTS={
    'UART_stop':('A','PIN 0 1 60','PIN 0 0 60'),
    'SPI_high':('A','PIN 1 1 3','PIN 1 1 2'),
    'I2C_high':('A','WAIT 6 HIGH NONE 57','WAIT 6 HIGH NONE 56'),
    'RX_guard':('C','BR RXSPACE choose','BR AL choose'),
    'selector':('A','BGEW 16 spi','BGEW 17 spi'),
}
def image(key):
    if key not in MUTANTS: return WORDS
    _,old,new=MUTANTS[key]
    src=PROGRAM.read_text()
    check(old in src, 'mutant anchor missing')
    words=assemble(src.replace(old,new,1),extended=True)
    check(len(words)==len(WORDS) and sum(a!=b for a,b in zip(words,WORDS))==1,'bad mutation')
    return words

def digest(raw):
    return sha256(raw).hexdigest()

def first_delta(ref,got):
    # Run-length records must agree on both change time and value, including END.
    if ref==got: return None
    for a,b in zip(ref.splitlines(),got.splitlines()):
        if a!=b:
            return min(int(a.split()[0]),int(b.split()[0])),a.decode(),b.decode()
    raise ValueError('truncated trace or extra records')

class Pins:
    def __init__(self,data):
        self.t=array('I')
        self.v=array('Q')
        self.cycles=None
        for line in data.splitlines():
            t,w=line.split()
            if w==b'END':
                self.cycles=int(t)
                break
            self.t.append(int(t))
            self.v.append(int(w,16))
        check(self.cycles and self.t[0]==0 and self.t[-1]<self.cycles,'invalid trace')

    def at(self,t):
        return self.v[bisect_right(self.t,t)-1]

    def pin(self,t,p):
        return (self.at(t)>>(16+p))&1

    def edges(self,t,u,p,level):
        i=bisect_right(self.t,t-1)
        j=bisect_right(self.t,u)
        mask=1<<(16+p)
        return [self.t[k] for k in range(i,j) if ((self.v[k]^self.v[k-1])&mask)
                and bool(self.v[k]&mask)==level]

    def window(self,t,u):
        # Viewer consumes recorded samples only, relative to the first requested clock.
        a=max(0,t)
        b=min(u,self.cycles-1)
        return [[0,f'{self.at(a):011x}']]+[
            [self.t[k]-a,f'{self.v[k]:011x}'] for k in range(bisect_right(self.t,a),bisect_right(self.t,b))]

def host(p,h):
    # Decode ACK transitions, not the schedule, including all IMEM uploads and
    # successful pops. Failed START after a terminal fault must set host error.
    old=staged=0
    load=[]
    pushed=[]
    received=[]
    starts=[]
    commands=0
    pending=None
    for t,v in zip(p.t,p.v):
        ack=(v>>31)&1
        if ack==old: continue
        old=ack
        ui=(v>>32)&255
        reply=(v>>24)&127
        cmd=(ui>>4)&7
        d=ui&15
        check(ack==ui>>7 and (p.at(t-2)>>32)&255==ui, ('ACK skew',t))
        commands+=1
        if cmd==1: load.append(d)
        if cmd==2: staged=(staged&240)|d
        if cmd==3: staged=(staged&15)|(d<<4)
        if cmd==4 and reply==64: starts.append(t)
        if cmd==7 and d==1 and reply==1: pushed.append(staged)
        if cmd==7 and d==2 and reply==1:
            check(pending is None,('missing RX read',t))
            pending=-1
        if cmd==6 and d==13:
            check(pending==-1 and reply<16,('RX snapshot',t))
            pending=reply
        if cmd==6 and d==14:
            check(pending is not None and pending>=0 and reply<16,('RX snapshot',t))
            received.append(pending+16*reply)
            pending=None
    check(commands==h.commands and len(starts)==h.starts,'host command count')
    check(load==[w>>i&15 for w in WORDS for i in range(0,24,4)]*h.loads,'wrong IMEM contents')
    check(received==[x['receipt'] for x in h.records if x['receipt']!=''] and pending is None,'RX order')
    return starts,len(pushed),len(received)

def msb(bits):
    val=0
    for b in bits: val=val*2+b
    return val

def observe(p,row):
    k=row['case']
    proto=row['protocol']
    a,b=row['launch'],row['end']
    v=row['tx']
    decoded=reply=ack=latency=''
    if row['rise']!='':
        t=row['rise']
        f=t+row['width']
        check(p.edges(t,f,7,True)==[t] and p.edges(t,f,7,False)==[f],('width',t))
    if row['status']!=64:
        check((p.at(b)&255)==0 and (p.at(b)>>24)&127==row['status'],('terminal',b))
    if a!='':
        if proto==U:
            start=p.edges(f,a+5,0,False)
            check(start==[a],('UART start',a))
            frame=[p.pin(start[0]+30+60*j,0) for j in range(10)]
            check(frame[0]==0 and frame[-1]==1,'8N1 framing')
            decoded=msb(reversed(frame[1:9]))
        elif proto==S:
            start=p.edges(f,b,4,False)
            check(start==[a] and p.edges(f,b,4,True)==[a+136],('CS',a))
            rises=p.edges(a,b,1,True)
            check(rises==list(range(a+8,a+136,16)) and
                  p.edges(a,b,1,False)==[x+8 for x in rises],('SPI clock',a))
            decoded=msb(p.pin(x,2) for x in rises)
            reply=msb(p.pin(x,3) for x in rises)
            check(reply==row['receipt'] and (reply!=row['miso'])==(k=='MISO_FLIP'),('MISO',a))
        else:
            start=[x for x in p.edges(f,b,5,False) if p.pin(x,6)]
            check(start==[a],('I2C START',a))
            if k!='SCL_TIMEOUT':
                stop=[x for x in p.edges(a,b,5,True) if p.pin(x,6)]
                check(len(stop)==1,('I2C STOP',a))
                rises=p.edges(a,stop[0],6,True)
                falls=p.edges(a,stop[0],6,False)
                count=10 if k=='ADDR_NACK' else 19
                check(len(rises)==len(falls)==count,('SCL count',a))
                check(all(y-x==90+(row['stretch'] if j==row['pulse'] else 0)
                          for j,(x,y) in enumerate(zip(falls,rises),1)),'SCL low')
                check(all(y-x==60 for x,y in zip(rises,falls[1:]+stop)),'SCL high')
                bits=[p.pin(x,5) for x in rises[:-1]]
                check(msb(bits[:8])==0xA0,('I2C address',a))
                ack=''.join(str(x) for x in bits[8::9])
                check(ack=={'ADDR_NACK':'1','DATA_NACK':'01'}.get(k,'00'),('target ACK',a))
                if count==19: decoded=msb(bits[9:17])
        latency=start[0]-f
        check(latency==(100 if proto==I else 10),('launch',a))
        if k not in ('SCL_TIMEOUT','ADDR_NACK'):
            check(decoded==v,('wire byte',a,v,decoded))
    return dict(id=row['id'],protocol=proto,case=k,wire_tx=decoded,wire_miso=reply,
                nack_bits=ack,dispatch_clocks=latency)

def audit(label,h,raw,folder):
    delta=first_delta((h.dir/'expected.txt').read_bytes(),raw)
    if delta:
        t,a,b=delta
        raise ValueError(f'{label} cycle {t}: expected record {a}, observed {b}')
    pins=Pins(raw)
    check(pins.cycles==h.cur,'short capture')
    rows=h.records
    starts,tx,rx=host(pins,h)
    decoded=[observe(pins,x) for x in rows]
    table(folder/'decoded.csv',decoded)
    good=[x for x in rows if x['case']=='OK']
    traffic=rows[:-1] if label=='Cx' else good
    pairs=Counter((x['previous'],x['protocol']) for x in traffic if x['previous'])
    crossings=[x for x in rows if x['rise']!='' and x['rise']+2<WRAP+5<=x['rise']+x['width']+2]
    if label in ('A',*LONG):
        check(len(pairs)==9 and sum(pairs.values())==len(traffic)-h.starts,'transition holes')
    if label=='A':
        check(h.loads==1 and len(starts)==2 and tx==rx==16,'A campaign')
        for s,t in zip(starts,[x['end'] for x in rows if x['case']=='FINISH']):
            v=pins.at(s)>>32
            check(all((pins.v[j]>>32)==v for j in range(bisect_right(pins.t,s),bisect_right(pins.t,t))), 'host not quiet')
    if label in LONG or label=='Bf':
        check(h.loads==len(starts)==1 and tx==rx==len(traffic),'stream count')
        check(sum(x['refill'] for x in traffic)==len(traffic)-8,'not a sustained stream')
        if label not in ('Bf','D','Cx'):
            for proto in PROTOCOLS:
                check({x['wire_tx'] for x in decoded if x['protocol']==proto}==set(range(256)),'TX coverage')
            check({x['wire_miso'] for x in decoded if x['protocol']==S}==set(range(256)),'MISO coverage')
    if label=='Cx':
        injected=Counter(x['case'] for x in traffic if x['case']!='OK')
        check(injected==Counter(ADDR_NACK=32,DATA_NACK=32,MISO_FLIP=32),'injection count')
        check(all(x['refill'] and y['case']=='OK' and y['start']==x['start']
                  for x,y in zip(rows,rows[1:]) if x['case'] not in ('FINISH','OK')),'stream recovery')
    if label=='D':
        check(len(good)==16384 and len(crossings)==1,'one continuous wrap required')
    recovery=[]
    if label=='C':
        modes={'ADDR_NACK','DATA_NACK','MISO_FLIP','BAD_WIDTH','PRESSURE',
               'SCL_TIMEOUT','SDA_BUSY','SELECT_MISSING','SELECT_HIGH','TX_EMPTY'}
        for x,y in zip(rows,rows[1:]):
            k=x['case']
            if k not in modes: continue
            hard=x['status'] in (4,9)
            check(y['case']=='OK' and y['load']==x['load']+int(hard)
                  and y['start']==x['start']+int(hard or k=='PRESSURE'),('recovery',x['id']))
            if k=='PRESSURE':
                check(x['rx_after']==8 and x['tx_after']==1 and y['tx']==241,'retry')
            if hard: check(x['rx_after']==1 and y['tx']==105,'stale byte')
            recovery.append(dict(id=x['id'],fault=k,source=x['protocol'],destination=y['protocol'],
                terminal=x['status'],pc=x['pc'],rx_retained=x['rx_after'],tx_left=x['tx_after'],
                reload=int(hard),restart=y['start']-x['start'],next_launch=y['launch']-x['end'],
                observed='silent_corruption' if k=='MISO_FLIP' else 'expected',next_transfer='PASS'))
        check(len(recovery)==36 and {(r['fault'],r['destination']) for r in recovery}==
              set(product(modes,PROTOCOLS)),'recovery cross')
        table(folder/'recovery.csv',recovery)
    result=dict(label=label,seed=SEEDS[label],cycles=pins.cycles,starts=len(starts),loads=h.loads,
        tx_pushes=tx,rx_readbacks=rx,clean=len(good),switches=sum(v for (x,y),v in pairs.items() if x!=y),
        pairs=len(pairs),recovery=len(recovery),wrap_id=crossings[0]['id'] if crossings else '',
        trace_sha256=digest(raw))
    return result

def check_mutant(key,h,raw):
    delta=first_delta((h.dir/'expected.txt').read_bytes(),raw)
    check(delta is not None,'undetected '+key)
    tick,a,b=delta
    x=next(r for r in h.records if r['rise']!='' and r['rise']<=tick<=r['end'])
    check((key=='RX_guard' and x['case']=='PRESSURE') or
        (key!='RX_guard' and x['protocol']=={'UART_stop':U,'SPI_high':S,'I2C_high':I,'selector':S}[key]),
        ('unexpected divergence',key,x['id']))
    return dict(mutation=key,case_id=x['id'],first_difference=tick,
                expected_record=a,observed_record=b,detected=1)

def check_job(folder,key):
    label=key.split('-')[0]
    with tempfile.TemporaryDirectory() as tmp:
        base=Path(tmp)
        model=plan(base,MUTANTS[label][0] if label in MUTANTS else label,image=image(label))
        raw=gzip.decompress((folder/'trace.txt.gz').read_bytes())
        if label in MUTANTS: return check_mutant(label,model,raw)
        check((folder/'transactions.csv').read_bytes()==(base/'transactions.csv').read_bytes(),key+' plan mismatch')
        return audit(label,model,raw,folder)

def read_csv(path):
    import csv
    with path.open(newline='') as f: return list(csv.DictReader(f))

def report(out,results,full,gates):
    labels=SHORT+(LONG if full else ())
    stats=[results[k+'-rtl'] for k in labels]
    table(out/'campaign.csv',stats)
    table(out/'mutations.csv',[results[k+'-negative'] for k in MUTANTS])
    recovery=read_csv(out/'C-rtl/recovery.csv')
    table(out/'recovery.csv',recovery)
    pairs=[]
    blocks={}
    for key in labels:
        rows=read_csv(out/(key+'-rtl')/'transactions.csv')
        blocks[key]=rows
        for prev,nxt in product(PROTOCOLS,repeat=2):
            hits=[r for r in rows if r['previous']==prev and r['protocol']==nxt and r['case']=='OK']
            pairs.append(dict(label=key,source=prev,destination=nxt,transactions=len(hits)))
    table(out/'transitions.csv',pairs)
    table(out/'dispatch.csv',[dict(protocol=name,starts=len(times),min_ticks=min(times),max_ticks=max(times))
        for name in PROTOCOLS
        for times in [[int(x['launch'])-int(x['rise'])-int(x['width'])
            for k in (('A','C',*LONG) if full else SHORT)
            for x in blocks[k] if x['protocol']==name and x['case']=='OK']]])
    lines=[f'{len(WORDS)}/128 words, 60 MHz nominal. {len(MUTANTS)} of {len(MUTANTS)} microcode mutations detected.',
           '11A   16 transfers in two host-quiet bursts. 1 load, 2 STARTs, all 9 ordered pairs.']
    if full:
        for s,o in zip(blocks['Bf'][:24],blocks['B0'][:24]):
            check(all(s[n]==o[n] for n in ('protocol','width','tx','miso','receipt','stretch','pulse')),
                  'Bf workload does not replay the B0 prefix')
        b=[s for s in stats if s['label'] in LONG[:4]]
        lines.append(f"11B   {sum(s['clean'] for s in b):,} transfers across four seeded runs. "
                     "Each covers every byte per protocol and all 256 SPI responses.")
    else: lines.append('11B   24-transfer stream sample only.')
    hard=sum(int(x['reload']) for x in recovery)
    soft=sum(1-int(x['restart']) for x in recovery)
    silent=sum(x['observed']=='silent_corruption' for x in recovery)
    check((hard,soft,silent)==(21,12,3),'recovery totals')
    lines+=['11C   36/36 next transfers correct. 12 continued, 3 restarted, 21 cleared and reloaded.',
            '      3 intentional SPI MISO corruptions reached RX silently. The external scoreboard saw them.']
    if full:
        lines.append('11C   Additional 1,536-request stream. 64 NACKs, 32 silent MISO flips, 96/96 following transfers correct.')
        d=results['D-rtl']
        wrap=blocks['D'][int(d['wrap_id'])]
        lines += [f"11D   {d['clean']:,} transfers, {d['switches']:,} protocol changes, "
                  f"{d['cycles']:,} sampled cycles. 1 load, 1 START.",
                  f"      Selector #{wrap['id']} spans timer wrap. {wrap['protocol']} byte 0x{int(wrap['tx']):02X} checked."]
    if gates:
        comparisons=[]
        for label in SHORT:
            rtl=results[label+'-rtl']
            gl=results[label+'-gl']
            check(rtl==gl,'metrics differ '+label)
            left,right=[out/(label+'-'+k) for k in ('rtl','gl')]
            for path in ('transactions.csv','decoded.csv'):
                check((left/path).read_bytes()==(right/path).read_bytes(),'row mismatch '+label)
            x,y=[gzip.decompress((d/'trace.txt.gz').read_bytes()) for d in (left,right)]
            check(x==y,'pin mismatch '+label)
            comparisons.append(dict(label=label,cycles=rtl['cycles'],port_differences=0,
                                    rtl_sha256=digest(x),gl_sha256=digest(y),sdf=False))
        table(out/'gate_comparison.csv',comparisons)
        lines.append(f"11E   {sum(r['cycles'] for r in comparisons):,} sampled cycles, zero port differences. "
                     "Functional gates, A + Bf + C. No SDF.")
    scope=('FULL RTL' if full else 'SHORT RTL')+(' + TARGETED GL' if gates else '')
    return ['Exp 11 '+scope+' PASS']+lines

def recheck(out,full,gates):
    keys=[k+'-rtl' for k in SHORT+(LONG if full else ())]
    keys += [k+'-negative' for k in MUTANTS]
    if gates: keys += [k+'-gl' for k in SHORT]
    results={k:check_job(out/k,k) for k in keys}
    return report(out,results,full,gates)
