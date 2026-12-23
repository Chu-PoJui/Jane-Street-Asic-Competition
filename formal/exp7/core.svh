// SPDX-License-Identifier: Apache-2.0
// Monitor inside the unmodified banked core. One step is one rising edge.
// Only the first sampled reset is constrained. All other inputs are free.
reg f_live = 0;
always @(posedge clk) f_live <= 1;
always @* if (!f_live) assume (!rst_n);

wire f_exec = state == ISSUE || state == EVENT;
wire f_room = {1'b0, pc} + 8'd1 < words;
wire f_wrap = start_valid && stamp == tstart;
wire f_gpio_wait = op == WAIT_EVT && cap_sel != 3 && (cap_sel != 2 || start_valid);
wire f_queue_wait = (op == PULL || op == PUSH) && ins[0] && ins[18:1] == 0;
wire f_test = f_exec && f_room && !f_wrap && (f_gpio_wait || f_queue_wait);
wire f_edge = (sync_q[p] != prev_q[p]);
wire f_match = event_sel[1] ? f_edge && (sync_q[p] != event_sel[0]) :
                              sync_q[p] == event_sel[0];
wire f_ready = op == WAIT_EVT ? f_match : (op == PULL ? tx_valid_i : rx_ready_i);
// Count samples including the current one. TMO 65536 must not alias zero.
wire [16:0] f_left = state == ISSUE ? {1'b0, timeout_m1} + 17'd1 : {1'b0, remaining};
wire [15:0] f_delay = op == DELAY ? ins[15:0] :
    (op == SETIO || op == OUTM || op == DIRM || op == ODM) ? {13'd0, ins[2:0]} :
    (op == PIN || op == SHOUT || op == SHIN || op == WAIT_EVT) ? {4'd0, ins[11:0]} : 0;
wire f_normal = rst_n && !clear_i && trap == F_NONE;
wire f_append = state == IDLE && load_i && !start_i &&
                words < (extended_i ? 8'd128 : 8'd64);

always @* begin
    if (!rst_n) reset_pads: assert (pin_oe == 0);
    if (f_live) begin
        state_domain: assert (state <= FAULT);
        capacity: assert (words <= 128);
        live_pc: assert (words == 0 ? pc == 0 && !busy_o : {1'b0,pc} < words);
        done_idle: assert (!done_o || state == IDLE);
        fault_state: assert ((state == FAULT) == (fault_o != F_NONE));
        if (state == FAULT) fault_safe: assert (!busy_o && !done_o && !tx_pop_o && !rx_push_o && !pin_oe);
        if (state == HOLD || state == EVENT) stall_ok: assert (remaining != 0 && f_room);
        if (state == EVENT) wait_opcode: assert (f_gpio_wait || f_queue_wait);
        if (state == EVENT) wait_budget: assert (remaining <= timeout_m1);
        if (busy_o && f_wrap) wrap_priority: assert (trap == F_WRAP);
        pad_value: assert (pin_o == (val & ~od));
        pad_enable_exact: assert (pad_enable == (dir & ~(od & val)));
        od_never_high: assert ((pin_oe & pin_o & od) == 0);
        od_release: assert ((pin_oe & od & val) == 0);
        tx_safe: assert (!tx_pop_o || (tx_valid_i && op == PULL && f_exec));
        rx_safe: assert (!rx_push_o || (rx_ready_i && op == PUSH && f_exec));
        no_bad_transfer: assert (!(trap != F_NONE || blocked) || !(tx_pop_o || rx_push_o));
        if (state == IDLE && load_i && (start_i || words >= (extended_i ? 128 : 64)))
            load_fault: assert (trap == F_LOAD);
        if (state == IDLE && start_i && !load_i && words == 0)
            no_program: assert (trap == F_PC);
        if (f_exec && !f_wrap && !illegal && op != HALT && !jump && !f_room)
            no_falloff: assert (trap != F_NONE);
        if (f_exec && !f_wrap && !illegal && jump && {1'b0,target} >= words)
            no_bad_jump: assert (trap != F_NONE);
        if (f_exec && !f_wrap && illegal) illegal_fault: assert (trap == F_ILLEGAL);
        if (f_exec && f_room && !f_wrap && ins[18:0] == 0) begin
            if (op == PULL && !tx_valid_i) empty_fault: assert (trap == F_TX_EMPTY);
            if (op == PUSH && !rx_ready_i) full_fault: assert (trap == F_RX_FULL);
        end
        if (f_test) begin
            if (f_ready) begin
                ready_priority: assert (action && trap == F_NONE);
                transfer_once: assert (tx_pop_o == (op == PULL) && rx_push_o == (op == PUSH));
            end else begin
                no_early_commit: assert (!action && !tx_pop_o && !rx_push_o);
                timeout_exact: assert (trap == (f_left == 1 ? F_TIMEOUT : F_NONE));
            end
        end
    end
end

always @(posedge clk) if (f_live) begin
    if ($past(!rst_n || clear_i)) begin
        clean_restart: assert (state == IDLE && !words && !pc && !pin_oe && !done_o && !fault_o);
        clean_flags: assert (!start_valid && !width_valid && !cmp_valid && !remaining && timeout_m1 == 16'hffff);
    end else begin
        load_count: assert (words == $past(words) + $past(f_append));
        if ($past(trap != F_NONE)) begin
            trap_taken: assert (state == FAULT && fault_o == $past(trap) && !pin_oe);
            trap_atomic: assert (pc == $past(pc) && rx == $past(rx) && tx == $past(tx));
        end
        if ($past(state == FAULT)) sticky_fault: assert (fault_o == $past(fault_o) && pc == $past(pc));
        if ($past(busy_o) && busy_o && pc == $past(pc)) stable_fetch: assert (ins == $past(ins));
        if ($past(f_test && !f_ready && f_left > 1)) begin
            countdown: assert (state == EVENT && remaining == $past(f_left) - 1 && pc == $past(pc));
            wait_quiet: assert (rx == $past(rx) && tx == $past(tx) && pad_data == $past(pad_data) &&
                              pad_enable == $past(pad_enable));
        end
    end
    if ($past(f_normal)) begin
        if ($past(state == IDLE && start_i))
            start_zero: assert (state == ISSUE && pc == 0 && timeout_m1 == 16'hffff);
        if ($past(state == HOLD)) begin
            hold_quiet: assert (pad_data == $past(pad_data) && pad_enable == $past(pad_enable));
            if ($past(remaining) == 1) hold_retire: assert (state == ISSUE && pc == $past(pc)+1);
            else hold_step: assert (state == HOLD && pc == $past(pc) && remaining == $past(remaining)-1);
        end
        if ($past(f_exec && op == HALT)) begin
            halt_done: assert (done_o && state == IDLE);
            if (!$past(ins[0])) halt_release: assert (!pin_oe);
        end
        if ($past(action)) begin
            if ($past(f_delay) != 0)
                duration: assert (state == HOLD && remaining == $past(f_delay) && pc == $past(pc));
            else retire: assert (state == ISSUE && pc == ($past(jump) ? $past(target) : $past(pc)+1));
            if ($past(op == TMO)) timeout_program: assert (timeout_m1 == $past(ins[15:0]));
            if ($past(op == PULL)) pull_data: assert (tx == $past(tx_head_i));
            if ($past(op == OUTM)) mask_data: assert (val == (($past(val) & ~$past(mask)) | ($past(data) & $past(mask))));
            if ($past(op == DIRM)) mask_dir: assert (dir == (($past(dir) & ~$past(mask)) | ($past(data) & $past(mask))));
            if ($past(op == ODM)) mask_od: assert (od == (($past(od) & ~$past(mask)) | ($past(data) & $past(mask))));
            if ($past(op == SETIO)) setio_pair: assert (dir == $past(mask) && val == $past(data));
            if ($past(op == WAIT_EVT && cap_sel == 1))
                capture_begin: assert (start_valid && tstart == $past(stamp) && !width_valid);
            if ($past(op == WAIT_EVT && cap_sel == 2))
                capture_end: assert (!start_valid && width_valid && elapsed == $past(stamp)-$past(tstart));
        end
    end
end

// Reachability is evaluated separately from safety.
always @* if (f_live && rst_n && !clear_i) begin
    pad_drive: cover (|(pin_oe & od));
    pad_release: cover (|(dir & od & val));
    held_last: cover (state == HOLD && remaining == 1 && !trap);
    gpio_last: cover (state == EVENT && op == WAIT_EVT && remaining == 1 && action);
    pull_last: cover (state == EVENT && tx_pop_o && remaining == 1);
    push_last: cover (state == EVENT && rx_push_o && remaining == 1);
    budget_expired: cover (state == EVENT && trap == F_TIMEOUT);
    bad_branch: cover (state == ISSUE && op == BR && jump && trap == F_PC);
    measured: cover (width_valid && elapsed > 0);
    fifo_empty_trap: cover (fault_o == F_TX_EMPTY);
    fifo_full_trap: cover (fault_o == F_RX_FULL);
end
