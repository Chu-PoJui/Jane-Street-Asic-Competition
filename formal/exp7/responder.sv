// SPDX-License-Identifier: Apache-2.0
// Deterministic host at the core boundary, arbitrary 16-bit width code.
// No assumptions on the DUT's outputs or internal state.
module responder(input wire clk);
    (* anyconst *) reg [15:0] width_code;
    wire [16:0] width = {1'b0, width_code} + 17'd1;
    reg [16:0] tick = 0;
    always @(posedge clk) if (tick < width + 32) tick <= tick + 1;
    `include "rom.svh"
    wire high = tick >= 20 && tick < width + 20;
    wire [7:0] pins, oe;
    wire [23:0] measured;
    wire [3:0] fault;
    wire busy;
    pinseq24 #(.BANKED(1)) dut (
        .clk(clk), .rst_n(tick != 0), .clear_i(1'b0),
        .load_i(tick >= 1 && tick <= 16), .word_i(image(tick[4:0]-5'd1)),
        .extended_i(1'b0), .start_i(tick == 17),
        .tx_i(8'd0), .tx_head_i(8'd0), .tx_valid_i(1'b0), .rx_ready_i(1'b1),
        .pin_i({7'd0, high}), .pin_o(pins), .pin_oe(oe),
        .elapsed(measured), .busy_o(busy), .fault_o(fault),
        .f_tick(tick), .f_width(width)
    );

    // Observe registered outputs in the state immediately AFTER each edge.
    // For example, tick == F+6 observes the update made on edge F+5.
    wire [16:0] fall = width + 17'd20;
    wire [7:0] response = width < 60 ? 8'h02 : width < 120 ? 8'h04 : 8'h08;
    always @* begin
        time_range: assert (tick <= fall + 12);
        if (tick > 0 && tick <= fall + 11) begin
            no_fault: assert (fault == 0);
            stays_busy: assert (busy == (tick >= 18));
            directions: assert (oe == (tick >= 20 ? 8'h0e : 0));
            exact_pulse: assert (pins == ((tick >= fall + 6 && tick <= fall + 9) ? response : 0));
            if (tick >= fall + 3) width_result: assert (measured == width);
        end
        first_reply: cover (width == 1 && tick == fall + 11 && busy && measured == 1);
    end
endmodule
