# SPDX-License-Identifier: Apache-2.0
"""Read Icarus depth-one DUT dumps. Store exact integer activity, not sampled probabilities."""
import gzip
from hashlib import sha256
import re
from work12 import CLOCK_PS,check

PORTS={'clk','rst_n','ena'}|{f'{p}[{i}]' for p in
        ('ui_in','uio_in','uo_out','uio_out','uio_oe') for i in range(8)}
NETS=23613

def net_names(f):
    codes={}
    names=[]
    scopes=[]
    scale=b''
    for line in f:
        parts=line.split()
        if not parts: continue
        if parts[0]==b'$timescale':
            scale=b''.join(parts[1:] or next(f).split()).removesuffix(b'$end')
        if parts[0]==b'$scope': scopes.append(parts[2])
        if parts[0]==b'$upscope': scopes.pop()
        if parts[0]==b'$enddefinitions': break
        if parts[0]!=b'$var': continue
        check(scopes==[b'tb_power12',b'dut'],('wrong scope',scopes))
        _,kind,width,key,name,*other=parts
        check(kind==b'wire' and key not in codes and width in (b'1',b'8'),line)
        name=name.decode().lstrip('\\')
        codes[key]=len(names)
        if width==b'8':
            check(other[0]==b'[7:0]',line)
            names.extend(f'{name}[{i}]' for i in range(7,-1,-1))
        else: names.append(name)
    check(scale==b'1ps' and len(names)==len(set(names))==NETS and PORTS<=set(names),
          ('VCD names / timescale',len(names),scale))
    return codes,names

def validate(d,w):
    ps=w['duration_ps']
    check(len(d)==NETS and PORTS<=d.keys() and d['clk']==(2*w['cycles'],ps//2) and
          d['rst_n']==d['ena']==(0,ps) and ps==CLOCK_PS*w['cycles'],('clock/reset',w['name']))
    check(all(0<=tc and 0<=t1<=ps and (tc or t1 in (0,ps)) for tc,t1 in d.values()),'activity bounds')

def serialize(d):
    return ''.join(f'{k},{v[0]},{v[1]}\n' for k,v in sorted(d.items())).encode('ascii')

def read_activity(path,w):
    raw=gzip.decompress(path.read_bytes())
    d={}
    for s in raw.decode('ascii').splitlines():
        name,tc,t1=s.split(',')
        d[name]=(int(tc),int(t1))
    validate(d,w)
    check(raw==serialize(d),'noncanonical or repeated activity row')
    return d,sha256(raw).hexdigest()

def extract(vcd,windows,dest):
    """Use [start*T-1,stop*T-1) ps, one falling edge and one rising edge per clock.
    Incremental integrals include the state already present at each boundary.
    Only measured changes count. The initial VCD snapshot contributes zero toggles.
    """
    dest.mkdir(exist_ok=True)
    with vcd.open('rb') as f:
        codes,names=net_names(f)
        # high[i] is time high through the last transition, minus the start
        # of the open high interval if the current state is one.
        high=[0]*NETS
        state=[-1]*NETS
        tc=[0]*NETS
        boundaries=iter((w,k,w[k]*CLOCK_PS-1) for w in windows for k in ('start','stop'))
        w,edge,t=next(boundaries)
        now=-1
        for line in f:
            kind=line[0]
            if kind==35:   # #
                stamp=int(line[1:])
                check(stamp>=now,'time reversal')
                while stamp>=t:
                    check(now>=0 and -1 not in state,'missing initial values')
                    integral=[v+t*b for v,b in zip(high,state)]
                    if edge=='start':
                        before=tc.copy()
                        area=integral
                    else:
                        d={n:(tc[i]-before[i],integral[i]-area[i]) for i,n in enumerate(names)}
                        validate(d,w)
                        (dest/(w['name']+'.csv.gz')).write_bytes(gzip.compress(serialize(d),6,mtime=0))
                    nxt=next(boundaries,None)
                    if nxt is None: return
                    w,edge,t=nxt
                now=stamp
            elif kind==48 or kind==49:
                i=codes[line[1:-1]]
                b=kind-48
                old=state[i]
                if b!=old:
                    tc[i]+=old!=-1
                    high[i]+= -now if b else (now if old==1 else 0)
                    state[i]=b
            elif kind==98: # vector in descending [7:0] order
                word,key=line[1:].split()
                start=codes[key]
                check(0<len(word)<=8 and set(word)<=set(b'01'),'unknown vector')
                for i,c in enumerate(word.zfill(8),start):
                    old=state[i]
                    b=c-48
                    if b!=old:
                        tc[i]+=old!=-1
                        high[i]+= -now if b else (now if old==1 else 0)
                        state[i]=b
            elif kind!=36:
                raise ValueError(('unknown or unsupported VCD value',line,now))
        raise ValueError(('truncated activity',now,t))

def spef_caps(file):
    """Independent wire-only diagnostic, explicitly excluded from the OpenSTA sum."""
    by_id={}
    caps={}
    unit=False
    with file.open() as stream:
        for s in stream:
            if s.startswith('*C_UNIT'): unit=s.split()==['*C_UNIT','1','PF']
            elif s.startswith('*D_NET '):
                _,i,c=s.split()
                caps[by_id[i]]=float(c)
            elif not caps and s[0]=='*' and s[1:2].isdigit():
                i,n=s.split()
                by_id[i]=n.replace('\\','')
    check(unit and len(caps)==NETS,('bad SPEF',len(caps)))
    return caps

def saif(path,d,w):
    validate(d,w)
    ps=w['duration_ps']
    with path.open('w',encoding='ascii',newline='\n') as f:
        f.write('(SAIFILE (SAIFVERSION "2.0") (DIRECTION "backward") (DESIGN "tt_um_pj_pinseq24")\n')
        f.write(f'(DIVIDER /) (TIMESCALE 1 ps) (DURATION {ps})\n(INSTANCE dut (NET\n')
        for n,(tc,t1) in sorted(d.items()):
            check(re.fullmatch(r'[A-Za-z_][A-Za-z0-9_.$\[\]]*',n),n)
            f.write(f'({n} (T0 {ps-t1}) (T1 {t1}) (TX 0) (TC {tc}))\n')
        f.write(')))\n')
