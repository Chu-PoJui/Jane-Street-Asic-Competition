# SPDX-License-Identifier: Apache-2.0
"""External schedule and independent pin contract for Exp 11. No ISA interpreter."""
from pathlib import Path
from asm24 import assemble
import csv
import random

ROOT=Path(__file__).resolve().parents[1]
PROGRAM=ROOT/'programs/mix11.asm'
WORDS=assemble(PROGRAM.read_text(),extended=True)
def addresses(source):
    labels={}
    count=0
    for line in source.splitlines():
        line=line.partition('#')[0].strip()
        if ':' in line:
            name,line=line.split(':',1)
            labels[name]=count
        count+=int(bool(line.strip()))
    return labels
PC=addresses(PROGRAM.read_text())
U,S,I='UART','SPI','I2C'
PROTOCOLS=(U,S,I)
MIN={U:8,S:16,I:24}
IDLE=0x11
DRIVE=0x17
WRAP=1<<24
BUSY,DONE=0x40,0x20

def check(ok,what):
    if not ok: raise ValueError(what)

def table(path,rows):
    with path.open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator='\n')
        w.writeheader()
        w.writerows(rows)

class Plan:
    """The driver and monitor have separate output files. A tick denotes a rising edge.
    The timeline is flushed incrementally to bound memory during counter-wrap tests."""
    def __init__(self,folder,seed):
        self.dir=folder
        self.rng=random.Random(seed)
        self.events={}
        self.bound=0
        self.signals=dict(rst=0,ui=0,ack=0,reply=0,pad=0,oe=0,sel=0,miso=0,sda=1,scl=1)
        self.drive=(0,None)
        self.previous=None
        self.dr=(folder/'drive.txt').open('w')
        self.ex=(folder/'expected.txt').open('w')
        self.at(0,rst=0)
        self.at(5,rst=1)
        self.req=0
        self.cur=7
        self.loads=self.starts=self.commands=0
        self.records=[]
        self.last=''
        self.tx=[]
        self.rx=[]

    def at(self,t,**signals):
        check(t>=self.bound,('event before cursor',t,self.bound))
        self.events.setdefault(t,{}).update(signals)

    def flush(self):
        x=self.signals
        for t in sorted(self.events):
            x.update(self.events[t])
            peer=0x11 | (x['sel']<<7) | (x['scl']<<6) | (x['sda']<<5) | (x['miso']<<3)
            inputs=(x['rst']<<16)|(x['ui']<<8)|peer
            if self.drive[1]!=inputs:
                prev,word=self.drive
                if word is not None: self.dr.write(f'{t-prev} {word:05x}\n')
                self.drive=t,inputs
            oe,pad=x['oe'],x['pad']
            pins=(peer & ~oe)|(pad & oe)
            state=((2+x['rst'])<<40)|(x['ui']<<32)|((x['ack']*128+x['reply'])<<24)|(pins<<16)|(pad<<8)|oe
            if state!=self.previous:
                self.ex.write(f'{t} {state:011x}\n')
                self.previous=state
        if self.events: self.bound=max(self.events)+1
        self.events.clear()

    def finish(self):
        self.flush()
        check(self.cur>=self.bound and not self.tx and not self.rx,('unclean finish',self.cur,self.bound,self.tx,self.rx))
        last,word=self.drive
        self.dr.write(f'{self.cur-last} {word:05x}\n')
        self.ex.write(f'{self.cur} END\n')
        self.dr.close()
        self.ex.close()
        table(self.dir/'transactions.csv',self.records)

    def cmd(self,c,d=0,expect=0):
        t=self.cur
        payload=16*c+d
        self.at(t,ui=128*self.req+payload)
        self.req ^= 1
        self.at(t+1,ui=128*self.req+payload)
        self.at(t+3,ack=self.req,reply=expect)
        self.cur+=4
        self.commands+=1
        return t+3

    def load(self):
        t=self.cmd(5)
        self.at(t,pad=0,oe=0)
        self.tx.clear()
        self.rx.clear()
        self.cmd(7,3,1)
        for word in self.words:
            for n in range(6): self.cmd(1,(word>>(4*n))&15)
        self.loads+=1
        self.status=0
        self.last=''
        self.flush()

    def start(self):
        s=self.cmd(4,0,BUSY)
        self.starts+=1
        self.at(s+3,pad=IDLE,oe=DRIVE)
        self.status=BUSY
        self.arm=s+4
        self.cur=s+5
        self.last=''
        self.flush()

    def put(self,v):
        check(len(self.tx)<8, 'plan TX overflow')
        self.cmd(2,v&15,self.status)
        self.cmd(3,v>>4,self.status)
        self.cmd(7,1,1)
        self.tx.append(v)

    def get(self):
        v=self.rx.pop(0)
        self.cmd(7,2,1)
        self.cmd(6,13,v&15)
        self.cmd(6,14,v>>4)

    def levels(self):
        self.cmd(6,11,len(self.tx))
        self.cmd(6,12,len(self.rx))

    def inspect(self,pc,reject=False):
        self.cmd(6,1,PC[pc])
        self.levels()
        if reject: self.cmd(4,0,self.status|0x10)
        while self.rx: self.get()
        self.cmd(7,2,0)
        self.levels()
        self.cmd(0,0,self.status|(0x10 if reject else 0))
        self.cur+=2
        self.flush()

    def terminate(self,t,status):
        self.at(t,reply=status,oe=0)
        self.status=status
        self.cur=t+2

    def spi(self,f,val,miso):
        start=f+10
        self.at(start,pad=1)
        for j in range(8):
            rise=start+8+16*j
            data=1|(((val>>(7-j))&1)<<2)
            self.at(rise-3,pad=data)
            self.at(rise,pad=data|2)
            self.at(rise+8,pad=data)
            self.at(rise-5,miso=(miso>>(7-j))&1)
        self.at(start+133,pad=1)
        self.at(start+136,pad=IDLE,miso=0)
        return f+148

    def uart(self,f,val):
        for j,b in enumerate([0]+[(val>>k)&1 for k in range(8)]+[1]):
            self.at(f+10+60*j,pad=16|b)
        return f+612

    def i2c(self,f,val,kind,stretch,which):
        # Target holds SDA low 24 clocks into each ACK low phase through
        # 24 clocks after the next fall. A selected SCL release can be stretched.
        if kind=='SDA_BUSY':
            self.at(f+1,sda=0)
            self.at(f+266,sda=1)
            return f+265
        self.at(f+100,oe=DRIVE|32)
        tick=f+190
        sda=0
        bits=[int(b) for b in '10100000']+[None]
        if kind!='ADDR_NACK': bits+=[int(b) for b in f'{val:08b}']+[None]
        for index,b in enumerate(bits+[0],1):
            self.at(tick,oe=DRIVE|64|(32 if not sda else 0))
            sda=1 if b is None else b
            self.at(tick+20,oe=DRIVE|64|(32 if not sda else 0))
            self.at(tick+90,oe=DRIVE|(32 if not sda else 0))
            hold=stretch if index==which else 0
            if hold:
                self.at(tick+25,scl=0)
                self.at(tick+90+hold,scl=1)
                if hold>253: return tick+90+256
            if b is None and not (kind=='ADDR_NACK' or (index==18 and kind=='DATA_NACK')):
                self.at(tick+24,sda=0)
                self.at(tick+174+hold,sda=1)
            tick+=150+hold
        self.at(tick,oe=DRIVE)
        return tick+93

    def event(self,proto,width=None,kind='OK',*,reply=None,stretch=0,which=1,gap=0,
              replace=None,reads=0,offset=16):
        check(self.status==BUSY,'selector outside BUSY')
        r=max(self.cur,self.arm)+gap
        check(r+2<=self.arm+255,('too late',r,self.arm))
        if width is None: width=MIN[proto]+self.rng.randrange(8)
        f=r+width
        self.at(r,sel=1)
        self.at(f,sel=0)
        tx0,rx0=len(self.tx),len(self.rx)
        prev=self.last
        value=miso=receipt=launch=''
        pc=''
        end=None
        code=DONE
        if kind=='FINISH':
            pc,end='finish',f+4
        elif kind=='PRESSURE':
            check(rx0==8 and tx0,'need full RX and reserved TX')
            pc,end='pressure',f+5
        elif kind=='BAD_WIDTH':
            receipt,push=0xE0,f+10
        elif kind=='TX_EMPTY':
            check(not self.tx,'need empty TX')
            pc,end,code={U:'pull_u',S:'pull_s',I:'pull_i'}[proto],f+8,9
        elif kind=='SELECT_HIGH':
            pc,end,code='fall',r+258,4
        else:
            check(MIN[proto]<=width<MIN[proto]+8 and rx0<8,('dispatch',proto,width,rx0))
            value=self.tx.pop(0)
            launch=f+(100 if proto==I else 10)
            if proto==U:
                push=self.uart(f,value)
                receipt=0x55
            elif proto==S:
                miso=self.rng.randrange(256) if reply is None else reply
                receipt=miso^(8 if kind=='MISO_FLIP' else 0)
                push=self.spi(f,value,receipt)
            else:
                push=self.i2c(f,value,kind,stretch,which)
                if kind in ('SCL_TIMEOUT','SDA_BUSY'):
                    code,end=4,push
                    pc='scl_first' if kind=='SCL_TIMEOUT' else 'sda_idle'
                    if kind=='SDA_BUSY': launch=''
                else:
                    receipt={'ADDR_NACK':0xA1,'DATA_NACK':0xA2}.get(kind,0xA0)
        if end is not None:
            self.terminate(end,code)
            self.cur=max(self.cur,f+2)
        else:
            if replace is not None or reads:
                self.cur=f+offset
                check(offset>=10,'service before active transaction')
                if replace is not None: self.put(replace)
                for _ in range(reads): self.get()
                self.cmd(0,0,BUSY)
                check(self.cur<push,('concurrent service too late',proto,self.cur,push))
            self.rx.append(receipt)
            self.arm=push+2
            self.cur=self.arm
            end=push
        if launch!='': self.last=proto
        self.log(proto,prev,kind,r,width,value,miso,receipt,launch,end,tx0,rx0,stretch,which,pc,reads,replace)
        self.flush()

    def log(self,proto,prev,kind,r,width,value,miso,receipt,launch,end,tx0,rx0,stretch,which,pc,reads,replace):
        self.records.append(dict(id=len(self.records),load=self.loads,start=self.starts,
            previous=prev,protocol=proto,case=kind,rise=r,width=width,tx=value,miso=miso,
            receipt=receipt,launch=launch,end=end,tx_before=tx0,rx_before=rx0,
            tx_after=len(self.tx),rx_after=len(self.rx),stretch=stretch,
            pulse=which if stretch else '',pc=PC[pc] if pc else '',status=self.status,
            concurrent_reads=reads,refill=int(replace is not None)))

    def silence(self):
        deadline=self.arm+255
        self.terminate(deadline,4)
        self.log('CTRL',self.last,'SELECT_MISSING','','','','','','',deadline,
                 len(self.tx),len(self.rx),0,0,'arm',0,None)
        self.flush()

    def stop(self):
        self.event('CTRL',32,'FINISH')
        self.inspect('finish')

def directed(h):
    h.load()
    for k,order in enumerate(((U,U,S,S,I,I,U,I),(I,S,U,S,I,U,S,U))):
        for x in (0,255,0x55,0xaa,0x81,0x18,0x80,1): h.put(x)
        h.start()
        for j,proto in enumerate(order):
            hold=253 if proto==I and k==1 and j==0 else 0
            h.event(proto,MIN[proto]+7*k,stretch=hold)
        h.stop()

def recover(h):
    h.load()
    # Each injected condition is followed by one clean test per destination.
    for other in PROTOCOLS:
        for kind in ('ADDR_NACK','DATA_NACK','MISO_FLIP','BAD_WIDTH'):
            if kind!='BAD_WIDTH': h.put(0x95)
            h.put(0x6a)
            h.start()
            if kind=='BAD_WIDTH': h.event('CTRL',7,kind)
            elif kind=='MISO_FLIP': h.event(S,21,kind,reply=0xA5)
            else: h.event(I,29,kind,stretch=11,which=9)
            h.event(other)
            h.stop()
        # Fill RX and queue one more TX while the bus is active.
        for n in range(8): h.put(0x30+n)
        h.start()
        for n in range(8): h.event(S,16,reply=n*17,replace=0xF1 if not n else None)
        h.event(other,MIN[other],'PRESSURE')
        h.inspect('pressure')
        h.start()
        h.event(other,MIN[other])
        h.stop()
        # Terminal faults leave a known committed byte. Observe the fault,
        # reject a new START, drain, then reload the identical image.
        cases=[('SCL_TIMEOUT',I),('TX_EMPTY',U)]
        cases += [('SDA_BUSY',I),('SELECT_HIGH','CTRL'),('SELECT_MISSING','CTRL'),
                      ('TX_EMPTY',S),('TX_EMPTY',I)]
        for kind,proto in cases:
            h.put(0x96)
            if kind!='TX_EMPTY':
                h.put(0xFF)
                h.put(0x00)
            h.start()
            h.event(S,17,reply=0xED)
            if kind=='SELECT_MISSING': h.silence()
            elif kind=='SELECT_HIGH': h.event('CTRL',260,kind)
            else: h.event(proto,MIN[proto],kind,stretch=254 if kind=='SCL_TIMEOUT' else 0)
            fault_pc=h.records[-1]['pc']
            h.inspect(next(n for n,p in PC.items() if p==fault_pc),reject=True)
            h.load()
            h.put(0x69)
            h.start()
            h.event(other)
            h.stop()

def stream(h,size,soak=False,inject=False):
    rng=h.rng
    # B covers every outgoing byte for each bus and every incoming SPI byte.
    rows=[]
    if not (soak or inject):
        responses=list(range(256))
        rng.shuffle(responses)
        for p in PROTOCOLS:
            for x in range(256):
                rows.append((p,x,responses[x] if p==S else None))
        rng.shuffle(rows)
        rows=rows[:size]
    else:
        for i in range(size):
            rows.append((rng.choice(PROTOCOLS),rng.randrange(256),None))
    h.load()
    for _,v,_ in rows[:8]: h.put(v)
    h.start()
    wrap=False
    for j,(p,x,reply) in enumerate(rows):
        check(x==h.tx[0],'TX bookkeeping')
        refill=rows[j+8][1] if j+8<len(rows) else None
        reads=min(len(h.rx),rng.choice((0,0,1,1,2,3)))
        if len(h.rx)>=7: reads=max(1,reads)
        kind='OK'
        if inject and j%16==3:
            kind=('ADDR_NACK','DATA_NACK','MISO_FLIP')[(j//16)%3]
            p=S if kind=='MISO_FLIP' else I
        width=MIN[p]+rng.randrange(8)
        hold=rng.choice([0,0,0,1,4,17,63,127,252,253]) if p==I else 0
        gap=rng.randrange(0,12)
        # Force the next raw selector high across the 24-bit counter wrap.
        # Edge 5 is the first non-reset tick. Capture occurs two ticks later.
        if soak and not wrap and h.arm>=WRAP+5-245:
            check(h.arm<=WRAP-2, ('wrap alignment',h.arm))
            gap=WRAP-2-h.arm
            wrap=True
        if soak and not wrap:
            # Bridge the last 3,600 clocks before wrap with short SPI requests.
            if WRAP-3600<h.arm<WRAP:
                p,width,hold,gap=S,16,0,0
        h.event(p,width,kind,reply=reply,stretch=hold,which=rng.randint(1,10 if kind=='ADDR_NACK' else 19),gap=gap,
                replace=refill,reads=reads,offset=rng.randrange(12,74))
    h.stop()
    if soak: check(wrap,'soak did not reach wrap')

def plan(folder,label,seed=None,image=WORDS):
    seed=SEEDS[label] if seed is None else seed
    h=Plan(folder,seed)
    h.words=image
    if label=='A': directed(h)
    elif label=='C': recover(h)
    elif label=='Cx': stream(h,1536,inject=True)
    elif label=='D': stream(h,16384,True)
    else: stream(h,24 if label=='Bf' else 768)
    h.finish()
    return h

SEEDS={'A':1101,'B0':1102,'B1':1103,'B2':1104,'B3':1105,'C':1106,'D':1107,'Cx':1108,'Bf':1102}
