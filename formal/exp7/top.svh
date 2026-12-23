// SPDX-License-Identifier: Apache-2.0
// Real Tiny Tapeout wrapper, host, two FIFOs and banked sequencer.
reg f_live = 0;
always @(posedge clk) f_live <= 1;
always @* begin
    if (!f_live) assume (!rst_n);
    if (!rst_n || !ena) pads_off: assert (!uio_oe);
    if (f_live) begin
        queue_bounds: assert (tx_level <= 8 && rx_level <= 8);
        host_exclusion: assert (!(start && load) && !(busy && (start || load)));
        observe_fault: assert (!fault || (!uio_oe && !busy && !done && !tx_pop && !rx_push));
        tx_available: assert (!tx_pop || tx_level != 0);
        rx_space: assert (!rx_push || rx_level < 8 || rx_pop);
        if (rst_n && ena) begin
            tx_buffered: cover (tx_level == 1);
            chip_started: cover (busy && !fault);
            recovered: cover (fault && clear);
        end
    end
end
always @(posedge clk) if (f_live) begin
    if ($past(!rst_n || !ena || clear)) begin
        reset_system: assert (!tx_level && !rx_level && !fault && !busy && !done && !pc && !uio_oe);
        reset_host: assert (!extended && !tx);
    end else begin
        tx_flow: assert (tx_level == $past(tx_level) + $past(tx_push && tx_ready) - $past(tx_pop));
        rx_flow: assert (rx_level == $past(rx_level) + $past(rx_push) - $past(rx_pop && rx_valid));
    end
end
