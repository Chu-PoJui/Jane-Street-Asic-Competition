# SPDX-License-Identifier: Apache-2.0
"""Local, self-contained measurement summary and aligned waveform viewer."""
from html import escape
import csv

def render_report(out, rows, timestamps, controls, gates, status):
    def table(headers,data):
        return ("<table><thead><tr>"+"".join("<th>"+escape(str(h))+"</th>" for h in headers)
                +"</tr></thead><tbody>"+"".join("<tr>"+"".join("<td>"+escape(str(v))+"</td>" for v in row)+"</tr>" for row in data)+"</tbody></table>")
    periods=sorted({r["period"] for r in rows})
    profiles=sorted({r["profile"] for r in rows})
    summary=table(["Sample clocks","Rate at 60 MHz (Msps)","Cases","Capture words","Replay words","Replay errors"],
        [[d,f"{60/d:.3g}",len(g),g[0]["capture_words"],
          f"{min(r['replay_words'] for r in g)}–{max(r['replay_words'] for r in g)}",sum(r["replay_cycle_errors"] for r in g)]
         for d in periods for g in [[r for r in rows if r["period"]==d]]])
    fidelity=table(["Profile","Cases","Source edges","Unresolved edges","Source-cycle disagreements"],
        [[p,len(g),sum(r["source_edges"] for r in g),sum(r["unresolved_edges"] for r in g),sum(r["source_cycle_disagreements"] for r in g)]
         for p in profiles for g in [[r for r in rows if r["profile"]==p]]])
    wave=""
    if (out/"example/cycles.csv").exists():
        with (out/"example/cycles.csv").open() as f:
            a=list(csv.DictReader(f))
        # Show first 96 clocks; full aligned trace remains in VCD/CSV.
        a=a[:96];n=len(a); x=lambda i: 110+8*i
        def step(key,base):
            path=f"M{x(0)} {base-20*int(a[0][key])}"
            for j in range(1,n):
                path+=f" H{x(j)} V{base-20*int(a[j][key])}"
            return path+f" H{x(n)}"
        guides="".join(f'<path d="M{x(j)} 22 V125" stroke="#d9dee8" stroke-dasharray="2 3"/>' for j in range(0,n+1,3))
        ticks="".join(f'<text x="{x(j)}" y="144" fill="#526175" font-size="10" text-anchor="middle">{j}</text>' for j in range(0,n+1,12))
        wave=(f'<h2>Example · off-grid transitions, D=3</h2><p>First {n} source clocks and actual replay, aligned at the first sample. Dashed lines mark sampling instants. Vertical steps between grid lines are quantized to subsequent samples.</p>'
            f'<svg viewBox="0 0 {x(n)+12} 155" role="img" aria-label="Aligned input and replay digital waveforms">'
            f'{guides}{ticks}<text x="8" y="55" fill="#334155">Input P0</text><text x="8" y="107" fill="#334155">Replay P0</text>'
            f'<path d="{step("source",62)}" fill="none" stroke="#2563eb" stroke-width="2"/><path d="{step("replayed",114)}" fill="none" stroke="#0f766e" stroke-width="2"/></svg>'
            '<p><a href="example/cycles.csv">Complete waveform CSV</a> · <a href="example/wave.vcd">GTKWave VCD</a> · <a href="example/replay.asm">Generated replay program</a> · <a href="example/captured.bin">Captured bytes</a></p>')
    text='''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>PinSeq24 · Experiment 13</title><style>
body{font:15px system-ui,sans-serif;color:#142238;margin:36px auto;max-width:1050px;padding:0 20px;background:#fff}
h1{font-size:30px;margin-bottom:8px}h2{font-size:20px;margin-top:34px}
p{line-height:1.55;color:#46566b}pre{white-space:pre-wrap;background:#eff6f7;border-left:4px solid #0f766e;padding:16px}
table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}th,td{text-align:right;padding:9px 10px;border-bottom:1px solid #dbe2ea}
th{background:#eaf0f5;color:#25374a}td:first-child,th:first-child{text-align:left}a{color:#1d4ed8}svg{width:100%;border:1px solid #dbe2ea;background:#f8fafc}
</style><h1>Protocol Learning &amp; Replay</h1><p>PinSeq24 · Experiment 13 · pre-silicon measurements</p>'''
    text+="<pre>"+escape(status)+"</pre><h2>Sampling schedules</h2>"+summary+wave
    text+="<h2>Source fidelity</h2><p>Unresolved edges include transitions hidden between samples or after the last sample. Exact replay means equality to the sampled-and-held waveform.</p>"+fidelity
    text+="<h2>Timestamp checks</h2>"+table(["Input width","Captured width","Error"],[[t["width"],t["readback"],t["error"]] for t in timestamps])
    text+="<h2>Negative controls</h2>"+table(["Control","Expected outcome"],[[c["control"],c["result"]] for c in controls])
    if gates:
        text+="<h2>Functional gate replay</h2>"+table(["Trial","Port cycles","Differences"],[[g["case"],g["cycles"],g["port_differences"]] for g in gates])+"<p>Paired port CSV traces in paired_traces. No SDF.</p>"
    text+="<p><a href='capture_replay.csv'>All cases</a> · <a href='metadata.json'>Input hashes and simulator versions</a></p></html>"
    (out/"report.html").write_text(text,encoding="utf8")
