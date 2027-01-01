# PinSeq24

**A cycle-deterministic programmable protocol engine with timing-aware verification**

PinSeq24 is an open-source digital ASIC for the Jane Street Protocol Emulator ASIC Competition. A compact 24-bit ISA combines atomic GPIO operations, cycle delays, event waits, shifts, bounded loops, FIFO streaming and timestamp capture. Programs are loaded after fabrication, so different protocols, conditional responses and deliberately abnormal waveforms can use the same hardware. Timing contracts, independent protocol monitors, formal proofs and physical implementation are part of the design.

**[Try a custom handshake](#add-a-new-protocol-without-touching-rtl)** · [Run the tests](test/README.md) · [Browse verified build evidence](docs/reviewed-build.md)

![PinSeq24 architecture](docs/figures/architecture.svg)

## At a glance

| Hardware | Implementation |
| --- | --- |
| Process / footprint | IHP 130 nm SG13CMOS5L · Tiny Tapeout 8×4 tiles |
| Clock | 60 MHz target, 16.666 ns STA period |
| ISA / program store | 24-bit instructions · 128 words (384 bytes), two banks · legacy 64-word mode |
| Data interface | Two independent 8-byte TX/RX FIFOs; 8-bit shift registers |
| External pins | 8 bidirectional program GPIO; 8 host inputs and 8 host outputs |
| Timing and events | Duration fields, WAIT, timeout, 24-bit timestamp capture, compare/branch |
| Physical baseline | 436,528 µm² standard-cell area; SS setup +0.415 ns, FF hold +0.107 ns; zero reported setup, hold, fanout, slew and capacitance violations |

[Architecture and cycle contract](docs/architecture.md) · [ISA reference](docs/isa.md) · [Physical design and PPA](docs/physical-design.md)

### Demonstrated capabilities

- **Cycle-deterministic execution and event-driven response.** A single 16-word program classifies input pulses and drives one of three outputs, five clocks after the first sampled falling edge. A timing-aware assembler balances paths and accounts for loop overhead. [Responder](docs/responder.md) · [Timed assembly](docs/timing24.md)
- **Protocol flexibility on frozen hardware.** New microprograms implement additional line codes, buses, scan chains and a custom handshake. A 102-word integrated image executes 16,384 transfers with 10,899 protocol changes from one START. External pulses select the protocol and the host services the FIFOs. [Extensibility](docs/exp8.md) · [Stress test](docs/exp11.md)
- **Verification-oriented programming.** Inject malformed timings, extra/missing clocks and corrupt data; test fault detection and recovery with independent pin-level checkers. Formal induction, mutation controls and targeted RTL/gate comparison complement nominal protocol tests. [Fault injection](docs/spi-faults.md) · [Verification](docs/verification.md)

## Protocol demonstrations

| Protocol / program | Demonstrated role |
| --- | --- |
| UART | [TX](programs/uart_tx_fifo.asm), [RX](programs/uart_rx_fifo.asm), 8N1; software sampling and [training-based adaptation](docs/exp10.md) |
| SPI | [Controller, modes 0–3](programs/spi_modes.asm); full-duplex transfer and external mode selection |
| I²C | [Controller](docs/i2c.md), 100/400 kHz examples, write/read/repeated start, ACK/NACK and clock stretching |
| WS2812B | [LED transmitter](programs/ws2812_legacy.tasm), two timing profiles |
| 1-Wire | [Controller READ ROM](programs/onewire_read_rom.asm), open-drain and missing-device timeout |
| JTAG | [Controller scan](programs/jtag_scan.asm), 16 starting TAP states |
| Custom digital protocols | [Handshake](programs/custom_handshake.asm), [pulse-width responder](programs/responder.asm) |
| Heterogeneous exchange | [UART ↔ SPI bridge](programs/uart_spi_bridge.tasm), [sequential UART/SPI/I²C dispatcher](programs/mix11.asm) |

These are digital protocol demonstrations with simulated peers. The chip executes one program at a time, using the same programmable pins. The host loads code, supplies payloads and retrieves results; it does not generate protocol edges during an autonomous burst. Longer streams can need host FIFO service.

## Get started

Use Linux or WSL with Python 3.10+, GNU Make, and Icarus Verilog. Matching Icarus 13 compiler/runtime are required for the pinned functional gate replay.

```bash
python3 -m venv test/.venv
source test/.venv/bin/activate
python3 -m pip install -r test/requirements.txt

# Assemble a simple four-cycle GPIO pulse
python3 tools/asm24.py programs/duration.asm -o /tmp/duration.bin

# Exercise the actual RTL top via the same blocking host-loader API
python3 test/check_host_loader.py

# Run the ordinary RTL regression
(cd test && make -B && python3 -m cocotb_tools.check_results results.xml)
```

The [host guide](docs/bringup.md) documents REQ/ACK transactions, program loading, FIFO access, the portable [Python loader](host/pinseq_host.py) and a planned RP2350 MicroPython [board adapter](host/ttboard_adapter.py). The loader is tested in simulation; board bring-up remains to be performed after fabrication.

### Add a new protocol without touching RTL

The assembler emits three little-endian bytes for each word. For a custom four-bit request/acknowledge bus, generate a new eight-symbol transaction and assemble it:

```bash
python3 tools/custom8.py 938f1c6a --setup 4 > /tmp/custom.asm
python3 tools/asm24.py /tmp/custom.asm -o /tmp/custom.bin
python3 test/try_custom.py /tmp/custom.bin 938f1c6a --setup 4
```

Expect `PASS | 53 words | symbols=938f1c6a | setup>=4 clocks | RX=0x96`. The last command loads that exact binary through the host interface into the top-level RTL. A simulated peer checks data and REQ timing and returns one bit per handshake. Python and Icarus suffice. To try a different transfer, replace `938f1c6a` with `cafebabe` and use `--setup 6` in both commands that take these arguments. [More examples and a negative control](test/README.md).

Change the symbols, setup time or program, reload the image and attach a compatible peer. See [Experiment 8](docs/exp8.md) for the corresponding test and expected behavior. For instructions that schedule edge timing automatically, use [timing24.py](tools/timing24.py) and [its contract syntax](docs/timing24.md). Opcode definitions, binary fields and fault behavior are documented in the [ISA](docs/isa.md).

### Waveform learning and replay (Experiment 13)

With the released hardware unchanged, the engine can sample an unfamiliar one-wire waveform into the eight-byte RX FIFO. A host-side generator compiles those captured bytes into a timed replay image. At D=2, unrolled code captures one sample every two clocks; at D>=3, a 15-word loop compensates FIFO/control overhead. See [the finite-window experiment](docs/exp13.md) for reproducible results and aliasing limits.

### Adaptive capture and replay compression (Experiment 14)

For a repeatable, trigger-aligned source, the host interleaves captures to reconstruct a 256-clock window. It then selects the fewest fresh triggers that meet the error and memory budgets. Seven additional waveforms fit in 128 words when the compiler accounts for the clock cost of loops. See the [experiment and limits](docs/exp14.md) and [five-word replay program](programs/replay14.asm).

### Learn, classify and respond (Experiment 15)

A 21-clock input initially produces an unknown response on P7. Retraining on shifted pulse widths maps that same input to P1. The host fits unlabeled widths and compiles a balanced decision tree. After START the chip measures each high time, emits a four-clock reply and rearms with no host transactions. Try the [editable training data](programs/widths15.json) and [lab](docs/exp15.md).

### Detect a substituted pulse (Experiment 16)

A valid width can still convey the wrong symbol. With a cooperating transmitter, a long sync pulse and a second width let the same engine detect all 72 tested single-symbol substitutions. Clean messages take about four times as long. See the [trade-off and counterexamples](docs/exp16.md) and [receiver program](programs/pair16.asm).

### Retry a command and observe its effects (Experiments 17–19)

What happens when a valid command arrives but the reply goes missing? Two simulated PinSeq24 instances run different programs on the same RTL. The transmitter retries autonomously. The receiver can write a status bar to a modeled shift register. [Run the lab](docs/exp17.md) to compare ACKs with actual writes and select one of 16 measured output schedules.

## Verification and reproducibility

| Evidence | Reference result |
| --- | --- |
| Formal | 118 named assertions, 23 reached covers, eight mutation counterexamples; separate FIFO history proof |
| SPI fault detection | 2,472 distinct cases; all exposed by the combined checker and paired diagnostic stimuli |
| Adaptive receive / bridge | 5,256 clean adaptive frames; 294 paired functional gate frames, 218,291 sampled cycles, zero port differences |
| Multi-protocol stress | 21,897,165 sampled cycles in one long RTL stress run; 205,764 targeted paired gate cycles, zero port differences |
| Workload energy | 102 vs 119 words; paired SPI traces identical, TT estimated energy 54.615 vs 57.635 nJ per payload byte |

The [verification guide](docs/verification.md) contains commands and explicit proof/test scope. The [Experiment 0–19 index](docs/experiments.md) describes the research progression and links each lab's program, checker, results and limitations. [Compact reference evidence](docs/evidence/README.md) preserves selected tables.

A passing fault campaign confirms the expected outcomes, including deliberately silent data errors where applicable. Functional gate replay is sampled digital comparison without SDF. The power numbers are activity-based estimates from a fixed routed design and nominal extracted parasitics, not measured silicon power.

## Physical implementation

The [reviewed build](docs/reviewed-build.md) records the exact GDS, test results and checksums for ac902572. The earlier engineering baseline is [b497bc56](https://github.com/Chu-PoJui/Jane-Street-Asic-Competition/commit/b497bc56e10a69623372e6d60099db2ba86f58f8):

- [GDS, GL and hosted precheck](https://github.com/Chu-PoJui/Jane-Street-Asic-Competition/actions/runs/52707296154) — passing baseline jobs.
- [Fresh Exp 12 RTL and power](https://github.com/Chu-PoJui/Jane-Street-Asic-Competition/actions/runs/52707296052) — passing baseline experiment jobs.
- [Timing, PPA and flow changes](docs/physical-design.md) — all reported PVT corners, custom SDC and clock-tree/repair settings.

Use the GDS workflow matching the revision selected for evaluation. See [release preparation](docs/submission.md).

## Documentation map

| Topic | Start here |
| --- | --- |
| Microarchitecture and execution | [Architecture](docs/architecture.md) |
| Opcode encodings, timing and fault codes | [ISA](docs/isa.md) |
| Pins, host loader and board bring-up | [Host guide](docs/bringup.md) · [Tiny Tapeout datasheet](docs/info.md) |
| Research methods and experiment results | [Experiment index](docs/experiments.md) |
| Reproduction, coverage and AI use | [Verification](docs/verification.md) |
| Layout, timing constraints and power | [Physical design](docs/physical-design.md) |
| Submission release and evidence checklist | [Submission](docs/submission.md) |

## Limitations

- Pre-silicon only: no fabricated-chip, board interoperability, power or real pad timing measurements.
- Asynchronous pin edges are synchronized and quantized to cycles. Input pulses shorter than the sampling interval may be missed; metastability and analog behavior are not verified by digital simulations.
- One engine with sequential execution and finite program/data storage. The demonstrated roles and timing rates are not protocol certification or all possible devices and modes.
- Open-drain buses require external pull-ups and compatible signal levels. A stalled FIFO or WAIT may time out or change transaction latency.
- Fault injection and independent test monitors exercise explicit finite matrices; they do not guarantee hardware detects arbitrary data corruption. Formal guarantees have documented assumptions.
- Functional gates use no SDF. Setup/hold and electrical checks rely on the matching physical signoff reports. Energy estimates exclude external circuitry and physical delay-induced glitches.

## License and project context

This project is an entry for the [Jane Street Protocol Emulator ASIC Competition](https://blog.janestreet.com/protocol-emulator-asic-competition/) using the [Tiny Tapeout](https://tinytapeout.com/) IHP template. Project RTL, original code and documentation are provided under the repository's [Apache License 2.0](LICENSE); third-party tools and PDK materials retain their own licenses. AI assistance and verification boundaries are described in [verification.md](docs/verification.md#ai-use-and-confidence).
