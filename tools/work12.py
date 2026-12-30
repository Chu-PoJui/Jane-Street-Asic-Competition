# SPDX-License-Identifier: Apache-2.0
"""Fixed matched workloads for a burst-level comparison on the Exp 11 image."""
from pathlib import Path
from hashlib import sha256
from mix11 import Plan, PROGRAM, WORDS, U, S, I, MIN, check, table, assemble

CLOCK_PS=16666
BATCHES=('serial','bus','alternate')
CASES=('SPI','Halt','Wait','Reload','UART','SPI_zero','SPI_toggle','SPI_gap','Mixed','Grouped',
       'I2C','I2C_stretch','SPI_expanded')
PAYLOAD=(0x00,0xff,0x55,0xaa,0x81,0x18,0xc3,0x3c)
MISO=(0xa6,0x42,0x55,0xaa,0x00,0xff,0x96,0x69)

def expanded():
    """Move dwell clocks into individual delays only in the SPI body."""
    body=[]
    spi=False
    for raw in PROGRAM.read_text().splitlines():
        op=raw.partition('#')[0].strip()
        if op=='spi:': spi=True
        if op=='i2c:': spi=False
        if spi and op.split()[:1] in (['PIN'],['SHIN'],['SHOUT']):
            prefix,n=op.rsplit(' ',1)
            body.append('    '+prefix+' 1')
            body.extend(['    DELAY 1']*(int(n)-1))
        else:
            body.append(raw)
    return '\n'.join(body)+'\n'

class Run(Plan):
    def __init__(self,folder,batch):
        super().__init__(folder,1201)
        self.windows=[]
        self.batch=batch
        src=expanded() if batch=='alternate' else PROGRAM.read_text()
        self.image=assemble(src,extended=True)
        self.words=self.image+[0]*(128-len(self.image))
        # The chip clears validity, not each storage bit. Populate all 128
        # words and exercise each TX/RX slot before opening a VCD.
        self.load()
        self.burst(None,[(S,0,0)]*8)
        self.dump_from=self.cur
        self.at(self.cur,rst=1)
        self.cur+=4

    def mark(self,name,start,end,payloads,start_id):
        check(start>=self.dump_from+1 and end>start, 'capture bounds')
        self.windows.append(dict(name=name,batch=self.batch,start=start,stop=end,
            cycles=end-start,requests=payloads,words=len(self.image),first_row=start_id,
            duration_ps=(end-start)*CLOCK_PS))

    def burst(self,name,items,gap=0,hold=0):
        for _,x,_ in items:
            self.put(x)
        self.start()
        start=self.cur-4  # first full clock after START ACK
        row=len(self.records)
        for j,(p,x,y) in enumerate(items):
            check(self.tx[0]==x, 'stale TX')
            self.event(p,MIN[p]+4,reply=y,stretch=hold,which=5,gap=gap if j else 0)
        self.stop()
        if name:
            self.mark(name,start,self.records[-1]['end']+1,len(items),row)

    def suite(self):
        spi=[(S,x,y) for x,y in zip(PAYLOAD,MISO)]
        if self.batch=='alternate':
            self.burst('SPI_expanded',spi)
        elif self.batch=='serial':
            self.burst('SPI',spi)
            self.mark('Halt',self.cur,self.cur+1024,0,-1)
            self.cur+=1028
            self.start()
            self.mark('Wait',self.cur,self.cur+192,0,-1)
            self.cur+=192
            self.stop()
            # Reprogram the ordinary 102-word image after initial RAM priming.
            self.words=WORDS
            at=self.cur
            self.load()
            self.mark('Reload',at,self.cur,0,-1)
            self.burst('UART',[(U,x,0) for x in PAYLOAD])
            self.burst('SPI_zero',[(S,0,0)]*8)
            self.burst('SPI_toggle',[(S,0xaa,0xaa)]*8)
            self.burst('SPI_gap',spi,gap=128)
            mixed=[(p,x,y) for p,x,y in zip((U,S,I,U,S,I,U,S),PAYLOAD,MISO)]
            self.burst('Mixed',mixed)
            self.burst('Grouped',sorted(mixed,key=lambda z:(U,S,I).index(z[0])))
        elif self.batch=='bus':
            bus=[(I,x,0) for x in PAYLOAD]
            self.burst('I2C',bus)
            self.burst('I2C_stretch',bus,hold=120)
        else: raise ValueError(self.batch)
        self.finish()
        table(self.dir/'windows.csv',self.windows)
        return self

def window_hash(p,w):
    a,b=w['start'],w['stop']
    # Complete top-level drive, reply and GPIO trace, time referred to START.
    return sha256(repr(p.window(a,b-1)).encode()).hexdigest()

def verify_io(h,raw):
    from audit11 import first_delta,Pins,observe
    delta=first_delta((h.dir/'expected.txt').read_bytes(),raw)
    check(not delta,('external pin mismatch',h.batch,delta))
    p=Pins(raw)
    check(p.cycles==h.cur,'capture truncated')
    for r in h.records: observe(p,r)
    return {w['name']:window_hash(p,w) for w in h.windows}
