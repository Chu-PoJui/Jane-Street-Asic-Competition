#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Exp 12. RTL pin contract, gate-level activity and OpenSTA power with nominal extracted RC."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import gzip
from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
from run_exp8 import FROZEN,BASE_DIGEST
from mix11 import ROOT,table,check
from work12 import Run,BATCHES,CASES,verify_io,expanded
from activity12 import extract
from power12 import checked_activity,run_sta,account,energy,FLOW_SHA,STA_SHA

SHARED=(*FROZEN,'tools/run_exp8.py','tools/mix11.py','tools/audit11.py','programs/mix11.asm')
NEW=('tools/run_exp12.py','tools/work12.py','tools/activity12.py','tools/power12.py',
     'tools/power12.tcl','tools/exp12.html','test/tb_power12.sv','test/exp12_checks.py','docs/exp12.md',
     '.github/workflows/exp12.yaml','tools/prepare12.py','tools/build_sta12.sh',
     'tools/exp12_ref/inputs.json','tools/exp12_ref/power.csv','tools/exp12_ref/activity.csv',
     'tools/exp12_ref/windows.csv','tools/exp12_ref/comparison.csv','tools/exp12_ref/baseline.csv')
def digest(path):
    return sha256(path.read_bytes()).hexdigest()

def run(cmd,cwd,log):
    with log.open('w') as f:
        rc=subprocess.run(list(map(str,cmd)),cwd=cwd,stdout=f,stderr=subprocess.STDOUT).returncode
    check(not rc,'Tool failed. See '+str(log))

def compile_sim(gate,out,inputs):
    exe=out/('gl_sim' if gate else 'rtl_sim')
    args=['iverilog','-g2012','-s','tb_power12','-o',exe]
    if gate:
        args+=['-DGL_TEST','-DFUNCTIONAL','-DSIM']
        args.extend(inputs/name for name in ['sg13cmos5l_io.v','sg13cmos5l_udp.v',
                    'sg13cmos5l_stdcell.v','gate_level_netlist.v'])
    else:
        args+=['-I'+str(ROOT/'src')]
        args.extend(ROOT/'src'/name for name in ['tt_um_pj_pinseq24.v','pinseq24.sv',
                                                'pinseq_host.sv','pinseq_fifo8.sv'])
    run([*args,ROOT/'test/tb_power12.sv'],out,exe.with_suffix('.log'))
    return exe

def simulations(plans,gate,inputs,out,jobs,keep):
    kind='gl' if gate else 'rtl'
    exe=compile_sim(gate,out,inputs)
    def one(h):
        dest=out/h.batch/kind
        dest.mkdir()
        shutil.copyfile(h.dir/'drive.txt',dest/'drive.txt')
        args=['vvp',exe,'+dump_from='+str(h.dump_from)]
        if gate: args.append('+activity')
        print('Running',kind,h.batch,h.cur,'cycles',flush=True)
        run(args,dest,dest/'run.log')
        raw=(dest/'trace.txt').read_bytes()
        verify_io(h,raw)
        (h.dir/(kind+'.txt.gz')).write_bytes(gzip.compress(raw,mtime=0))
        if gate:
            check(raw==gzip.decompress((h.dir/'rtl.txt.gz').read_bytes()),h.batch+' RTL/GL difference')
            extract(dest/'nets.vcd',h.windows,out/'activity')
            if not keep: (dest/'nets.vcd').unlink()
        for f in ['drive.txt','trace.txt']: (dest/f).unlink()
    with ThreadPoolExecutor(jobs) as pool: list(pool.map(one,plans))
    exe.unlink()

def contracts(plans,source,out,gate):
    windows={}
    for h in plans:
        rtl=gzip.decompress((source/h.batch/'rtl.txt.gz').read_bytes())
        hashes=verify_io(h,rtl)
        if gate:
            gl=gzip.decompress((source/h.batch/'gl.txt.gz').read_bytes())
            check(gl==rtl,'RTL/GL difference '+h.batch)
        for w in h.windows:
            key=w['name']
            windows[key]=dict(**w,port_sha256=hashes[key])
    check(tuple(windows)==CASES,'missing/out-of-order workloads')
    a,b=windows['SPI'],windows['SPI_expanded']
    check(a['words']==102 and b['words']==119 and a['cycles']==b['cycles']==1401 and
          a['port_sha256']==b['port_sha256'],'SPI equivalence control')
    check(windows['I2C_stretch']['cycles']-windows['I2C']['cycles']==8*120 and
          windows['SPI_gap']['cycles']-a['cycles']==7*128,'lost waiting time')
    check(windows['Mixed']['cycles']==windows['Grouped']['cycles'] and
          windows['Mixed']['port_sha256']!=windows['Grouped']['port_sha256'],'order control')
    def jobs_of(n):
        k=windows[n]['first_row']
        return [(r['protocol'],r['tx'],r['miso']) for r in plans[0].records[k:k+8]]
    check(sorted(jobs_of('Mixed'))==sorted(jobs_of('Grouped')),'unequal request multiset')
    for w in windows.values():
        if w['requests']:
            rec=next(h.records for h in plans if h.batch==w['batch'])
            i=w['first_row']
            check(w['requests']==8 and all(r['case']=='OK' for r in rec[i:i+8])
                  and rec[i+8]['case']=='FINISH' and rec[i+8]['end']+1==w['stop'],'burst boundary')
    table(out/'windows.csv',list(windows.values()))
    return windows

def controls(plans,out):
    # Checks intentionally damaged observations. Never mutate the design.
    h=plans[0]
    good=(h.dir/'expected.txt').read_bytes()
    verify_io(h,good)
    offset=good.find(b' ')+1
    def reject(fn):
        try: fn()
        except ValueError: return
        raise ValueError('negative control escaped detection')
    reject(lambda: verify_io(h,good[:offset]+b'0'+good[offset+1:]))
    reject(lambda: verify_io(h,good[:good.rfind(b'\n',0,-1)+1]))
    check(energy(2,1000000,8)==(2.0,0.25) and energy(1,1000,0)==(0.001,''),'energy units')
    (out/'controls.txt').write_text('Rejected changed pin and truncated trace. Energy units and zero-byte denominator checked.\n')

def render(out,lines,rows,pairs,baselines,windows,activity,source):
    data=dict(summary=lines,rows=rows,pairs=pairs,baselines=baselines,windows=windows,
              activity=activity,source=source,commit=FLOW_SHA,opensta=STA_SHA)
    page=(ROOT/'tools/exp12.html').read_text()
    check(page.count('__DATA12__')==1,'bad template')
    (out/'report.html').write_text(page.replace('__DATA12__',json.dumps(data,ensure_ascii=False).replace('</','<\\/')))

def experiment(a,mode,out):
    check(sha256(b''.join(n.encode()+b'\0'+(ROOT/n).read_bytes().replace(b'\r\n',b'\n')+b'\0'
                          for n in FROZEN)).hexdigest()==BASE_DIGEST,'base design changed')
    power=mode!='rtl'
    fresh=mode in ('rtl','all')
    inputs=ref=None
    if power:
        check(a.bundle and a.bundle.is_dir(),'Supply --bundle DIRECTORY with inputs and reference, or run the ZIP')
        inputs=a.bundle/'inputs'
        ref=a.bundle/'reference'
        lock=json.loads((a.bundle/'inputs.json').read_text())
        check(all(digest(inputs/n)==v for n,v in lock['physical'].items()),'changed PDK / GDS input')
        check(all(sha256((ROOT/n).read_bytes().replace(b'\r\n',b'\n')).hexdigest()==v
                  for n,v in lock['shared'].items()),'incompatible Exp 11 sources')
    plans=[]
    for name in BATCHES:
        folder=out/name
        folder.mkdir()
        h=Run(folder,name).suite()
        plans.append(h)
        (folder/'image.bin').write_bytes(b''.join(w.to_bytes(3,'little') for w in h.image))
    (out/'spi_expanded.asm').write_text(expanded())
    controls(plans,out)
    if fresh:
        versions=[]
        for tool in ['iverilog','vvp']:
            check(shutil.which(tool),'Missing '+tool)
            v=subprocess.check_output([tool,'-V'],stderr=subprocess.STDOUT,text=True).splitlines()[0]
            versions.append(v)
            if power: check('version 13.' in v,'Use matching Icarus 13 and vvp 13 for gate replay. Found '+v)
        (out/'versions.txt').write_text('\n'.join(versions)+'\n')
        simulations(plans,False,inputs,out,a.jobs,False)
        if power: simulations(plans,True,inputs,out,a.jobs,a.keep_vcd)
    source=out if fresh else ref
    windows=contracts(plans,source,out,power)
    cycles=sum(h.cur for h in plans)
    lines=[f'{cycles:,} port cycles across three simulations per design. 13 windows, 80 payload bytes.',
           '102 vs 119 words. Both SPI bursts have 1,401 identical port samples.']
    check(cycles==102289 and sum(w['requests'] for w in windows.values())==80,'campaign incomplete')
    if power:
        use_sta=mode=='power' or a.sta
        activity=checked_activity(source/'activity',windows,inputs,out,use_sta)
        for name in ('windows.csv','activity.csv'):
            check((out/name).read_bytes()==(ref/name).read_bytes(),name+' does not match the pinned reference')
        if use_sta:
            root=run_sta(a.sta or 'sta',inputs,out)
            label='Fresh OpenSTA. '+('Fresh Icarus RTL and GL.' if fresh else 'Archived gate activity.')
        else:
            root=ref/'sta'
            label='Archived OpenSTA. '+('Fresh Icarus RTL and GL activity matched.' if fresh else 'Archived RTL and GL.')
        rows,pairs,base=account(root,windows,activity,inputs,out)
        if not use_sta:
            for name in ('power.csv','baseline.csv','comparison.csv'):
                check((out/name).read_bytes()==(ref/name).read_bytes(),'inconsistent '+name)
        else:
            import csv
            with (ref/'power.csv').open() as f: expected=list(csv.DictReader(f))
            check(len(expected)==len(rows),'bad comparison count')
            errors=[]
            for x,y in zip(rows,expected):
                check(x['name']==y['name'] and x['pvt']==y['pvt'],'bad comparison order')
                errors.append(abs(x['total_mW']/float(y['total_mW'])-1)*100)
            lines.append(f'Maximum absolute total power change vs archived estimate {max(errors):.6f}%.')
            check(max(errors)<0.1,'fresh total power differs by >=0.1%. Check OpenSTA version and inputs.')
        lines.insert(0,'Exp 12 PASS  '+label)
        lines.extend(['RTL and GL agree. 23,613 DUT nets. 13 windows x 3 PVT = 39 estimates. Functional GL, no SDF.',
                      'TT estimates, mW and nJ per payload byte'])
        lines.extend(f"{r['name']:14s} {r['total_mW']:10.5f}   "+
            (f"{r['nJ_per_byte']:.4f}" if r['bytes'] else 'n/a') for r in rows if r['pvt']=='TT')
        render(out,lines,rows,pairs,base,windows,activity,label)
    else:
        lines.insert(0,'Exp 12 RTL PASS  Fresh simulation. Power and gate replay excluded.')
    return lines

def main():
    p=argparse.ArgumentParser(description=__doc__)
    g=p.add_mutually_exclusive_group()
    for n,msg in [('rtl','simulate all RTL port contracts'),('all','fresh RTL, gate replay and activity'),
                  ('verify','recheck archived results'),('power','fresh OpenSTA from archived activity')]:
        g.add_argument('--'+n,action='store_true',help=msg)
    p.add_argument('--sta',help='OpenSTA executable for --power or --all')
    p.add_argument('--out',type=Path,help='a new directory')
    p.add_argument('--bundle',type=Path,help='extracted ZIP root')
    p.add_argument('--jobs',type=int,choices=range(1,4),default=2)
    p.add_argument('--keep-vcd',action='store_true',help='retain the full gate dumps with --all')
    a=p.parse_args()
    mode=next((n for n in ('all','verify','power') if getattr(a,n)),'rtl')
    if a.sta and mode not in ('power','all'): p.error('--sta requires --power or --all')
    if a.keep_vcd and mode!='all': p.error('--keep-vcd requires --all')
    if a.bundle: a.bundle=a.bundle.resolve()
    if a.out:
        out=a.out.resolve()
        if out.exists(): p.error('Use a new --out directory. Existing results are preserved.')
        out.mkdir(parents=True)
    else:
        out=Path(tempfile.mkdtemp(prefix='exp12-',dir=Path.cwd()))
    print('Results',out,flush=True)
    status=out/'status.txt'
    status.write_text('INCOMPLETE\n')
    try:
        lines=experiment(a,mode,out)
    except Exception as ex:
        status.write_text('FAIL  '+str(ex)+'\n')
        raise
    status.write_text('\n'.join(lines)+'\n')
    print(*lines,sep='\n')
if __name__=='__main__': main()
