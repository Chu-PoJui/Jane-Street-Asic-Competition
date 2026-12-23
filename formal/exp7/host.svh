// SPDX-License-Identifier: Apache-2.0
// Check the synchronous command boundary. No protocol assumption on ui_in.
reg f_live = 0;
always @* if (!f_live) assume (!rst_n);
wire f_request = rst_n && req_sync != uo_out[7];
wire f_write = !busy_i && !fault_i && !host_err;
wire f_load = f_request && cmd == LOAD && f_write;
reg [2:0] f_count;
reg [19:0] f_digits;
always @(posedge clk) begin
    f_live <= 1;
    if (!rst_n || clear_o || (f_load && f_count == 5)) begin
        f_count <= 0;
        f_digits <= 0;
    end else if (f_load) begin
        f_digits[4*f_count +: 4] <= data;
        f_count <= f_count + 1;
    end
end
always @* if (f_live) begin
    nibble_count: assert (count <= 5 && f_count == count);
    load_started: assert (count == 0 || load_seen);
    staging_order: assert (staging == (f_digits << (4*(5-count))));
    load_sixth: assert (load_o == (f_load && f_count == 5));
    if (load_o) assembled: assert (word_o == {data, f_digits});
    start_complete: assert (start_o == (f_request && f_write && cmd == START && f_count == 0));
    clear_accepted: assert (clear_o == (f_request && cmd == CLEAR));
    if (busy_i || fault_i || host_err) protected: assert (!load_o && !start_o);
    if (!rst_n) reset_strobes: assert (!(load_o || start_o || tx_push_o || rx_pop_o || clear_o));
    sixth_load: cover (load_o && word_o == 24'h5ab123);
    partial_start: cover (f_request && f_write && cmd == START && count == 3);
    extended_load: cover (extended_o && load_o);
    drain_after_fault: cover (fault_i && rx_pop_o && rx_valid_i);
end
always @(posedge clk) if (f_live) begin
    ack_follows: assert (uo_out[7] == $past(rst_n && req_sync));
    if ($past(!rst_n || clear_o))
        host_clear: assert (!host_err && !load_seen && !count && !extended_o && !fifo_ok && !tx_o);
    else begin
        if ($past(load_seen)) mode_locked: assert (load_seen && extended_o == $past(extended_o));
        if ($past(host_err)) sticky_error: assert (host_err);
        if ($past(f_request && cmd == START && count != 0)) partial_error: assert (host_err);
        if ($past(rx_pop_o)) begin
            pop_result: assert (fifo_ok == $past(rx_valid_i));
            snapshot: assert (rx_snapshot == ($past(rx_valid_i) ? $past(rx_head_i) : $past(rx_snapshot)));
        end
        if ($past(tx_push_o)) push_result: assert (fifo_ok == $past(tx_ready_i));
    end
end
