// SPDX-License-Identifier: Apache-2.0
// Only used by formal/fifo8.ys. This shift history is independent of the
// circular RAM addressing. Every valid slot must match its insertion rank.
reg checked = 0;
reg [3:0] size;
reg [63:0] history;
wire remove_head = pop_i && (size != 0);
wire append_tail = push_i && (size < 8 || remove_head);
always @(posedge clk) begin
    if (!rst_n || clear_i) begin
        checked <= 1;
        size <= 0;
    end else begin
        if (append_tail) history <= {history[55:0],data_i};
        if (append_tail && !remove_head) size <= size + 1;
        if (remove_head && !append_tail) size <= size - 1;
    end
end
always @* if (checked) begin
    assert (size <= 8);
    assert (level_o == size);
    assert (valid_o == (size != 0));
    assert (ready_o == (size < 8 || pop_i));
    if (size == 0) assert (data_o == 0);
end
for (genvar n = 0; n < 8; n = n+1) begin : age
    wire [2:0] slot = wp[2:0] - 3'd1 - n[2:0];
    always @* if (checked) begin
        if (size > n) assert (mem[slot] == history[8*n +: 8]);
        if (size == n+1) assert (data_o == history[8*n +: 8]);
    end
end
