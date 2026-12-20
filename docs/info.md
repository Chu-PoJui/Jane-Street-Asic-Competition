## How it works

PinSeq24 executes up to 64 user-loaded 24-bit instructions. Eight independent bidirectional pins support push-pull and open-drain signaling. A 16-bit counter controls output durations or wait timeouts. Two flip-flops synchronize each input. A matched WAIT can save a timestamp or compute the difference from a previous timestamp. Pulse widths are measured in synchronized clock cycles.

The host places a command on ui[6:4] and data on ui[3:0]. Set both before toggling REQ on ui[7]. Keep them unchanged until ACK on uo[7] matches REQ. Send only one request at a time. Allow the reply to settle before sampling it. Commands execute on the chip clock. ACK means the request was consumed. Inspect the status bits for success.

- Command 0 selects live status. Bits 6, 5 and 4 report busy, done and host error. Bits 3 to 0 hold the core fault code.
- Command 1 appends a four-bit digit. Send six digits per instruction, least significant first.
- Commands 2 and 3 set the low and high digits of the TX byte.
- Command 4 starts execution at word zero. Command 5 stops execution, clears errors, releases pins and invalidates the program.
- Command 6 selects a read page. Page 0 returns status, 1 returns PC, 2 and 3 return RX, 4 through 9 return elapsed cycles and 10 returns the partial digit count. Read multiple digits low first after halt.
- Command 7 is reserved. A partial instruction at start or a write while busy sets host error. Clear and reload to recover.

## How to test

Keep REQ low during active-low reset. Select the project, supply a clock and hold reset across several rising edges. Release reset and check that ACK and status are zero. Reload after power loss or deselection.

Use command 5, then load words 0x28080B, 0x100802 and 0x000001 in that order. Each digit needs a separate command 1 handshake. The first word uses the digits B, 0, 8, 0, 8, 2. Send command 4 and observe GPIO 0. One rising edge after start is accepted, the pin drives high for four cycles, then low for three cycles. HALT keeps the pin low and asserts done. Command 5 releases all pins.

## External hardware

A host drives the eight input pins and samples the eight outputs. Connect a logic analyzer to the bidirectional pins. Match the program's direction settings to the attached hardware. Open-drain outputs require external pull-ups. Use a common ground and compatible I/O levels.
