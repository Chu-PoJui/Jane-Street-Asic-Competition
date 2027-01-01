# SPDX-License-Identifier: Apache-2.0
"""Offline report with measured pin traces and resource/fidelity trade-offs."""
import csv
from html import escape


def plot(dest, label):
    with (dest/label/"wave.csv").open() as f:
        rows=list(csv.DictReader(f))
    start=0
    if label=="narrow_0":
        pulse=next(int(r["clock"]) for r in rows if r["source"]=="1")
        start=min(max(0,pulse-24),192)
    part=rows[start:start+64]
    def xy(i):
        return 152+i*12
    buf=['<svg viewBox="0 0 940 194" role="img" aria-label="Measured source, D4 approximation and adaptive replay">']
    for i in range(0,65,4):
        buf.append(f'<path stroke="#d4dce7" d="M{xy(i)} 10V161"/>')
        if i%8==0:
            buf.append(f'<text x="{xy(i)}" y="182" text-anchor="middle">{i+start}</text>')
    for field,y,color,title in (("source",48,"#355594","Source"),("fixed4",101,"#bb5a1e","Fixed D4 model"),("replay",154,"#06756e","Adaptive RTL")):
        buf.append(f'<text x="6" y="{y-7}">{title}</text>')
        path=f'M{xy(0)} {y-25*int(part[0][field])}'
        for i,r in enumerate(part[1:],1):
            path+=f' H{xy(i)} V{y-25*int(r[field])}'
        buf.append(f'<path fill="none" stroke="{color}" stroke-width="2.3" d="{path} H{xy(64)}"/>')
    buf.append('</svg>')
    return "".join(buf)


def render(dest,rows,frontier,summary):
    def tbl(keys,data):
        def cells(tag,row):
            return "<tr>"+"".join(f"<{tag}>{escape(str(v))}</{tag}>" for v in row)+"</tr>"
        return "<div class=scroll><table>"+cells("th",keys)+"".join(cells("td",r) for r in data)+"</table></div>"
    body="""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>PinSeq24 · Adaptive replay</title><style>
body{max-width:1050px;margin:auto;padding:32px 18px 64px;font:16px/1.55 system-ui,sans-serif;color:#172c40}
h1{letter-spacing:-.03em;line-height:1.15}h2{margin:38px 0 10px}p{max-width:84ch}a{color:#075db3}
.scroll{overflow:auto}table{border-collapse:collapse;width:100%;font-size:14px}
td,th{text-align:right;font-variant-numeric:tabular-nums;border-bottom:1px solid #dbe4e9;padding:8px;white-space:nowrap}
td:first-child,th:first-child{text-align:left}th{background:#edf3f7}
svg{width:100%;margin-top:8px;border:1px solid #dbe4e9}svg text{font-size:14px;fill:#344b60}
pre{border-left:4px solid #06756e;background:#eff8f6;white-space:pre-wrap;padding:14px;font-size:14px}
code{color:#114873}summary{cursor:pointer}small{color:#4d6273}</style>
<small>PinSeq24 / Experiment 14</small><h1>Adaptive waveform capture and loop compression</h1>
<p>A phase-locked source is sampled on a 256-clock window. Each physical acquisition still takes one bit every four clocks. Equivalent one-clock resolution takes four separate triggers.</p>"""
    body+="<pre>"+escape(summary)+"</pre>"
    exact=[r for r in rows if r["outcome"]=="EXACT"]
    body+="<h2>Selected spacing for exact trials</h2>"
    body+=tbl(["Equivalent spacing","Fresh triggers","Cases","Flat words","Compiled words","Active clocks verified"],
        [[d,4//d,len(g),sum(r["flat_words"] for r in g),sum(r["optimized_words"] for r in g),len(g)*256]
         for d in (4,2,1) for g in [[r for r in exact if r["spacing"]==d]]])
    for name,title in (("periodic_0","A repeated motif"),("narrow_0","A one-clock pulse hidden by coarse sampling"),("fast_0","A periodic waveform that exceeds flat memory")):
        row=next(r for r in exact if r["case"]==name)
        body+=f'<h2>{title}</h2><p>{row["flat_words"]} flat words → {row["optimized_words"]} compiled words. Equivalent spacing {row["spacing"]} clock(s). Aligned view of 64 clocks.</p>'
        body+=plot(dest,name)
        body+=f'<p><a href="{name}/wave.csv">Full window</a> · <a href="{name}/sweeps.json">FIFO bytes</a> · <a href="{name}/replay.asm">Generated assembly</a></p>'
    body+="<h2>Per-trial outcomes</h2><p>Rejected trials have no measured replay. D4 differences compare the coarse model against the full calibrated window. The phase-correlated drift control shows why two matching sweeps cannot prove source repeatability.</p>"
    fields=["case","outcome","fresh_passes","flat_words","optimized_words","fixed4_errors","replay_errors"]
    body+=tbl(["Trial","Outcome","Passes","Flat words","Compiled","D4 errors","RTL errors"],[[r[k] for k in fields] for r in rows])
    body+='<p><a href="frontier.csv">All candidate costs</a> · <a href="captures.csv">Raw captures</a> · <a href="metadata.json">Tools and frozen inputs</a> · <a href="controls.txt">Controls</a></p>'
    if (dest/"gate.csv").exists():
        body+='<p><a href="gate.csv">Functional gate comparison and trace checksums</a></p>'
    (dest/"report.html").write_text(body+"</html>\n",encoding="utf-8")
