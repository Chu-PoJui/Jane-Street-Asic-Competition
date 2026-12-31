# PinSeq24 experiment 2 · I²C on the FIFO8 chip

Can the routed design run a new, bidirectional protocol without modifying the chip? This experiment uses the [11f43e7 netlist](https://github.com/Chu-PoJui/Jane-Street-Asic-Competition/actions/runs/50717265261), the existing 24-bit ISA and the existing two 8-byte FIFOs. Only the program, software and verification files change.

![Gate-level trace of UART, SPI, a combined I2C transfer and UART after a single hardware reset](i2c-demo.svg)

The [reload demo](../test/demo_reload.py) makes a single hardware reset. It sends UART 0x55, transmits 0x9F over SPI mode 0 and uses the SPI reply 0x10 as an I²C register pointer. The target at 0x50 returns 0xAB and 0xCD. The last UART transfer sends 0xA5, exercising push-pull again after open drain. A host CLEAR precedes each load. The bench changes the simulated peer as it switches programs. On a board, isolate inactive devices before switching the same pins between protocols.

## Try a register read

Use Python with the test requirements installed. Run from the project root.

```sh
python3 tools/i2c24.py write_read --address 0x50 --read 2 --khz 400 -o /tmp/reg.asm
python3 tools/asm24.py /tmp/reg.asm -o /tmp/reg.bin
python3 test/check_i2c_images.py
(cd test && make -B COCOTB_TEST_FILTER=i2c && python3 -m cocotb_tools.check_results results.xml)
(cd test && make -B COCOTB_TEST_MODULES=demo_reload && python3 -m cocotb_tools.check_results results.xml)
```

| Mode | Example | TX input before START | Read count | Words | Bytes |
|---|---|---|---|---:|---:|
| write | [100 kHz](../programs/i2c_write_100.asm) | 0 to 8 bytes | 0 | 32 | 96 |
| read | [400 kHz](../programs/i2c_read_400.asm) | Empty | 1 to 8 | 43 | 129 |
| write_read | [400 kHz](../programs/i2c_write_read_400.asm) | Normally 1 to 8 bytes | 1 to 8 | 64 | 192 |

Choose an unshifted 7-bit address between 0x08 and 0x77. Supply `--read N` for either mode with a read phase. Choose `--khz 100` or `--khz 400` for a nominal 60 MHz reference. The address and read length live in the program. Data bytes and the register pointer come from the TX FIFO. An empty write phase sends only the write address. A combined transfer uses a repeated START with no intervening STOP.

### Host sequence

1. Connect P0 to SDA and P1 to SCL. Use separate external pull-ups and a compatible open-drain target. The other six pins are released. Use the [host handshake](info.md) for every command.
2. Issue CLEAR, then LOAD six nibbles per word, least significant first. A binary image holds three little-endian bytes per instruction. Enqueue only the write payload using [FifoHost](../tools/fifo_host.py). In the example, enqueue 0x10 once.
3. Issue START once. Leave both FIFOs alone while BUSY. Check live status with command 0 and impose a host-side deadline. A WAIT budget applies to one wait, not to the entire transaction.
4. On DONE with no host or core error, read the **live RX register** via command 6 pages 2 and 3. Value 1 indicates success under the bus assumptions below. Value 0 indicates a target NACK. A NACK takes the STOP path and can leave unsent TX bytes. No target NACK is flagged for the controller's intentional final NACK.
5. On success require an empty TX FIFO and exactly the requested RX count on pages 11 and 12. Pop the response bytes in order. Treat any mismatch as an error. After a failure, inspect the fault and FIFO state before CLEAR, which also erases the loaded program and both queues.

For the example the bus carries START, 0xA0, ACK, 0x10, ACK, repeated START, 0xA1, ACK, 0xAB, ACK, 0xCD, NACK, STOP. Only 0xAB and 0xCD go to the RX FIFO.

## Fitting the combined transaction into 64 words

The core has one loop counter. COUNT and LOOP sequence the eight bits of each byte. For a read of N bytes, the generator then needs N−1 ACK bits and one NACK bit. After the read address it loads `1 << (8-N)` into the free TX shift register. Each ninth clock shifts one bit onto SDA, MSB first. The two-byte example shifts 0 then 1 from 0x40. This leaves the entire RX FIFO available for payload. The program samples the bus to detect its released final NACK. The RXSPACE branch bounds the loop to eight bytes when the host leaves the queues alone.

A target NACK can only occur before any receive bits. START clears the live RX register, so the NACK path leaves zero there. The success path writes one after pushing the last byte. This keeps the status separate from payload even if the last data byte equals 0 or 1.

### Cycle accounting

| Nominal rate | SCL low | SCL high | Period | Low / high at 60 MHz |
|---|---:|---:|---:|---|
| 100 kHz | 320 | 280 | 600 clocks | 5.333 / 4.667 µs |
| 400 kHz | 90 | 60 | 150 clocks | 1.500 / 1.000 µs |

The generator delays controller data changes until 20 clocks after the falling edge. On an ideal bus, SCL release to the first matching WAIT costs three clocks including input synchronization. At 400 kHz the normal transmit high phase costs 3 + 56 + 1 = 60 clocks including LOOP. The write ACK uses 3 + 53 + 4 = 60 with both branches, PULL and COUNT. The receive path issues SHIN halfway through the high interval. START, repeated START and STOP have separate setup and hold intervals. Each SCL release waits for the actual synchronized high, so target stretching adds to the low phase.

Timing reference is [NXP UM10204, revision 7, section 6](https://www.nxp.com/docs/en/user-guide/UM10204.pdf). The testbench period is 16,666 ps. Rates above use nominal 60 MHz. For measurements compare integer clocks. Pull-up RC, input thresholds, pad skew, spike filtering, metastability and board delays require physical characterization.

### Failure boundaries

The default timeout is 60,000 clocks per WAIT, nominally 1 ms. Set `--timeout` between 4 and 65,536 clocks to suit the peer and line rise time. A timeout sets core fault 4 and releases the outputs. A held line can prevent a physical STOP. Check bus idle before retrying. No automatic bus clear or multi-controller arbitration is implemented.

This program assumes a single controller, SDA and SCL fed back to the inputs, and a target that releases SDA for controller ACK/NACK. A target pulling SDA low over the final NACK could cause extra read clocks up to FIFO capacity. The final SDA wait catches a persistent low. An intermittent electrical fault can still escape status detection. Never treat a timeout or unexpected byte count as valid read data. The combined image occupies all 64 words.

## Reproduce on the same physical design

Use the original submission's Verilog netlist and matching CMOS5L PDK. With PDK_ROOT set and GTKWave's fst2vcd on PATH, run the following commands in an independent checkout. Keep the two runs on the same simulator version and test selection.

```sh
cd test
# Copy tt_submission/tt_um_pj_pinseq24.v here as gate_level_netlist.v first.
make -B && python3 -m cocotb_tools.check_results results.xml && cp tb.fst /tmp/pinseq-rtl.fst
make -B GATES=yes && python3 -m cocotb_tools.check_results results.xml
python3 ../tools/compare_pads.py /tmp/pinseq-rtl.fst tb.fst
```

Experiment 2 added five I²C cases to the previous 15 tests. See the [current regression](../test/README.md). The bus model resolves wired-AND inputs, changes target data 24 clocks after SCL falls and checks sensed wire edges, ACK ownership, bit timing, both queues and fault recovery. It exercises target NACK at write address, data and read address, stretching at multiple positions, an occupied SDA, stuck SCL, and all eight read lengths. A separate static sweep assembles 3,808 address, speed and length configurations. Static assembly does not exercise the wires.

For the single-reset demo add `COCOTB_TEST_MODULES=demo_reload` to both make invocations. The trace comparison includes timestamps, enable, host traffic and GPIO values at every falling edge outside reset. It checks those stimuli only. The gate simulation uses functional standard-cell models without SDF. Use the archived static timing reports for corner timing. No new layout or workload-specific power estimate is implied.

AI assistance was used to generate and review the microprograms, build the target model, run the RTL and netlist checks, compare traces and prepare this note.
