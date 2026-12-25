// SPDX-License-Identifier: Apache-2.0
// File-driven, top-level only. Each stimulus line holds {reset,ui,peer} for N edges.
// The stimulus file contains NO expected DUT outputs. Use 1 ps time units.
`timescale 1ps/1ps
`default_nettype none
module tb_mix11;
  reg clk=0, rst_n=0;
  reg [7:0] ui=0, env=8'h71;
  reg [1:0] bus_peer=2'b11;
  wire [7:0] peer={env[7],bus_peer,env[4:0]};
  wire [7:0] uo, pad, oe;
  wire [7:0] resolved = (peer & ~oe) | (pad & oe);
  wire [41:0] observed = {1'b1, rst_n, ui, uo, resolved, pad, oe};
  reg [41:0] previous;
  tt_um_pj_pinseq24 dut(.clk(clk), .ena(1'b1), .rst_n(rst_n),
      .ui_in(ui), .uo_out(uo), .uio_in(resolved), .uio_out(pad), .uio_oe(oe));
  integer stimulus, capture, n, fields, cycle=0;
  reg [16:0] drive;
  initial begin
    if ($test$plusargs("waves")) begin
      $dumpfile("mix11.fst");
      $dumpvars(1, tb_mix11);
    end
    stimulus = $fopen("drive.txt", "r");
    capture = $fopen("trace.txt", "w");
    if (!stimulus || !capture) $fatal(1,"cannot open stimulus or capture");
    while (!$feof(stimulus)) begin
      fields = $fscanf(stimulus,"%d %h\n",n,drive);
      if (fields != 2 || n <= 0) $fatal(1,"bad vector at cycle %0d",cycle);
      {rst_n,ui,env} = drive;
      repeat(n) begin
        // I2C target updates immediately after the rising edge, just like
        // the controller. The next rising edge samples the resolved bus.
        #8333 clk=1;
        bus_peer <= env[6:5];
        #8333 clk=0;
        if (^observed === 1'bx) $fatal(1,"unknown port at cycle %0d",cycle);
        if (oe & 8'h88 || (pad & oe & 8'h60)) $fatal(1,"unsafe direction at %0d",cycle);
        if (cycle==0 || observed !== previous) begin
          $fdisplay(capture,"%0d %011h",cycle,observed);
          previous=observed;
        end
        cycle=cycle+1;
      end
    end
    $fdisplay(capture,"%0d END",cycle);
    $fclose(capture);
    $fclose(stimulus);
    $display("Sampled %0d cycles",cycle);
    $finish;
  end
endmodule
`default_nettype wire
