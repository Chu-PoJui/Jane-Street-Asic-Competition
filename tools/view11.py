# SPDX-License-Identifier: Apache-2.0
"""Bundle selected, measured RLE trace windows for a self-contained offline reader."""
from pathlib import Path
import json
import gzip
from audit11 import read_csv,Pins,SHORT,WRAP

def render(root,lines,full,gl):
    data=dict(title=lines[0],lines=lines,full=full,gl=gl,groups={})
    for key in ['campaign','transitions','dispatch','recovery','mutations']+(['gate_comparison'] if gl else []):
        data[key]=read_csv(root/(key+'.csv'))
    for key in SHORT+(('Cx','D') if full else ()):
        folder=root/(key+'-rtl')
        capture=Pins(gzip.decompress((folder/'trace.txt.gz').read_bytes()))
        rows=read_csv(folder/'transactions.csv')
        decoded=read_csv(folder/'decoded.csv')
        ids=set()
        if key=='D':
            wrap=int(next(x['wrap_id'] for x in data['campaign'] if x['label']=='D'))
            ids.update([0,wrap-1,wrap,wrap+1,len(rows)-2])
            pairs=set()
            for i,x in enumerate(rows):
                pair=x['previous'],x['protocol']
                if x['previous'] and x['case']=='OK' and pair not in pairs:
                    ids.add(i)
                    pairs.add(pair)
        elif key=='Cx':
            for i,x in enumerate(rows):
                if x['case'] not in ('OK','FINISH'): ids.update((i,i+1))
        else: ids.update(range(len(rows)))
        windows=[]
        for i in sorted(ids):
            x=rows[i]
            a=int(x['rise']) if x['rise'] else int(x['end'])-255
            start=max(0,a-18)
            end=min(capture.cycles-1,int(x['end'])+16)
            windows.append(dict(**x,decoded=decoded[i],left=start,right=end,points=capture.window(start,end),
                                wrap=(WRAP+5 if start<=WRAP+5<=end else None)))
        data['groups'][key]=windows
    html=Path(__file__).with_name('exp11.html').read_text(encoding='utf-8')
    info=json.dumps(data,ensure_ascii=False,separators=(',',':')).replace('<','\\u003c')
    (root/'report.html').write_text(html.replace('__MIX_DATA__',info),encoding='utf-8')
