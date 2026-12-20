// SPDX-License-Identifier: Apache-2.0
// 8 x 8 synchronous queue. The consumer samples the old head at the clock edge.
// The MSB distinguishes a full queue from an empty queue after pointer wrap.
`default_nettype none
module pinseq_fifo8 (
    input  wire       clk, rst_n, clear_i,
    input  wire       push_i,
    input  wire [7:0] data_i,
    output wire       ready_o,
    input  wire       pop_i,
    output wire [7:0] data_o,
    output wire       valid_o,
    output wire [3:0] level_o
);
    reg [7:0] mem [0:7];
    reg [3:0] wp, rp;
    wire full = wp == {~rp[3], rp[2:0]};
    wire take = pop_i && valid_o;

    assign level_o = wp - rp;
    assign valid_o = wp != rp;
    assign ready_o = !full || take;
    assign data_o  = valid_o ? mem[rp[2:0]] : 8'd0;

    // No reset tree on the data array. Empty entries cannot be observed.
    // At full, a concurrent pop allows replacement of that same physical slot.
    always @(posedge clk) begin
        if (!rst_n || clear_i) begin
            wp <= 0;
            rp <= 0;
        end else begin
            if (push_i && ready_o) begin
                mem[wp[2:0]] <= data_i;
                wp <= wp + 4'd1;
            end
            if (take) rp <= rp + 4'd1;
        end
    end
`ifdef PINSEQ_FIFO_PROOF
    `include "fifo8_properties.svh"
`endif
endmodule
`default_nettype wire
