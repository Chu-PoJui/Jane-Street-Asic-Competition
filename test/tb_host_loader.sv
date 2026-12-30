// SPDX-License-Identifier: Apache-2.0
// Line-based bridge for the blocking host driver. Each input is one clock.
// Return only settled top-level ports; no hierarchical inspection.
`timescale 1ns/1ps
module tb_host_loader;
    reg clk=0, rst_n=0;
    reg [7:0] ui_in=0, pins=0;
    wire [7:0] uo_out, uio_out, uio_oe;
    integer rc;
    reg [7:0] req_data, input_pins;
    reg reset_value;
    tt_um_pj_pinseq24 dut (.clk(clk),.rst_n(rst_n),.ena(1'b1),
      .ui_in(ui_in),.uo_out(uo_out),.uio_in(pins),
      .uio_out(uio_out),.uio_oe(uio_oe));
    initial begin
        forever begin
            rc=$fscanf(32'h80000000,"%h %h %h", reset_value,req_data,input_pins);
            if(rc!=3) $finish;
            rst_n=reset_value; ui_in=req_data; pins=input_pins;
            #8 clk=1; #8 clk=0;
            $display("%02h %02h %02h",uo_out,uio_out,uio_oe);
            $fflush();
        end
    end
endmodule
