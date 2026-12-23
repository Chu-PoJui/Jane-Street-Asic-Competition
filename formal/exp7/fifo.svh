// SPDX-License-Identifier: Apache-2.0
// Complement the independent, pre-existing FIFO history proof in fifo8.ys.
reg f_live = 0;
always @(posedge clk) f_live <= 1;
always @* if (!f_live) assume (!rst_n);
wire f_pop = pop_i && level_o != 0;
wire f_push = push_i && (level_o < 8 || f_pop);
always @* if (f_live) begin
    level_range: assert (level_o <= 8);
    fifo_valid: assert (valid_o == (level_o != 0));
    full_exchange: assert (ready_o == (level_o != 8 || pop_i));
    if (rst_n && !clear_i) begin
        replace_full: cover (level_o == 8 && push_i && pop_i && ready_o && data_i != data_o);
        refuse_full: cover (level_o == 8 && push_i && !pop_i && !ready_o);
        empty_exchange: cover (level_o == 0 && push_i && pop_i && !valid_o);
        wrap_write: cover (wp == 15 && f_push);
    end
end
always @(posedge clk) if (f_live) begin
    if ($past(!rst_n || clear_i))
        flushed: assert (!level_o && !valid_o && ready_o && !data_o);
    else begin
        conservation: assert (level_o == $past(level_o) + $past(f_push) - $past(f_pop));
        if ($past(valid_o && !pop_i)) head_held: assert (data_o == $past(data_o));
        if ($past(f_push && (level_o == 0 || (level_o == 1 && f_pop))))
            new_head: assert (data_o == $past(data_i));
    end
end
