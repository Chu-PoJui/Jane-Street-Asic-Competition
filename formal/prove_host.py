# SPDX-License-Identifier: Apache-2.0
"""Prove the legacy host transition for all requests except the new opt-in."""
from pathlib import Path
import argparse
import os
import subprocess
import tempfile

from prove_imem import source


def host(name, base):
    rtl = source(name, "pinseq_host.sv", base)
    rtl = rtl.replace("module pinseq_host (", f"""module {name} (
    output wire [63:0] arch,
    output wire opt_in,""", 1)
    assert f"module {name} (" in rtl
    return rtl.replace("endmodule", """
    assign arch = {req_meta, req_sync, ack, host_err, payload, staging, count,
                   page, level_snapshot, rx_snapshot, fifo_ok, tx_o};
    assign opt_in = fire && cmd == 7 && data == 3;
endmodule""")


def check(base, temp):
    text = host("legacy", base) + host("candidate", base) + """
module miter(input clk,rst_n,input [7:0] ui_in,rx_head_i,rx_i,
    input tx_ready_i,rx_valid_i,busy_i,done_i,
    input [3:0] tx_level_i,rx_level_i,fault_i,input [5:0] pc_i,
    input [23:0] elapsed_i,output premise,conclusion);
    wire extended;
"""
    for i, name in enumerate(("legacy", "candidate")):
        pc = "pc_i" if not i else "{1'b0,pc_i}"
        mode = "" if not i else ".extended_o(extended),"
        text += f"""
    wire [63:0] a{i};
    wire [44:0] y{i};
    wire ext{i};
    {name} h{i}(.arch(a{i}),.opt_in(ext{i}),{mode}
        .clk(clk),.rst_n(rst_n),.ui_in(ui_in),.uo_out(y{i}[7:0]),
        .clear_o(y{i}[8]),.load_o(y{i}[9]),.start_o(y{i}[10]),
        .word_o(y{i}[34:11]),.tx_o(y{i}[42:35]),
        .tx_push_o(y{i}[43]),.rx_pop_o(y{i}[44]),
        .tx_ready_i(tx_ready_i),.rx_valid_i(rx_valid_i),
        .tx_level_i(tx_level_i),.rx_level_i(rx_level_i),.rx_head_i(rx_head_i),
        .busy_i(busy_i),.done_i(done_i),.fault_i(fault_i),.pc_i({pc}),
        .rx_i(rx_i),.elapsed_i(elapsed_i));
"""
    text += """
    wire same = (a0==a1) && !extended;
    assign premise = same && !ext0;
    assign conclusion = same && (y0==y1) && (ext0==ext1);
endmodule
"""
    (temp / "host.sv").write_text(text)
    script = """read_verilog -sv host.sv
prep -top miter -flatten
sat -seq 2 -set-at 1 rst_n 0 -prove conclusion 1 -prove-skip 1 -verify
sat -seq 2 -set-at 1 premise 1 -prove conclusion 1 -prove-skip 1 -verify
"""
    (temp / "host.ys").write_text(script)
    result = subprocess.run([os.environ.get("YOSYS", "yosys"), "-s", "host.ys"], cwd=temp,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if result.returncode or result.stdout.count("SUCCESS") != 2:
        print(result.stdout[-2500:])
        raise SystemExit(1)
    print("PASS legacy host reset and transition, common inputs, PC < 64, no EXTEND request")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, help="6194070 checkout for a shallow clone")
    with tempfile.TemporaryDirectory() as temp:
        check(parser.parse_args().baseline, Path(temp))
