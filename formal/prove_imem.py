# SPDX-License-Identifier: Apache-2.0
"""One-step Yosys SAT checks against 6194070 and between both memory organizations.

The instruction is symbolic and shared. Compare architectural state, pin behavior,
write intent, effective fetch address and FIFO strobes. This abstracts the data
arrays and excludes the external host. Array contents are exercised by cocotb.
"""
import argparse
from pathlib import Path
import subprocess
import tempfile
import os

ROOT = Path(__file__).resolve().parents[1]
BASE = "6194070f6879066c8e9aca7bf35360ade4eb3a60"


def source(version, name, base):
    if version == "legacy" and base is None:
        return subprocess.check_output(["git", "show", f"{BASE}:src/{name}"],
                                       cwd=ROOT, text=True)
    return ((base if version == "legacy" else ROOT) / "src" / name).read_text()


def instrument(version, base):
    rtl = source(version, "pinseq24.sv", base)
    header = source(version, "pinseq24.svh", base)
    old = version == "legacy"
    # Keep the real mux addressing and write enables, replacing each RAM word
    # with its own index. Use a common, arbitrary word for instruction decode.
    rtl = rtl.replace('`include "pinseq24.svh"', header)
    rtl = rtl.replace("module pinseq24", "module " + version, 1)
    rtl = rtl.replace("input wire clk,", """
    output wire [319:0] architecture,
    output wire [31:0] effects,
    output wire aligned, valid_state,
    input wire [23:0] symbolic_ins,
    input wire clk,""", 1)
    if old:
        rtl = rtl.replace("reg [23:0] imem [0:63];", "")
        rtl = rtl.replace("wire [23:0] ins = imem[pc];", "wire [23:0] ins = symbolic_ins;")
        rtl = rtl.replace("    always @(posedge clk)\n        if (append) imem[words[5:0]] <= word_i;",
                          "    wire [6:0] read_address = {1'b0,pc};")
        pc, depth = "{1'b0,pc}", "{1'b0,words}"
    else:
        rtl = rtl.replace("parameter BANKED = 1", "parameter BANKED = " + str(int(version == "banked")))
        rtl = rtl.replace("wire [23:0] ins;", "wire [23:0] ins = symbolic_ins; wire [6:0] read_address;")
        a, b = rtl.index("            reg [23:0] mem"), rtl.index("            // Update the selected")
        rtl = rtl[:a] + """            assign read_address = pc;
        end else begin : banks
""" + rtl[b:]
        a, b = rtl.index("                if (append && !words"), rtl.index("                if (!rst_n || clear_i ||")
        rtl = rtl[:a] + rtl[b:]
        rtl = rtl.replace("assign ins = pc[6] ? upper[hi_addr] : lower[lo_addr];",
                          "assign read_address = {pc[6],pc[6] ? hi_addr : lo_addr};")
        pc, depth = "pc", "words"
    assert "wire [23:0] ins = symbolic_ins;" in rtl and "assign ins =" not in rtl
    assert "read_address =" in rtl and "imem[" not in rtl and "word_i;" not in rtl
    return rtl.replace("endmodule", f"""
    wire [7:0] depth = {depth};
    wire [6:0] addr = {pc};
    assign architecture = {{state, depth, addr, done_o, fault_o, rx, elapsed,
        remaining, timeout_m1, tx, lc, val, dir, od, pad_data, pad_enable, stamp,
        tstart, start_valid, width_valid, cmp_valid, lt, eq, ff1, sync_q, prev_q}};
    // The terminal FAULT state cannot read, issue, append or resume.
    // On a coincident F_WRAP and HOLD completion a speculative bank index
    // can move. The architectural PC must still match everywhere. CLEAR
    // or reset realigns both indices on the only legal exits from FAULT.
    assign effects = {{pin_oe, pin_o, busy_o, tx_pop_o, rx_push_o, append,
        state == FAULT ? 7'd0 : read_address}};
    assign aligned = state == FAULT || read_address == addr;
    assign valid_state = (depth <= {64 if old else 128}) &&
        (depth != 0 || addr == 0) &&
        (state != HOLD || ({{1'b0,addr}} + 8'd1 < depth));
endmodule""")


def proof(left, right, base, work):
    source_text = instrument(left, base) + instrument(right, base)
    body = """module miter(input clk, rst_n, clear_i, load_i, start_i, extended_i,
    input [23:0] word_i, symbolic_ins, input [7:0] tx_i, tx_head_i, pin_i,
    input tx_valid_i, rx_ready_i, output premise, conclusion);
"""
    for i, name in enumerate((left, right)):
        ext = "" if name == "legacy" else ".extended_i(extended_i),"
        body += f"""
    wire [319:0] arch{i};
    wire [31:0] out{i};
    wire align{i}, valid{i};
    {name} dut{i}(.clk(clk), .rst_n(rst_n), .clear_i(clear_i), .load_i(load_i),
        .word_i(word_i), .start_i(start_i), {ext} .tx_i(tx_i), .tx_head_i(tx_head_i),
        .tx_valid_i(tx_valid_i), .rx_ready_i(rx_ready_i), .pin_i(pin_i),
        .symbolic_ins(symbolic_ins), .architecture(arch{i}), .effects(out{i}),
        .aligned(align{i}), .valid_state(valid{i}));
"""
    body += """
    wire relation = (arch0 == arch1) && align0 && align1 && valid0 && valid1;
    assign premise = relation;
    assign conclusion = relation && (out0 == out1);
endmodule
"""
    (work / "check.sv").write_text(source_text + body)
    mode = "-set extended_i 0" if left == "legacy" else ""
    script = f"""read_verilog -sv check.sv
prep -top miter -flatten
sat -seq 2 {mode} -set-at 1 premise 1 -prove conclusion 1 -prove-skip 1 -verify -show-ports -show arch0,arch1,out0,out1,valid0,valid1,align0,align1
"""
    (work / "check.ys").write_text(script)
    process = subprocess.run([os.environ.get("YOSYS", "yosys"), "-s", "check.ys"],
                             cwd=work, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if process.returncode or "SUCCESS" not in process.stdout:
        print(process.stdout[-11800:])
        raise SystemExit(1)
    print(f"PASS {left} to {right} core transition and fetch alignment")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, help="6194070 checkout for a shallow clone")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as temp:
        proof("legacy", "flat", args.baseline, Path(temp))
        proof("flat", "banked", args.baseline, Path(temp))
