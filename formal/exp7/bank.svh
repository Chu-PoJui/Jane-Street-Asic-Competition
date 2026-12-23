// SPDX-License-Identifier: Apache-2.0
// Inside the enabled "banks" generate block. Shadow one arbitrary address,
// including the high bank. Initial array contents are never constrained.
(* anyconst *) reg [6:0] f_addr;
reg [23:0] f_shadow;
wire [23:0] f_slot = f_addr[6] ? upper[f_addr[5:0]] : lower[f_addr[5:0]];
always @(posedge clk)
    if (append && words[6:0] == f_addr) f_shadow <= word_i;
always @* if (f_live) begin
    if (busy_o) fetch_address: assert ((pc[6] ? hi_addr : lo_addr) == pc[5:0]);
    if ({1'b0,f_addr} < words) begin
        word_intact: assert (f_slot == f_shadow);
        if (busy_o && f_addr == pc) fetch_word: assert (ins == f_shadow);
    end
end
