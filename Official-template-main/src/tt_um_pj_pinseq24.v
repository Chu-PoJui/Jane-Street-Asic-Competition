/*
 * Copyright (c) 2024 Po-Jui Chu
 * SPDX-License-Identifier: Apache-2.0
 */

`default_nettype none

module tt_um_pj_pinseq24 (
    input  wire [7:0] ui_in,    // Dedicated inputs
    output wire [7:0] uo_out,   // Dedicated outputs
    input  wire [7:0] uio_in,   // IOs: Input path
    output wire [7:0] uio_out,  // IOs: Output path
    output wire [7:0] uio_oe,   // IOs: Enable path (active high: 0=input, 1=output)
    input  wire       ena,      // always 1 when the design is powered, so you can ignore it
    input  wire       clk,      // clock
    input  wire       rst_n     // reset_n - low to reset
);

    wire active_nreset = rst_n & ena;
    wire clear, load, start, busy, done;
    wire [23:0] instruction, elapsed;
    wire [7:0] tx, rx;
    wire [5:0] pc;
    wire [3:0] fault;

    pinseq_host host (
        .clk(clk), .rst_n(active_nreset),
        .ui_in(ui_in), .uo_out(uo_out),
        .clear_o(clear), .load_o(load), .word_o(instruction),
        .start_o(start), .tx_o(tx),
        .busy_i(busy), .done_i(done), .fault_i(fault),
        .pc_i(pc), .rx_i(rx), .elapsed_i(elapsed)
    );

    pinseq24 core (
        .clk(clk), .rst_n(active_nreset),
        .clear_i(clear), .load_i(load), .word_i(instruction),
        .start_i(start), .tx_i(tx),
        .pin_i(uio_in), .pin_o(uio_out), .pin_oe(uio_oe),
        .busy_o(busy), .done_o(done), .fault_o(fault),
        .pc(pc), .rx(rx), .elapsed(elapsed)
    );
endmodule
