#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Build a compact --all --sta input folder from two pinned GitHub artifacts and IHP models."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import zipfile
from run_exp12 import digest
from power12 import PVT,PDK_SHA
from mix11 import check

def prepare(a):
    base=Path(__file__).resolve().parent/'exp12_ref'
    meta=json.loads((base/'inputs.json').read_text())
    out=a.out.resolve()
    inputs=out/'inputs'
    inputs.mkdir(parents=True)
    def checked(path,expected):
        check(digest(path)==expected,'changed file '+path.name)
    checked(a.logs,meta['artifacts']['GDS_logs']['sha256'])
    checked(a.submission,meta['artifacts']['tt_submission']['sha256'])
    top='tt_um_pj_pinseq24'
    with zipfile.ZipFile(a.logs) as g,zipfile.ZipFile(a.submission) as s:
        for key in ('commit_id.json','pdk.json'):
            (inputs/key).write_bytes(s.read('tt_submission/'+key))
        root='runs/wokwi/'
        d='58-openroad-stapostpnr/nom_'
        mapping={'design.spef':f'final/spef/nom/{top}.nom.spef',
                 'gate_level_netlist.v':f'final/nl/{top}.nl.v',
                 'metrics.csv':'final/metrics.csv','design.sdc':d+'typ_1p20V_25C/resolved.sdc'}
        for name,_,_ in PVT.values():
            mapping[name+'.power.rpt']=d+name+'/power.rpt'
        for key,src in mapping.items():
            (inputs/key).write_bytes(g.read(root+src))
        check(s.read(f'tt_submission/{top}.v')==(inputs/'gate_level_netlist.v').read_bytes(),'netlist mismatch')
    pdk=f'https://raw.githubusercontent.com/IHP-GmbH/IHP-Open-PDK/{PDK_SHA}/ihp-sg13cmos5l/libs.ref/sg13cmos5l_'
    for key,expected in meta['physical'].items():
        path=inputs/key
        if not path.exists():
            if a.models:
                shutil.copyfile(a.models/key,path)
            else:
                sub='stdcell/lib/sg13cmos5l_stdcell_' if key.endswith('.lib') else (
                    'io/verilog/' if key.endswith('_io.v') else 'stdcell/verilog/')
                subprocess.run(['curl','-fsSL','--retry','3','--proto','=https','--proto-redir','=https',
                                pdk+sub+key,'-o',str(path)],check=True)
        checked(path,expected)
    shutil.copyfile(base/'inputs.json',out/'inputs.json')
    (out/'reference').mkdir()
    for src in base.glob('*.csv'):
        (out/'reference'/src.name).write_bytes(src.read_bytes().replace(b'\r\n',b'\n'))
    print('Physical inputs match the archive. Ready for --all --sta.')

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    for key in ('logs','submission','out'):
        parser.add_argument('--'+key,type=Path,required=True)
    parser.add_argument('--models',type=Path,help='optional offline directory containing the six PDK files')
    prepare(parser.parse_args())
