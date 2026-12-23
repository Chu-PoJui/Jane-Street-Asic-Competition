// SPDX-License-Identifier: Apache-2.0
// Check the actual lower bank after each load, without initializing the RAM.
`include "rom.svh"
always @* if (f_tick > 0 && f_tick <= f_width + 31)
    fetch_index: assert (lo_addr == pc[5:0]);
wire [15:0] correct;
for (genvar n = 0; n < 16; n = n+1) begin : code
    assign correct[n] = f_tick <= n + 1 || lower[n] == image(n);
end
always @* if (f_tick <= f_width + 31) code_words: assert (&correct);
