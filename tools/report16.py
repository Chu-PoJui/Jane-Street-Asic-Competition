# SPDX-License-Identifier: Apache-2.0
"""Self-contained trace plots from recorded digital pins."""
import gzip
from html import escape


def plot(raw, row):
    start,stop=int(row["start"]),int(row["stop"])
    n=stop-start
    trace=raw[5*start:5*stop]
    def x(i):
        return round(110+740*i/n,2)
    svg=['<svg viewBox="0 0 880 146" role="img" aria-label="Measured pulse train and response">']
    for t in range(0,n,10 if n<80 else 50):
        svg.append(f'<path stroke="#d8e1e7" d="M{x(t)} 10v103"/><text x="{x(t)}" y="138" text-anchor="middle">{t}</text>')
    pin=int(row["observed"])
    for y,title,offset,colour in [(49,"P0 input",0,"#27579d"),(108,f"P{pin} reply" if pin else "No reply",3,
                                  "#bb501e" if pin==7 else "#007867")]:
        svg.append(f'<text x="5" y="{y-9}">{title}</text>')
        last=0
        path=f"M{x(0)} {y}"
        for t,v in enumerate(trace[offset::5]):
            if v!=last:
                path+=f"H{x(t)}V{y-29*bool(v)}"
                last=v
        svg.append(f'<path stroke="{colour}" stroke-width="2.6" fill="none" d="{path}H{x(n)}"/>')
    return "".join(svg)+"</svg>"


def render(root,stats,events):
    body="""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>PinSeq24 · Pulse pair integrity</title>
<style>
body{margin:0;background:#eff4f6;color:#172d43;font:16px/1.55 system-ui,sans-serif}
main{max-width:960px;padding:36px 16px;margin:auto}h1{font-size:clamp(26px,5vw,42px);line-height:1.1;letter-spacing:-.04em;margin:10px 0}
small{letter-spacing:.12em;color:#066457;font-weight:700}p{max-width:82ch}h2{margin:26px 0 8px}
section,details{background:white;border:1px solid #d5e0e7;border-radius:12px;padding:16px;margin:12px 0}
summary{cursor:pointer;font-size:18px;font-weight:650}summary span{color:#076e69;margin-right:12px}
svg{width:100%;display:block}svg text{fill:#283f56;font-size:15px}
table{border-collapse:collapse;width:100%;white-space:nowrap;text-align:right;font-variant-numeric:tabular-nums}
td,th{padding:9px;border-bottom:1px solid #dce4e9}td:first-child,th:first-child{text-align:left}
a{color:#1059a2}pre{white-space:pre-wrap;font:14px/1.7 monospace}section{overflow:auto}
</style><main><small>PINSEQ24 &nbsp; / &nbsp; EXPERIMENT 16</small>
<h1>Can one extra symbol catch a wrong pulse?</h1>
<p>One pulse carries the class. A second must carry its cyclic successor. A separate long marker starts each frame. Compare the same substituted data width in the first two traces.</p>
<section><table><tr><th>Classes · receiver</th><th>Words</th><th>Mean clocks / message</th><th>Reply latency</th></tr>"""
    for r in stats:
        body+=f"<tr><td>{r['profile'].title()} · {r['mode']}</td><td>{r['words']}</td><td>{r['mean_clean_clocks']}</td><td>{r['latency']} clocks</td></tr>"
    body+="""</table><p>Mean message time includes all pulses and low gaps for clean, equally weighted classes. Latency starts at the falling edge of the last required symbol.</p></section>
<h2>Read the recorded waveforms</h2><p>Expand each case to inspect the pins. Horizontal ticks count clocks from the start of each record. The first two panels use different time scales.</p>"""
    examples=[
        ("single","demo_swap","Original receiver accepts the wrong class","A 36-clock pulse replaces 16 clocks and selects P2."),
        ("pair","demo_swap","Paired receiver rejects the substitution","The marker is 100 clocks. Data and check are both 36 clocks. P7 reports the mismatch."),
        ("pair","clean","Correct pair","A 16-clock pulse followed by 36 clocks selects P1."),
        ("pair","demo_alias","Two changes can pass","The wrong 36 and 64 clock pair is valid for P2."),
        ("pair","restart","A marker restarts a partial frame","The 96-clock pulse cancels the partial frame. The new 16 and 36 clock pair succeeds."),
        ("pair","drop_second","Missing check pulse","The incomplete frame produces no response. The next marker restarts the receiver."),
        ("pair","insert_alias","Insertion can create a valid prefix","An extra 64-clock pulse makes the prefix 64 then 16. P3 responds before the intended check arrives.")]
    for i,(mode,kind,title,note) in enumerate(examples,1):
        r=next(r for r in events if r["profile"]=="three" and r["mode"]==mode and r["kind"]==kind)
        raw=gzip.decompress((root/"three"/(mode+".gz")).read_bytes())
        body+=f'<details {"open" if i<=2 else ""}><summary><span>0{i}</span>{title}</summary><p>{note}</p>'+plot(raw,r)+'</details>'
    body+="<section><h2>Measured results</h2><pre>"+escape((root/"status.txt").read_text())+"</pre>"
    links=["events.csv","profiles.csv","breakdown.csv","controls.txt","metadata.json","three/pair.asm","six/pair.asm"]
    if (root/"gate.csv").exists():
        links.append("gate.csv")
    body+=" · ".join(f'<a href="{s}">{s}</a>' for s in links)
    (root/"report.html").write_text(body+"</section></main></html>\n",encoding="utf-8")
