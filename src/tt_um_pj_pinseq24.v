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
    wire [6:0] pc;
    wire extended;
    wire [3:0] fault;

    wire tx_push, tx_pop, tx_ready, tx_valid;
    wire rx_push, rx_pop, rx_ready, rx_valid;
    wire [7:0] tx_head, rx_head;
    wire [3:0] tx_level, rx_level;

    pinseq_fifo8 tx_fifo (
        .clk(clk), .rst_n(active_nreset), .clear_i(clear),
        .push_i(tx_push), .data_i(tx), .ready_o(tx_ready),
        .pop_i(tx_pop), .data_o(tx_head), .valid_o(tx_valid), .level_o(tx_level)
    );

    pinseq_fifo8 rx_fifo (
        .clk(clk), .rst_n(active_nreset), .clear_i(clear),
        .push_i(rx_push), .data_i(rx), .ready_o(rx_ready),
        .pop_i(rx_pop), .data_o(rx_head), .valid_o(rx_valid), .level_o(rx_level)
    );

    pinseq_host host (
        .clk(clk), .rst_n(active_nreset),
        .ui_in(ui_in), .uo_out(uo_out),
        .clear_o(clear), .load_o(load), .word_o(instruction), .extended_o(extended),
        .start_o(start), .tx_o(tx),
        .tx_push_o(tx_push), .tx_ready_i(tx_ready), .tx_level_i(tx_level),
        .rx_pop_o(rx_pop), .rx_valid_i(rx_valid), .rx_level_i(rx_level),
        .rx_head_i(rx_head),
        .busy_i(busy), .done_i(done), .fault_i(fault),
        .pc_i(pc), .rx_i(rx), .elapsed_i(elapsed)
    );

    // 0 = Experiment 3A (flat), 1 = Experiment 3B (two banks).
    localparam IMEM_BANKED = 1;
    pinseq24 #(.BANKED(IMEM_BANKED)) core (
        .clk(clk), .rst_n(active_nreset),
        .clear_i(clear), .load_i(load), .word_i(instruction), .extended_i(extended),
        .start_i(start), .tx_i(tx),
        .tx_pop_o(tx_pop), .tx_head_i(tx_head), .tx_valid_i(tx_valid),
        .rx_push_o(rx_push), .rx_ready_i(rx_ready),
        .pin_i(uio_in), .pin_o(uio_out), .pin_oe(uio_oe),
        .busy_o(busy), .done_o(done), .fault_o(fault),
        .pc(pc), .rx(rx), .elapsed(elapsed)
    );
endmodule
