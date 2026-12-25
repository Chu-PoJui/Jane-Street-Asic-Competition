# SPDX-License-Identifier: Apache-2.0
"""Run Exp 11 on unchanged PinSeq24 RTL or a supplied functional netlist."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import gzip
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from run_exp8 import FROZEN,BASE_DIGEST
from mix11 import ROOT,WORDS,SEEDS,check,plan
from audit11 import MUTANTS,LONG,SHORT,image,digest,audit,check_mutant,report

SHARED=(*FROZEN,'tools/run_exp8.py')
NEW=('programs/mix11.asm','test/tb_mix11.sv','tools/mix11.py','tools/run_exp11.py',
     'tools/audit11.py','tools/view11.py','tools/exp11.html')
NETLIST='test/gate_level_netlist.v'
PDK='ihp-sg13cmos5l'

def frozen(root):
    return digest(b''.join(n.encode()+b'\0'+(root/n).read_bytes().replace(b'\r\n',b'\n')+b'\0' for n in FROZEN))

def models(pdk):
    lib=pdk/PDK/'libs.ref'
    return [lib/('sg13cmos5l_'+('io' if n=='io' else 'stdcell'))/'verilog'/('sg13cmos5l_'+n+'.v')
            for n in ('io','udp','stdcell')]+[ROOT/NETLIST]

def run_cmd(cmd,cwd,log):
    with log.open('w') as stream:
        proc=subprocess.run(cmd,cwd=cwd,stdout=stream,stderr=subprocess.STDOUT)
    check(proc.returncode==0,'Simulation tool failed. Inspect '+str(log))

def compile_sim(out,kind,exe,libs):
    cmd=['iverilog','-g2012','-s','tb_mix11','-o',str(exe)]
    if kind=='gl':
        cmd+=['-DGL_TEST','-DFUNCTIONAL','-DSIM',*map(str,libs)]
    else:
        cmd+=['-I'+str(ROOT/'src')]+[str(ROOT/'src'/f)
              for f in ['tt_um_pj_pinseq24.v','pinseq24.sv','pinseq_host.sv','pinseq_fifo8.sv']]
    cmd.append(str(ROOT/'test/tb_mix11.sv'))
    run_cmd(cmd,out,out/('compile-'+kind+'.log'))

def execute(out,key,binary,waves):
    print('Running',key,flush=True)
    dest=out/key
    dest.mkdir()
    label,kind=key.split('-')
    case=MUTANTS[label][0] if kind=='negative' else label
    h=plan(dest,case,image=image(label))
    cmd=['vvp',str(binary)]
    if waves and case in SHORT and kind!='negative': cmd+=['-fst','+waves']
    run_cmd(cmd,dest,dest/'run.log')
    raw=(dest/'trace.txt').read_bytes()
    (dest/'trace.txt.gz').write_bytes(gzip.compress(raw,compresslevel=5,mtime=0))
    if kind=='negative':
        result=check_mutant(label,h,raw)
    else:
        result=audit(label,h,raw,dest)
    for n in ('trace.txt','drive.txt','expected.txt'): (dest/n).unlink()
    if kind=='negative': (dest/'transactions.csv').unlink()
    print('Checked',key,flush=True)
    return result

def inputs():
    return {n:digest((ROOT/n).read_bytes().replace(b'\r\n',b'\n')) for n in SHARED+NEW}

def run(a,out):
    status=out/'status.txt'
    status.write_text('INCOMPLETE\n')
    check(frozen(ROOT)==BASE_DIGEST,'Hardware, constraints or base tool files differ from the frozen baseline')
    full=a.rtl or a.all
    gl=a.replay or a.all
    meta=dict(python=sys.version.split()[0],clock_ps=16666,seeds=SEEDS,words=len(WORDS),sdf=False,
              source_sha256=inputs(),baseline=BASE_DIGEST,full=full,gates=gl)
    for tool in ('iverilog','vvp'):
        check(shutil.which(tool),'Missing '+tool)
        version=subprocess.run([tool,'-V'],text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
        meta[tool]=version.stdout.splitlines()[0]
        if gl: check('version 12.' not in meta[tool],'Use Icarus 13 for both iverilog and vvp with the IHP models.')
    libs=[]
    if gl:
        check('PDK_ROOT' in os.environ,'Use the bundled ZIP for 11E or supply the IHP PDK and netlist.')
        libs=models(Path(os.environ['PDK_ROOT']).resolve())
        meta['gate_inputs']={f.name:digest(f.read_bytes()) for f in libs}
    (out/'manifest.json').write_text(json.dumps(meta,indent=2)+'\n')
    (out/'mix11.bin').write_bytes(b''.join(w.to_bytes(3,'little') for w in WORDS))
    tasks=(['D-rtl'] if full else [])+(['C-gl','Bf-gl','A-gl'] if gl else [])
    tasks+=[l+'-rtl' for l in SHORT+(LONG[:-1] if full else ())]
    tasks+=[l+'-negative' for l in MUTANTS]
    with tempfile.TemporaryDirectory(prefix='pinseq11_') as td:
        base=Path(td)
        compile_sim(out,'rtl',base/'rtl',libs)
        if gl: compile_sim(out,'gl',base/'gl',libs)
        with ThreadPoolExecutor(max_workers=a.jobs) as pool:
            runs={k:pool.submit(execute,out,k,base/('gl' if k.endswith('-gl') else 'rtl'),a.waves) for k in tasks}
            results={k:v.result() for k,v in runs.items()}
    lines=report(out,results,full,gl)
    from view11 import render
    render(out,lines,full,gl)
    check(inputs()==meta['source_sha256'],'source changed during simulation')
    status.write_text('\n'.join(lines)+'\n')
    print(*lines,out,sep='\n')

def main():
    p=argparse.ArgumentParser(description=__doc__)
    mode=p.add_mutually_exclusive_group(required=True)
    for x,y in [('quick','A, B sample and C'),('replay','short RTL + gates'),('rtl','full RTL'),
                ('all','full RTL and 11E replay')]:
        mode.add_argument('--'+x,action='store_true',help=y)
    p.add_argument('--jobs',type=int,choices=range(1,10),default=3)
    p.add_argument('--out',type=Path,help='new result directory')
    p.add_argument('--waves',action='store_true',help='FSTs for A, Bf and C')
    a=p.parse_args()
    if a.out:
        out=a.out.resolve()
        if out.exists(): p.error('Choose a new --out directory')
        out.mkdir(parents=True)
    else:
        temp=ROOT/'test/sim_build'
        temp.mkdir(parents=True,exist_ok=True)
        out=Path(tempfile.mkdtemp(dir=temp,prefix='exp11_'))
    print('Results',out,flush=True)
    run(a,out)

if __name__=='__main__':
    try: main()
    except (ValueError,OSError) as e: sys.exit('FAIL  '+str(e))
