// SPDX-License-Identifier: Apache-2.0
// Induction invariants, never assumptions. Inductive proof covers long waits
// without unrolling the program for 65,536 cycles.
wire [16:0] f_fall = f_width + 17'd20;
wire [6:0] f_out = f_width < 60 ? 7'd6 : f_width < 120 ? 7'd9 : 7'd13;
always @* if (f_tick > 0 && f_tick <= f_fall + 11) begin
    loaded: assert (words == (f_tick <= 17 ? f_tick - 1 : 16));
    timer: assert (stamp == f_tick - 1 && timeout_m1 == 16'hffff);
    pipeline: assert (ff1[0] == (f_tick >= 21 && f_tick <= f_fall) &&
                      sync_q[0] == (f_tick >= 22 && f_tick <= f_fall + 1) &&
                      prev_q[0] == (f_tick >= 23 && f_tick <= f_fall + 2));
    capture: assert (start_valid == (f_tick >= 23 && f_tick <= f_fall + 2));
    if (start_valid) origin: assert (tstart == 21);
    width_ready: assert (width_valid == (f_tick >= f_fall + 3));
    pad_config: assert (od == 0 && val == pin_o && dir == pin_oe);
    if (f_tick <= 17) idle_load: assert (state == IDLE && pc == 0);
    else if (f_tick <= 20) startup: assert (state == ISSUE && pc == f_tick-18);
    else if (f_tick <= 22)
        await_rise: assert (state == EVENT && pc == 2 && remaining == 65536-(f_tick-20));
    else if (f_tick == 23) start_fall: assert (state == ISSUE && pc == 3);
    else if (f_tick <= f_fall+2)
        await_fall: assert (state == EVENT && pc == 3 && remaining == 65536-(f_tick-23));
    else if (f_tick == f_fall+3) cmp_long: assert (state == ISSUE && pc == 4);
    else if (f_tick == f_fall+4) balance: assert (state == ISSUE && pc == (f_width < 120 ? 5 : 12));
    else if (f_tick == f_fall+5) set_high: assert (state == ISSUE && pc == f_out);
    else if (f_tick <= f_fall+8)
        hold_high: assert (state == HOLD && pc == f_out && remaining == f_fall+9-f_tick);
    else if (f_tick == f_fall+9) set_low: assert (state == ISSUE && pc == f_out+1);
    else if (f_tick == f_fall+10) back: assert (state == ISSUE && pc == f_out+2);
    else rearmed: assert (state == ISSUE && pc == 2);
end
