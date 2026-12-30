# SPDX-License-Identifier: Apache-2.0
"""Reconstruct wire activity and account for full-instance model energy."""
from pathlib import Path
import csv
import json
import math
import os
import re
import shutil
import subprocess
from activity12 import read_activity,saif,spef_caps,NETS
from work12 import CASES,check,table

PVT={'TT':('typ_1p20V_25C',1.20,25),'SS':('slow_1p08V_125C',1.08,125),
     'FF':('fast_1p32V_m40C',1.32,-40)}
TOP='tt_um_pj_pinseq24'
FLOW_SHA='dd78e8ef125324c71e43b0524c408afe04499458'
STA_SHA='80ffd6de1bec95ecd3b2db9fecfd841543eb8b07'
PDK_SHA='e73adb4045731ddec21634146d536380057f6a26'
PAIRS=(('SPI','SPI_expanded'),('SPI','SPI_gap'),('SPI_zero','SPI_toggle'),
       ('I2C','I2C_stretch'),('Mixed','Grouped'),('Halt','Wait'))

def checked_activity(folder,windows,inputs,out,emit=False):
    caps=spef_caps(inputs/'design.spef')
    if emit: (out/'saif').mkdir()
    rows={}
    for case in CASES:
        w=windows[case]
        d,h=read_activity(folder/(case+'.csv.gz'),w)
        check(d.keys()==caps.keys(),case+' unmatched VCD/SPEF names')
        if emit: saif(out/'saif'/(case+'.saif'),d,w)
        tc=sum(v[0] for v in d.values())
        clocks=[n for n in d if n=='clk' or n.startswith('clknet_')]
        check(len(clocks)>1 and all(d[n]==d['clk'] for n in clocks),'clock tree mismatch')
        clock_tc=sum(d[n][0] for n in clocks)
        rows[case]=dict(name=case,nets=len(d),cycles=w['cycles'],transitions=tc,
            active_nets=sum(v[0]>0 for v in d.values()),clk_named_nets=len(clocks),
            clk_named_transitions=clock_tc,other_tc_per_cycle=round((tc-clock_tc)/w['cycles'],6),
            wire_pf_events=round(math.fsum(caps[n]*v[0] for n,v in d.items()),7),activity_sha256=h)
    check(rows['SPI']['activity_sha256']!=rows['SPI_expanded']['activity_sha256'],'no schedule contrast')
    table(out/'activity.csv',list(rows.values()))
    return rows

def run_sta(exe,inputs,out):
    sta=shutil.which(str(exe))
    check(sta,'OpenSTA missing. Pass --sta /absolute/path/to/sta')
    sta=str(Path(sta).resolve())
    root=out/'sta'
    root.mkdir()
    version=subprocess.check_output([sta,'-version'],text=True,stderr=subprocess.STDOUT).strip()
    (root/'version.txt').write_text(version+'\n')
    print('Fresh OpenSTA',version,flush=True)
    for corner,(lib,_,_) in PVT.items():
        print('  Analyzing',corner,flush=True)
        dest=root/corner
        dest.mkdir()
        env=dict(os.environ,PINSEQ12_INPUT=str(inputs.resolve()),PINSEQ12_LIB=lib+'.lib',
                 PINSEQ12_WINDOWS=' '.join((*CASES,'repeat')))
        with (dest/'sta.log').open('w') as f:
            rc=subprocess.run([sta,'-no_init','-threads','1','-exit',str(Path(__file__).with_suffix('.tcl').resolve())],
                              env=env,cwd=dest,stdout=f,stderr=subprocess.STDOUT).returncode
        log=(dest/'sta.log').read_text()
        check(rc==0 and 'Completed all activity windows.' in log and 'Error:' not in log and 'Warning' not in log,
              'Check '+str(dest/'sta.log')+'  The pinned OpenSTA fork is recommended.')
    return root

def totals(rpt):
    rows={}
    for s in rpt.read_text().splitlines():
        parts=s.split()
        if parts and parts[0] in ('Sequential','Combinational','Clock','Macro','Pad','Total'):
            rows[parts[0]]=[float(v)*1e3 for v in parts[1:5]]
    check(len(rows)==6 and all(len(x)==4 and all(math.isfinite(v) and v>=0 for v in x)
                               for x in rows.values()),str(rpt)+' missing or invalid power')
    p=rows.pop('Total')
    check(p[3]>0 and abs(sum(p[:3])-p[3])<0.00002*p[3] and
          abs(sum(x[3] for x in rows.values())-p[3])<0.0001*p[3],'power subtotal '+str(rpt))
    return dict(internal_mW=p[0],switching_mW=p[1],leakage_mW=p[2],total_mW=p[3],
                sequential_mW=rows['Sequential'][3],logic_mW=rows['Combinational'][3],clock_mW=rows['Clock'][3])

def open_outputs(text):
    # These physical CTS dummy loads have inputs only in the netlist.
    pins={f'clkload{i}/'+('X' if i<7 else 'Y') for i in range(9)}
    check({l.strip() for l in text.splitlines() if '/' in l}==pins,'unexpected unannotated pin')

def annotation(rpt):
    txt=rpt.read_text()
    a=re.search(r'^saif\s+(\d+)',txt,re.M)
    missing=re.search(r'^unannotated\s+(\d+)',txt,re.M)
    check(a and int(a[1])==67060 and missing and int(missing[1])==9,'SAIF coverage '+str(rpt))
    open_outputs(txt)
    return int(a[1])

def energy(total_mw,duration_ps,count):
    nJ=total_mw*duration_ps/1_000_000
    return nJ,(nJ/count if count else '')

def account(sta,windows,activity,inputs,out):
    with (inputs/'metrics.csv').open() as f:
        flow=dict(csv.reader(f))
    check(json.loads((inputs/'commit_id.json').read_text())['commit']==FLOW_SHA,'wrong implementation')
    check(json.loads((inputs/'pdk.json').read_text())['PDK_VERSION']==PDK_SHA,'wrong PDK')
    check(' -period 16.6660 ' in (inputs/'design.sdc').read_text(),'clock changed')
    nl=(inputs/'gate_level_netlist.v').read_text()
    open_loads=re.findall(r' (sg13cmos5l_\w+) clkload(\d+) \(\.A\((clknet_\w+)\)\);',nl)
    check(len(open_loads)==9 and {int(i) for c,i,n in open_loads}==set(range(9)) and
          all(('buf_' if int(i)<7 else 'inv_') in c for c,i,n in open_loads),'unexpected dummy loads')
    rows=[]
    base=[]
    pairs=[]
    for corner,(name,voltage,temp) in PVT.items():
        dest=sta/corner
        old=totals(inputs/(name+'.power.rpt'))['total_mW']
        rc=(dest/'parasitics.rpt').read_text()
        open_outputs(rc)
        check('Found 9 unannotated drivers.' in rc and 'Found 0 partially unannotated drivers.' in rc,
              'parasitic annotation')
        check('Warning' not in (dest/'sta.log').read_text(),'power analysis warning')
        tag='__corner:nom_'+name
        for key in ('timing__setup_vio','timing__hold_vio','design__max_fanout_violation',
                    'design__max_slew_violation','design__max_cap_violation'):
            check(int(flow[key+'__count'+tag])==0,('Exp 11 signoff',key))
        base.append(dict(pvt=corner,voltage_V=voltage,temperature_C=temp,
                         signoff_setup_ns=float(flow['timing__setup__ws'+tag]),
                         signoff_hold_ns=float(flow['timing__hold__ws'+tag]),
                         libre_lane_mW=old))
        measurements={n:totals(dest/(n+'.rpt')) for n in (*CASES,'repeat')}
        check(measurements['SPI']==measurements['repeat'],'SPI replay changed after other windows')
        pins={annotation(dest/(n+'.annotation')) for n in measurements}
        check(len(pins)==1 and measurements['SPI']!=measurements['SPI_expanded'],'missing profile contrast')
        idle=measurements['Halt']['total_mW']
        by_name={}
        for n in CASES:
            w=windows[n]
            powers=measurements[n]
            mw=powers['total_mW']
            ps,count=w['duration_ps'],w['requests']
            total,each=energy(mw,ps,count)
            row=dict(name=n,pvt=corner,cycles=w['cycles'],duration_us=ps/1e6,
                     bytes=count,**{k:round(v,9) for k,v in powers.items()},
                     energy_nJ=round(total,8),nJ_per_byte=round(each,8) if count else '',
                     delta_vs_halt_nJ=round(energy(mw-idle,ps,0)[0],8),
                     vs_archived_flow_pct=round(100*(mw/old-1),6),saif_pins=next(iter(pins)),
                     wire_only_diagnostic_nJ=round(0.5*activity[n]['wire_pf_events']*voltage**2/1000,8))
            rows.append(row)
            by_name[n]=row
        for a,b in PAIRS:
            x,y=by_name[a],by_name[b]
            pairs.append(dict(pvt=corner,reference=a,variant=b,delta_cycles=y['cycles']-x['cycles'],
                delta_total_pct=round(100*(y['total_mW']/x['total_mW']-1),6),
                delta_nJ_per_byte=round(y['nJ_per_byte']-x['nJ_per_byte'],8) if x['bytes'] else '',
                delta_energy_pct=round(100*(y['energy_nJ']/x['energy_nJ']-1),6) if x['bytes'] else '',
                same_pins=int(windows[a]['port_sha256']==windows[b]['port_sha256'])))
    table(out/'power.csv',rows)
    table(out/'comparison.csv',pairs)
    table(out/'baseline.csv',base)
    return rows,pairs,base
