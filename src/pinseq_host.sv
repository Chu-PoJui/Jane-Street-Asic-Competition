// SPDX-License-Identifier: Apache-2.0
// One outstanding request. Hold command and data stable from before
// toggling REQ until ACK matches it. The core uses only the system clock.
`default_nettype none
module pinseq_host (
    input  wire clk, rst_n,
    input  wire [7:0] ui_in,
    output wire [7:0] uo_out,
    output wire clear_o, load_o, start_o,
    output wire [23:0] word_o,
    output reg  [7:0] tx_o,
    input  wire busy_i, done_i,
    input  wire [3:0] fault_i,
    input  wire [5:0] pc_i,
    input  wire [7:0] rx_i,
    input  wire [23:0] elapsed_i
);
    localparam [2:0] STATUS=0, LOAD=1, TX_LO=2, TX_HI=3,
                     START=4, CLEAR=5, READ=6;
    (* async_reg = "true" *) reg req_meta, req_sync;
    reg ack, host_err;
    reg [6:0] payload;
    reg [19:0] staging;
    reg [2:0] count;
    reg [3:0] page;
    wire [2:0] cmd = payload[6:4];
    wire [3:0] data = payload[3:0];
    wire fire = rst_n && req_sync != ack;
    wire writable = !busy_i && (fault_i == 0) && !host_err;

    // REQ crosses two flops. The seven bundled data bits settle while
    // REQ propagates. They must not be independently changed mid-transfer.
    always @(posedge clk) begin
        if (!rst_n) begin
            req_meta <= 0;
            req_sync <= 0;
            payload  <= 0;
        end else begin
            req_meta <= ui_in[7];
            req_sync <= req_meta;
            payload  <= ui_in[6:0];
        end
    end

    // Accept the sixth nibble and write the core on the same edge.
    assign word_o  = {data, staging};
    assign clear_o = fire && cmd == CLEAR;
    assign load_o  = fire && writable && cmd == LOAD && count == 5;
    assign start_o = fire && writable && cmd == START && count == 0;

    always @(posedge clk) begin
        if (!rst_n) begin
            ack <= 0;
            staging <= 0;
            count <= 0;
            tx_o <= 0;
            page <= 0;
            host_err <= 0;
        end else if (fire) begin
            ack <= req_sync;
            page <= 0;
            case (cmd)
                STATUS: page <= 0;
                READ: begin
                    if (data <= 10) page <= data;
                    else host_err <= 1;
                end
                CLEAR: begin
                    staging <= 0;
                    count <= 0;
                    tx_o <= 0;
                    host_err <= 0;
                end
                LOAD: begin
                    if (!writable) host_err <= 1;
                    else if (count == 5) begin
                        count <= 0;
                        staging <= 0;
                    end else begin
                        staging <= {data,staging[19:4]};
                        count <= count + 1'b1;
                    end
                end
                TX_LO: if (writable) tx_o[3:0] <= data; else host_err <= 1;
                TX_HI: if (writable) tx_o[7:4] <= data; else host_err <= 1;
                START: if (!writable || count != 0) host_err <= 1;
                default: host_err <= 1;
            endcase
        end
    end

    // Live readback. Read a multi-nibble result after the core stops.
    reg [6:0] reply;
    always @* begin
        case (page)
            1:  reply = {1'b0,pc_i};
            2:  reply = {3'b0,rx_i[3:0]};
            3:  reply = {3'b0,rx_i[7:4]};
            4:  reply = {3'b0,elapsed_i[3:0]};
            5:  reply = {3'b0,elapsed_i[7:4]};
            6:  reply = {3'b0,elapsed_i[11:8]};
            7:  reply = {3'b0,elapsed_i[15:12]};
            8:  reply = {3'b0,elapsed_i[19:16]};
            9:  reply = {3'b0,elapsed_i[23:20]};
            10: reply = {4'b0,count};
            default: reply = {busy_i,done_i,host_err,fault_i};
        endcase
    end
    assign uo_out = {ack,reply};
endmodule
`default_nettype wire
