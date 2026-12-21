// SPDX-License-Identifier: Apache-2.0
// One outstanding request. Hold command and data stable from before
// toggling REQ until ACK matches it. The core uses only the system clock.
`default_nettype none
module pinseq_host (
    input  wire clk, rst_n,
    input  wire [7:0] ui_in,
    output wire [7:0] uo_out,
    output wire clear_o, load_o, start_o,
    output reg extended_o,
    output wire [23:0] word_o,
    output reg  [7:0] tx_o,
    output wire tx_push_o, rx_pop_o,
    input  wire tx_ready_i, rx_valid_i,
    input  wire [3:0] tx_level_i, rx_level_i,
    input  wire [7:0] rx_head_i,
    input  wire busy_i, done_i,
    input  wire [3:0] fault_i,
    input  wire [6:0] pc_i,
    input  wire [7:0] rx_i,
    input  wire [23:0] elapsed_i
);
    localparam [2:0] STATUS=0, LOAD=1, TX_LO=2, TX_HI=3,
                     START=4, CLEAR=5, READ=6, FIFO=7;
    localparam [3:0] TX_PUSH=1, RX_POP=2, EXTEND=3;
    (* async_reg = "true" *) reg req_meta, req_sync;
    reg ack, host_err, load_seen;
    reg [6:0] payload;
    reg [19:0] staging;
    reg [2:0] count;
    reg [3:0] page;
    reg [3:0] level_snapshot;
    reg [7:0] rx_snapshot;
    reg fifo_ok;
    wire [2:0] cmd = payload[6:4];
    wire [3:0] data = payload[3:0];
    wire fire = rst_n && req_sync != ack;
    wire tx_writable = (fault_i == 0) && !host_err;
    wire writable = !busy_i && tx_writable;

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
    // ACK always consumes one host request. The latched result reports transfer.
    assign tx_push_o = fire && cmd == FIFO && data == TX_PUSH && tx_writable;
    assign rx_pop_o  = fire && cmd == FIFO && data == RX_POP;

    always @(posedge clk) begin
        if (!rst_n) begin
            ack <= 0;
            extended_o <= 0;
            load_seen <= 0;
            staging <= 0;
            count <= 0;
            tx_o <= 0;
            page <= 0;
            host_err <= 0;
            level_snapshot <= 0;
            rx_snapshot <= 0;
            fifo_ok <= 0;
        end else if (fire) begin
            ack <= req_sync;
            page <= 0;
            case (cmd)
                STATUS: page <= 0;
                READ: begin
                    page <= data;
                    // Snapshot on ACK so a changing level cannot tear a host read.
                    if (data == 11) level_snapshot <= tx_level_i;
                    if (data == 12) level_snapshot <= rx_level_i;
                end
                CLEAR: begin
                    extended_o <= 0;
                    load_seen <= 0;
                    staging <= 0;
                    count <= 0;
                    tx_o <= 0;
                    host_err <= 0;
                    level_snapshot <= 0;
                    rx_snapshot <= 0;
                    fifo_ok <= 0;
                end
                LOAD: begin
                    load_seen <= 1;
                    if (!writable) host_err <= 1;
                    else if (count == 5) begin
                        count <= 0;
                        staging <= 0;
                    end else begin
                        staging <= {data,staging[19:4]};
                        count <= count + 1'b1;
                    end
                end
                TX_LO: if (tx_writable) tx_o[3:0] <= data; else host_err <= 1;
                TX_HI: if (tx_writable) tx_o[7:4] <= data; else host_err <= 1;
                START: if (!writable || count != 0) host_err <= 1;
                FIFO: begin
                    // Leave a failed RX pop's snapshot intact. Allow draining
                    // committed bytes even after a core fault or host error.
                    case (data)
                        // Opt in before the first LOAD nibble. Old loaders still
                        // fault on word 65. Page 15 acknowledges a legal opt-in.
                        EXTEND: begin
                            if (writable && !load_seen) begin
                                extended_o <= 1;
                                fifo_ok <= 1;
                                page <= 15;
                            end else host_err <= 1;
                        end
                        TX_PUSH: begin
                            fifo_ok <= tx_writable && tx_ready_i;
                            page <= 15;
                        end
                        RX_POP: begin
                            fifo_ok <= rx_valid_i;
                            if (rx_valid_i) rx_snapshot <= rx_head_i;
                            page <= 15;
                        end
                        default: host_err <= 1;
                    endcase
                end
                default: host_err <= 1;
            endcase
        end
    end

    // Live readback. Read a multi-nibble result after the core stops.
    reg [6:0] reply;
    always @* begin
        case (page)
            1:  reply = pc_i;
            2:  reply = {3'b0,rx_i[3:0]};
            3:  reply = {3'b0,rx_i[7:4]};
            4:  reply = {3'b0,elapsed_i[3:0]};
            5:  reply = {3'b0,elapsed_i[7:4]};
            6:  reply = {3'b0,elapsed_i[11:8]};
            7:  reply = {3'b0,elapsed_i[15:12]};
            8:  reply = {3'b0,elapsed_i[19:16]};
            9:  reply = {3'b0,elapsed_i[23:20]};
            10: reply = {4'b0,count};
            11, 12: reply = {3'b0,level_snapshot};
            13: reply = {3'b0,rx_snapshot[3:0]};
            14: reply = {3'b0,rx_snapshot[7:4]};
            15: reply = {6'b0,fifo_ok};
            default: reply = {busy_i,done_i,host_err,fault_i};
        endcase
    end
    assign uo_out = {ack,reply};
endmodule
`default_nettype wire
