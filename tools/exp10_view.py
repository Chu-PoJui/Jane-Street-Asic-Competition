# SPDX-License-Identifier: Apache-2.0
"""Create an offline viewer from a completed --all evidence directory."""
from pathlib import Path
import argparse
import json
from audit10 import B,C,load,read,compare,summarize,need


def render(root, dest, preview=False):
    training={}
    for n in C:
        full=root/(n+"-full")
        frames,pins,idx=load(full)
        for rr in read(full/"training.csv"):
            tag=rr["tag"]
            if not tag.startswith(("nominal","edge")):
                continue
            a,b=idx[tag+".sync"],idx[tag+".0"]
            seq=pins[7*a+4:7*b:7]
            need(pins[7*a+5:7*b:7]==b"\x70"*(b-a), "unexpected activity during training")
            edges=[t for t,v in enumerate(seq) if (v&1)!=((seq[t-1]&1) if t else 1)]
            need(len(edges)==10 and edges[0]==0 and edges[-1]==int(rr["span"]),"sync edge count")
            # Recover the selected period from two physical SCK edges of the next transfer.
            sck=pins[7*b+5:7*(b+205):7]
            rises=[j for j in range(39,len(sck)) if sck[j]&8 and not sck[j-1]&8]
            w=rises[1]-rises[0]
            need(w==int(rr["period"]),"observed training period")
            training[edges[-1]]=dict(edges=edges,total=b-a,w=w)
    need(sorted(training)==list(range(500,581)),"training plot coverage")
    heat={}
    traces={}
    for n in B:
        rows=read(root/(n+"-full")/"frames.csv")
        grid=[[0]*13 for _ in range(6)]
        for r in rows:
            if r["kind"]=="single":
                grid[int(r["b"])-1][int(r["a"])+6]+=int(r["silent"])
        heat[n]=grid
    for n in B+C:
        if not preview:
            compare(root,n)
        data,pins,starts=load(root/(n+"-rtl"))
        cases=[]
        for r in data:
            start=starts[r["case"]]
            prev=None
            changes=[]
            for t in range(int(r["clocks"])):
                a=7*(start+t)
                value=pins[a+4:a+6]
                if value!=prev:
                    changes.append([t,*value])
                    prev=value
            cases.append([r,changes])
        traces[n]=cases
    gates=[] if preview else read(root/"gate_comparison.csv")
    blob=dict(training=training,heat=heat,traces=traces,sampling=read(root/"sampling.csv"),
              auto=read(root/"autobaud.csv"),gates=gates)
    template=Path(__file__).with_name("exp10_view.html").read_text(encoding="utf-8")
    dest.write_text(template.replace("__RECORDS__",json.dumps(blob,separators=(",",":")).replace("<",r"\u003c")),
                    encoding="utf-8")


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("results",type=Path)
    a=ap.parse_args()
    summarize(a.results,True,True,True)
    render(a.results,a.results/"report.html")
