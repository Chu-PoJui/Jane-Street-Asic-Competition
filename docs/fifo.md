# PinSeq24 streaming I/O

The host can preload eight TX bytes and collect eight RX bytes per run without servicing the port during the transfer. For longer streams the host can also fill TX and drain RX during execution. The 24-bit instruction width, chip clock and Tiny Tapeout pinout are unchanged. Load up to 64 words by default or [enable 128 words](imem128.md).

## First run

From the project root, assemble a UART transmitter and run its pin-level test in the Python environment with the test requirements installed.

```sh
python3 tools/asm24.py programs/uart_tx_fifo.asm -o /tmp/uart_tx_fifo.bin
(cd test && make -B COCOTB_TEST_FILTER=uart_fifo_gapless_tx)
```

The binary holds three little-endian bytes per word. Send each byte's low nibble first. In the cocotb testbench, the same transfer takes the following steps.

```python
h = await setup(dut)
await h.program(image("uart_tx_fifo"))  # CLEAR first, then load all words
q = FifoHost(h.send)
for value in b"PinSeq24":
    accepted = await q.try_put(value)
    assert accepted
await h.run()  # One START for all eight frames
```

To read an RX byte, use `value = await q.try_get()`. An empty queue returns `None`. A received zero returns the integer 0. The [helper](../tools/fifo_host.py) expects an asynchronous function that completes one REQ/ACK exchange and returns the low seven reply bits. Give one caller exclusive access to this port during each multi-command operation.

## Host protocol

Follow the [REQ/ACK timing](info.md). Set command and data before toggling REQ, keep them stable until ACK matches, then sample the settled reply. A held REQ cannot repeat a transfer. All numbers below are decimal.

| Command | Data | Effect |
|---|---|---|
| 2, 3 | 0–15 | Write low, high nibble of the TX staging byte. Legal while BUSY. |
| 7 | 1 | Try to enqueue the staged byte once. Return 1 on success or 0 on rejection. |
| 7 | 2 | Try to pop RX into a stable snapshot. Return 1 on success or 0 if empty. |
| 6 | 11, 12 | Sample the TX or RX count, 0–8, immediately before the ACK edge. |
| 6 | 13, 14 | Read the low or high nibble of the most recent successful RX pop. |
| 6 | 15 | Read the latest command 7 result, including a successful extension request. |
| 0 | 0 | Reselect live status after a FIFO operation or read. |

Each FIFO request selects page 15. Command 7 with data 3 is reserved for the program memory extension. ACK records receipt of the request. The low seven bits indicate whether a byte moved. If TX is full, retry command 7 with data 1 without re-staging, provided no other caller changed the byte. An empty RX pop leaves the snapshot intact. Neither condition sets a sticky host error. A level read is advisory because the core can make progress before the next request.

START copies the staged byte to the TX shift register for legacy programs. It preserves both queues. RX pages 2 and 3 still expose the live shift register. HALT preserves queued data. A core fault or host error blocks new TX writes, but the host can still drain committed RX bytes. CLEAR flushes both queues and snapshots and invalidates the program. Reset or deselection sampled on a clock edge also clears the state. Keep REQ low across reset and reload after selection.

## Core instructions

| Assembly | Encoding | Operation |
|---|---|---|
| `PULL` | `0x880000` | Remove the oldest TX byte into the TX shift register. Fault 9 if empty. |
| `PUSH` | `0x900000` | Append a copy of the RX shift register. Fault 10 if full. |
| `PULL WAIT` | `0x880001` | Wait for data, then perform one PULL. |
| `PUSH WAIT` | `0x900001` | Wait for space, then perform one PUSH. |
| `BR TXNE label` | `0x70C000 + address` | Branch if TX has at least one byte. |
| `BR RXSPACE label` | `0x70E000 + address` | Branch if RX can accept a byte on this edge. |

A successful transfer or a branch takes one clock. Only the WAIT forms can stall. They reuse the GPIO event timeout set by `TMO n`, with 1–65536 attempts including the first one. START restores 65536. Availability on the last attempt wins. Otherwise fault 4 terminates the wait. While blocked, PC, pins and shift registers hold their values. A fault releases the outputs, leaves PC at the failed instruction and prevents that instruction's FIFO transfer. Host transfers on the same edge are independent.

Both queues use the system clock. Separate four-bit read and write pointers use three address bits plus one wrap bit. Only the pointers need reset. An empty queue exposes zero. With a simultaneous push and pop on a full queue, the reader gets the old head and the new byte takes the last slot. On an empty queue only the push succeeds. The byte becomes readable on the next edge.

## Protocol examples at 60 MHz

| Program | Pins and timing | End of transaction |
|---|---|---|
| [UART TX](../programs/uart_tx_fifo.asm) | P0, 8N1, 521 clocks/bit, about 115163 baud | Preload 1–8 bytes. Each start bit is 5210 clocks after the preceding start. The line stays high on completion. |
| [UART RX](../programs/uart_rx_fifo.asm) | P0 idle high, 8N1, synchronized sampling | Begin with RX empty. Without host reads, halt at PC 8 after eight frames. A low stop bit discards that frame and halts at PC 9. With fewer frames the wait can time out. |
| [SPI mode 0](../programs/spi_mode0_fifo.asm) | P0 SCK at 3.75 MHz, P1 MOSI, P2 MISO, P3 active-low CS, MSB first | Preload 1–8 bytes with RX empty. Keep CS low throughout the burst. Long runs require concurrent servicing. |

UART TX budgets 520 cycles for each data shift and one for LOOP. The stop bit uses 518 cycles plus BR, PULL and COUNT on the continuing path. SPI budgets eight cycles per half-period even across byte boundaries. For both transmitters the final branch ends the burst when TX is empty. An enqueue on that same empty edge is available for the next burst. SPI reports fault 10 if RX fills and the next result cannot be committed. For sustained full-duplex operation at this clock, service one TX byte and one RX byte every 128 chip cycles on average, allowing additional headroom for jitter. The test host services the long burst in simulation. Board throughput still needs measurement.

## Verification and area

Run the complete regression from the repository root using the activated test environment. The optional mapping script requires the CMOS5L PDK under `PDK_ROOT`. The proof uses Yosys 0.55 and is independent of the PDK.

```sh
(cd test && make -B && python3 -m cocotb_tools.check_results results.xml)
yowasp-yosys -s formal/fifo8.ys
bash tools/check_prelayout.sh
```

The first 15 cocotb tests include the seven original cases. All observations use external ports. New tests exercise invalid encodings, precise faults, a held request, simultaneous operations, pointer wrap, reset, deselection, timeout boundaries, UART framing and full-duplex SPI bursts of 1, 8 and 41 bytes. The 41-byte test uses seed `0x8F1F0`, checks every SCK half-period and compares both data streams to independent byte arrays.

The formal check compares one FIFO against a shift-history model after reset or clear. Temporal induction checks occupancy bounds, ready/valid, empty output, order and the contents of each live slot for arbitrary input sequences. Core instruction timing and host handshakes are exercised by simulation.

| Local pre-layout mapping | ea27ee3 | FIFO8 |
|---|---:|---:|
| Standard cells excluding Yosys metadata | 6131 | 6622 |
| D flip-flops | 1807 | 1970 |
| Cell area in square micrometres | 153898.920 | 166341.735 |

Both builds use Yosys 0.55, flattened synthesis, dfflibmap, ABC and the IHP SG13 CMOS5L typical 1.20 V 25 C standard-cell Liberty file. Area grew by 8.09% in this mapping. These are synthesis estimates. The mapped functional test has no extracted delays.

The non-main GDS workflow compares the new routed result with [ea27ee3](https://github.com/Chu-PoJui/Jane-Street-Asic-Competition/actions/runs/50666066309). Check all three timing corners, fanout, slew, capacitance, non-fill area and estimated power. Confirm the separate Tiny Tapeout precheck and gate-level jobs. A local synthesis result cannot establish routed timing or manufacturability.
