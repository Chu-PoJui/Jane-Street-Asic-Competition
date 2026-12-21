## How it works

PinSeq24 executes up to 128 user-loaded 24-bit instructions. Reset and command 5 restore the 64-word legacy limit. Eight independent bidirectional pins support push-pull and open-drain signaling. A 16-bit counter controls output durations or wait timeouts. Two flip-flops synchronize each input. A matched WAIT can save a timestamp or compute the difference from a previous timestamp. Pulse widths are measured in synchronized clock cycles. Independent 8-byte transmit and receive FIFOs let the host service a running program.

The host places a command on ui[6:4] and data on ui[3:0]. Set both before toggling REQ on ui[7]. Keep them unchanged until ACK on uo[7] matches REQ. Send only one request at a time. Allow the reply to settle before sampling it. Commands execute on the chip clock. ACK means the request was consumed. Inspect the status bits for success.

- Command 0 selects live status. Bits 6, 5 and 4 report busy, done and host error. Bits 3 to 0 hold the core fault code.
- Command 1 appends a four-bit digit. Send six digits per instruction, least significant first.
- Commands 2 and 3 set the low and high digits of the TX staging byte, even during execution. Neither command enqueues a byte.
- Command 4 starts at word zero with the staged TX byte and preserves both queues. Command 5 stops execution, clears errors and both queues, releases pins and invalidates the program.
- Command 6 selects a read page. Page 0 returns status, 1 returns the seven-bit PC, 2 and 3 return RX, 4 through 9 return elapsed cycles and 10 returns the partial digit count. Pages 11 and 12 sample TX and RX occupancy from 0 to 8. Pages 13 and 14 read the low and high digits of the last successful RX pop. Page 15 holds the last successful extension request or the latest FIFO operation result.
- Command 7 with data 1 enqueues the staged TX byte. Data 2 pops one RX byte into a stable snapshot. A reply of 1 means success. A reply of 0 means no transfer. Select command 0 to resume live status.
- Command 7 with data 3 selects 128 words before the first load digit. Require reply 1. A late request sets host error. In legacy mode a 65th word raises fault 8. In extended mode the 129th word raises that fault.

Other command 7 values, a partial instruction at start, and LOAD or START while busy set host error. The core uses PULL to take a TX byte and PUSH to queue the RX register. Empty PULL and full PUSH report faults 9 and 10. The optional WAIT operand requests a bounded wait using the same timeout as GPIO events. Fault 4 reports timeout. Drain any RX data before clearing and reloading.

## How to test

Keep REQ low during active-low reset. Select the project, supply a clock and hold reset across several rising edges. Release reset and check that ACK and status are zero. Reload after power loss or deselection.

Use command 5, then load words 0x28080B, 0x100802 and 0x000001 in that order. Each digit needs a separate command 1 handshake. The first word uses the digits B, 0, 8, 0, 8, 2. Send command 4 and observe GPIO 0. One rising edge after start is accepted, the pin drives high for four cycles, then low for three cycles. HALT keeps the pin low and asserts done. Command 5 releases all pins.

For a FIFO test, clear and load words 0x6C00A5, 0x900000 and 0x000000. Start once and wait for done. Command 6 with data 12 should return 1. Command 7 with data 2 should return 1. Read pages 13 and 14 to obtain 5 and 10, the two digits of 0xA5. A second pop should return 0.

## External hardware

A host drives the eight input pins and samples the eight outputs. Connect a logic analyzer to the bidirectional pins. Match the program's direction settings to the attached hardware. Open-drain outputs require external pull-ups. Use a common ground and compatible I/O levels.
