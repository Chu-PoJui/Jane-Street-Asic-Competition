# SPDX-License-Identifier: Apache-2.0
"""Offline report. Each plot is built from the saved input and output pin samples."""
import csv
import gzip
from html import escape


def plot(raw):
    n=len(raw)//10
    channels=[("Frame",3,1),("RX accepts",8,14),("RX rejects",8,128),
              ("ACK at TX",1,14),("Retry cause",3,48),("TX done",3,64),("Latch",8,64)]
    x=lambda i: round(135+i*798/n,2)
    svg=['<svg viewBox="0 0 950 278" role="img" aria-label="Measured link signals in clock cycles">']
    for i in range(0,n,max(50,50*(n//350))):
        svg.append(f'<path d="M{x(i)} 6v242" stroke="#d2dfe3"/><text x="{x(i)}" y="269" text-anchor="middle">{i}</text>')
    for j,(name,col,mask) in enumerate(channels):
        y=30+35*j
        colour=("#224f94","#007f68","#af4819","#1473a3","#af4819","#007f68","#7452a6")[j]
        path=f"M135 {y}"
        state=False
        for i,v in enumerate(raw[col::10]):
            bit=bool(v & mask)
            if col==3 and not raw[10*i+4]:
                bit=False
            if bit!=state:
                path+=f"H{x(i)}V{y-18*bit}"
                state=bit
        svg.append(f'<text x="5" y="{y-4}">{name}</text><path fill="none" stroke="{colour}" stroke-width="2" d="{path}H{x(n)}"/>')
    return "".join(svg)+"</svg>"


def render(root,rows,design,summary):
    buf=["""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>PinSeq24 · Retry and delivery</title>
<style>
body{background:#f0f4f6;margin:0;color:#142e46;font:16px/1.55 system-ui,sans-serif}
main{margin:auto;max-width:980px;padding:28px 16px 64px}h1{font-size:clamp(28px,5vw,44px);letter-spacing:-.045em;line-height:1.05;margin:14px 0}
small{color:#046153;font-weight:700;letter-spacing:.09em}p{max-width:84ch}
section,details{padding:16px 20px;background:white;border:1px solid #d2dce4;border-radius:12px;margin:12px 0}
summary{cursor:pointer;font-weight:650}svg{display:block;width:100%}svg text{font-size:15px;fill:#193b51}
pre{white-space:pre-wrap;font:14px/1.6 monospace}
table{width:100%;border-collapse:collapse;white-space:nowrap}td,th{border-bottom:1px solid #d8e5e6;text-align:right;padding:8px}
td:first-child,th:first-child{text-align:left}section{overflow:auto}a{color:#075fa3}
em{color:#98480c;font-style:normal;font-weight:650}h2{margin:28px 0 6px}
</style><main><small>PINSEQ24 &nbsp; / &nbsp; EXPERIMENTS 17–19</small>
<h1>When a reply goes missing</h1>
<p>Two simulated PinSeq24 devices exchange pulse-coded commands. The receiver accepts a valid pair, echoes its class and then updates a shift-register display. A dropped echo can make one command execute twice.</p>"""]
    rand=[r for r in rows if r["name"].startswith("seed")]
    if rand:
        buf.append("<h2>17 · Three attempts per command</h2><section><table><tr><th>Seeded trials</th><th>Commands</th><th>Share</th></tr>")
        for label,count in [("Confirmed on first try",sum(r["outcome"]=="ACK" and r["attempts"]==1 for r in rand)),
                            ("Confirmed within three tries",sum(r["outcome"]=="ACK" for r in rand)),
                            ("Accepted at least once",sum(bool(r["accepted"]) for r in rand)),
                            ("Accepted more than once",sum(r["accepted"]>1 for r in rand))]:
            buf.append(f"<tr><td>{label}</td><td>{count} / {len(rand)}</td><td>{count/len(rand):.1%}</td></tr>")
        buf.append("</table><p>These categories overlap. Confirmation comes from the sender. Acceptance comes from the receiver.</p></section>")
    buf.append("""<h2>18 · Inspect the indicator link</h2><p>Expand a trace. Each starts at the first marker, in clocks. RX accepts and ACK at TX show the OR of three class lines. Retry cause combines NACK and timeout flags. A latch edge updates the display.</p>""")
    raw=gzip.decompress((root/"rtl.gz").read_bytes())
    with (root/"rtl_link.csv").open(newline="") as f:
        manifest=list(csv.DictReader(f))
    for i,(name,note) in enumerate([
            ("nack_recover","Damaged data prompts a retry. Only the second frame reaches the display."),
            ("ack_loss","The acknowledgment is dropped. <em>Two writes</em> set the same display pattern."),
            ("lost_all","The sender gives up after three timeouts. All three writes occurred."),
            ("false_ack","The data is absent but the return lines are stuck high. The sender declares success."),
            ("last_chance","After a NACK and a lost frame, the last attempt succeeds.")]):
        r=next(r for r in manifest if r["lab"]=="18" and r["symbol"]=="1" and r["name"]==name)
        off=int(r["start"])
        buf.append(f'<details {"open" if i<2 else ""}><summary>{name.replace("_"," ").title()}</summary><p>{note}</p>')
        buf.append(plot(raw[off:off+int(r["size"])])+"</details>")
    buf.append("""<h2>19 · Trade program space for update speed</h2>
<section><table><tr><th>Unroll</th><th>Words</th><th>H = 2</th><th>H = 3</th><th>H = 4</th><th>H = 5</th></tr>""")
    for u in (1,2,4,8):
        group=[r for r in design if r["unroll"]==u]
        buf.append(f'<tr><td>{u}×</td><td>{group[0]["words"]}</td>'+''.join(f'<td>{r["fall_to_latch"]}</td>' for r in group)+'</tr>')
    buf.append("""</table><p>Cells give clocks from the final input fall to the latch edge. H is the programmed data setup and shift-clock high time. Each design signals acceptance after six clocks. The latch follows later.</p></section>""")
    buf.append("<section><pre>"+escape(summary)+"</pre>")
    links=["transactions.csv","schedules.csv","example/sender.asm","example/indicator.asm","metadata.json"]
    if (root/"pairs.csv").exists():
        links.append("pairs.csv")
    buf.append(" · ".join(f'<a href="{p}">{p}</a>' for p in links))
    (root/"report.html").write_text("".join(buf)+"</section></main></html>\n",encoding="utf-8")
