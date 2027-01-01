# SPDX-License-Identifier: Apache-2.0
"""Portable HTML viewer built from captured ports and audited rows."""
import gzip
import json
from html import escape


def render(root, stats, events):
    data={}
    for row in stats:
        name=row["profile"]
        model=json.loads((root/name/"model.json").read_text())
        trace=gzip.decompress((root/name/"stream.gz").read_bytes())
        rows=[r for r in events if r["profile"]==name]
        examples=[]
        for label,kind,pin in (("Shifted input","transfer",None),("In band","edge","1"),
                               ("Outside band","edge","7"),("Missed rise","follow","0"),
                               ("Minimum gap","follow","1"),("Silent alias","alias",None)):
            r=next((x for x in rows if x["kind"]==kind and (pin is None or pin==x["observed"])),None)
            if r is None:
                continue
            fall=int(r["fall"])
            a=max(0,fall-int(r["width"])-14)
            b=fall+15
            examples.append(dict(label=label,t=fall-a,width=int(r["width"]),pin=int(r["observed"]),
                                 intended=int(r["intended"]),p0=list(trace[a*5:b*5:5]),
                                 reply=list(trace[a*5+3:b*5:5])))
        data[name]=dict(model=model,examples=examples)
    body="""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>PinSeq24 · Learned pulse responder</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#f2f5f7;color:#132b40;font:16px/1.5 system-ui,sans-serif}
main{max-width:1020px;margin:auto;padding:32px 18px}small{font-weight:700;letter-spacing:.1em;color:#00695c}
h1{font-size:clamp(28px,5vw,42px);line-height:1.1;letter-spacing:-.04em;margin:8px 0 12px}
h2{font-size:21px;margin:0 0 12px}p{max-width:84ch}section{background:white;border:1px solid #d2dde6;
border-radius:14px;padding:20px;margin:18px 0}pre{white-space:pre-wrap;font:14px/1.65 monospace}
select{margin:4px 14px 4px 4px;padding:7px;background:white;color:#172d43;border-radius:6px;font-size:15px}
a{color:#005ea5}svg{width:100%;display:block}svg text{font-size:15px;fill:#233d55}
#metrics{font-weight:650;color:#00665d}#note{border-left:4px solid #bf6516;padding-left:12px}
</style>
<main><small>PINSEQ24 &nbsp; / &nbsp; EXPERIMENT 15</small><h1>Learn, classify &amp; respond</h1>
<p>Switch from Initial to Shifted to see the same 21-clock pulse before and after host training.
After START, the engine measures and responds on its own.</p>
<section><label>Training set <select id="profile"><option value="initial">Initial</option>
<option value="shifted">Shifted</option><option value="six">Six classes</option></select></label>
<label>Trace <select id="sample"></select></label>
<p id="metrics"></p><svg id="wave" viewBox="0 0 900 205" role="img" aria-label="Measured input and output"></svg>
<p id="note"></p><h2>Learned width intervals</h2><div id="bands"></div>
<p>Each interval includes both endpoints. P7 signals a width outside every interval. One response lasts four clocks.</p>
<div id="files"></div></section><section><h2>Run summary</h2><pre>"""
    body+=escape((root/"status.txt").read_text())+"""</pre>
<p>Fall timing starts at the first external low sample. These digital simulations exclude analog effects.
The missed-rise and alias probes deliberately exercise limits of the protocol.</p>
<a href="events.csv">Events</a> · <a href="breakdown.csv">Breakdown</a> · <a href="controls.txt">Controls</a>
 · <a href="metadata.json">Run inputs</a>"""
    if (root/"gate.csv").exists():
        body+=' · <a href="gate.csv">Gate pairs</a>'
    body+='</section></main><script>const db='+json.dumps(data).replace("<","\\u003c")+";\n"
    body+="""
const by=id=>document.getElementById(id), prof=by('profile'), sample=by('sample');
function draw(){
 const d=db[prof.value], m=d.model, e=d.examples[sample.selectedIndex];
 by('metrics').textContent=m.words+' words · '+m.external_latency+' clocks to reply · '+m.min_low+' clocks minimum low gap';
 by('bands').textContent=m.bands.map(b=>'P'+b.pin+'   '+b.lo+'–'+b.hi).join('   /   ')+' clocks';
 by('files').innerHTML=['widths.json','respond.tasm','respond.asm','respond.bin','respond.json'].map(
 f=>'<a href="'+prof.value+'/'+f+'">'+f+'</a>').join(' · ');
 const w=770/e.p0.length, x=i=>108+w*i, L=m.external_latency;
 let s='';
 for(let i=0;i<=e.p0.length;i++){
   let t=i-e.t;
   if(t%5===0 && t!==5){
     s+='<path stroke="#dae2ea" d="M'+x(i)+' 30v138"/><text x="'+x(i)+'" y="188" text-anchor="middle">'+t+'</text>';
   }
 }
 for(const [idx,a] of [[0,e.p0],[1,e.reply]]){
   let y=79+idx*74, color=idx?'#00796b':'#2558b2';
   let path='M'+x(0)+' '+(y-(a[0]?31:0));
   a.forEach((v,i)=>{path+='V'+(y-(v?31:0))+'H'+x(i+1)});
   s+='<text x="4" y="'+(y-9)+'">'+(idx?'Response':'P0 input')+'</text><path fill="none" stroke="'+color+'" stroke-width="2.8" d="'+path+'"/>';
 }
 for(const [t,label] of [[0,'Fall'],[L,'+'+L]]){
   s+='<path stroke="#a3480e" stroke-dasharray="4 4" d="M'+x(e.t+t)+' 25v142"/><text text-anchor="middle" x="'+x(e.t+t)+'" y="19">'+label+'</text>';
 }
 by('wave').innerHTML=s;
 let msg=e.width+' clocks → '+(e.pin===7?'P7 (unknown)':e.pin?'P'+e.pin:'no reply')+'. ';
 if(!e.pin)msg+='The rising edge arrived one clock before the next WAIT was armed.';
 else if(e.label==='Silent alias')msg+='The intended class was P'+e.intended+'. A different valid width cannot be distinguished from a genuine symbol.';
 else if(e.label==='Shifted input')msg+='This probe belongs to class 1 in the shifted distribution.';
 else msg+='The lower trace shows whether any response pin is high. Time is relative to the falling edge.';
 by('note').textContent=msg;
}
function change(){sample.replaceChildren(...db[prof.value].examples.map(e=>new Option(e.label)));draw()}
prof.onchange=change;sample.onchange=draw;change();
</script></html>
"""
    (root/"report.html").write_text(body,encoding="utf-8")
