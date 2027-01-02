# PinSeq24 · Programmable protocol emulator

PinSeq24 turns a short program into precisely timed pin activity. One 24-bit instruction engine can send a UART frame, wait for an I²C peer to release SCL, or decide how to answer an unfamiliar pulse. A host loads the program after reset. The chip controls the individual edges.

**[Try a custom bus](#add-a-new-protocol-without-touching-rtl)** · [Competition write-up](docs/competition.md) · [Architecture](docs/architecture.md) · [ISA](docs/isa.md) · [Build evidence](docs/reviewed-build.md)

![A measured 21-clock pulse selects P7 before retraining and P1 afterwards. Both replies begin six clocks after the first low sample.](docs/figures/retraining.svg)

In [Experiment 15](docs/exp15.md), the host fits bands to measured pulse widths and compiles a 27-word program. After START, the engine measures, classifies, replies and rearms on its own. Reloading a second image changes the decision for the same input. The two traces above come from [RTL case 35](docs/competition.md#read-the-trace), aligned at the falling sample.

## Add a new protocol without touching RTL

Use Linux or WSL with Python 3.10+ and Icarus Verilog (`iverilog` and `vvp`). Run from the repository root. This example uses only the Python standard library.

```bash
work=$(mktemp -d)
symbols=cafebabe
setup=6
python3 tools/custom8.py "$symbols" --setup "$setup" > "$work/custom.asm"
python3 tools/asm24.py "$work/custom.asm" -o "$work/custom.bin"
python3 test/try_custom.py "$work/custom.bin" "$symbols" --setup "$setup" --reply 0x3c
```

Expect `PASS | 53 words | symbols=cafebabe | setup>=6 clocks | RX=0x3c`.

The [generator](tools/custom8.py) puts each hex digit on P3–P0, waits six clocks and raises P4. A simulated peer acknowledges on P5 and returns one bit on P6. The last command loads the exact 159-byte binary through the RTL top's host pins, checks the handshakes and reads the reply. Change `symbols` to `938f1c6a` and `setup` to `4`, then rerun the three Python commands.

**Check the checker.** With the original `cafebabe` binary, change only the last command's `--setup` value to `5`. The peer should reject the timing even though the data still match. [Test guide](test/README.md) · [Editable assembly](programs/custom_handshake.asm) · [Binary format](docs/isa.md) · [Loading over REQ/ACK](docs/bringup.md)

## What runs where

![The host sends code and payloads to an on-chip loader. Program banks and FIFOs feed a sequencer connected to a peer through registered GPIO.](docs/figures/system.svg)

| Resource | Design choice |
| --- | --- |
| Host | Generate and assemble programs, fit calibration data, load code and service longer streams |
| Program store | Two 64 × 24-bit banks. Reset selects a 64-word limit. Enable 128 words before loading a longer image. |
| Engine | One instruction stream, bounded waits, timestamp capture, shifts, branches and atomic masked GPIO updates |
| Interface | Eight bidirectional protocol pins, eight host inputs, eight host outputs, independent 8-byte TX and RX FIFOs |
| Implementation | IHP 130 nm SG13CMOS5L, Tiny Tapeout 8×4 tiles, 60 MHz target, 16.666 ns STA constraint |

## Protocol demonstrations

| Role | Editable example and scope |
| --- | --- |
| UART | 8N1 [TX](programs/uart_tx_fifo.asm) and [RX](programs/uart_rx_fifo.asm), [sampling and adaptation](docs/exp10.md) |
| SPI controller | [Modes 0–3](programs/spi_modes.asm), full duplex, [fault injection](docs/spi-faults.md) |
| I²C controller | [100/400 kHz programs](docs/i2c.md), write, read, repeated start, ACK/NACK and clock stretching |
| Additional devices | [WS2812B output](programs/ws2812_legacy.tasm), [1-Wire READ ROM](programs/onewire_read_rom.asm), [JTAG scan](programs/jtag_scan.asm) |
| Mixed traffic | [UART ↔ SPI bridge](programs/uart_spi_bridge.tasm), [UART/SPI/I²C dispatcher](programs/mix11.asm) |
| Custom protocols | [Handshake](programs/custom_handshake.asm), [pulse responder](programs/responder.asm), [capture](programs/capture13.asm), [replay](programs/replay14.asm), [learned response](programs/respond15.tasm), [integrity check](programs/pair16.asm), [retries](programs/retry17.asm) and [indicator](programs/indicator18.asm) |

## Three results worth reproducing

1. **Change protocols within one program.** A 102-word image executed 16,384 transfers with 10,899 protocol changes from one START. External pulses selected each operation and the host serviced the FIFOs. [Stress test](docs/exp11.md)
2. **Expose a timing error that leaves data unchanged.** Stable-peer data and pin checks caught 2,088 of 2,472 injected SPI cases. Diagnostic MISO transitions exposed the remaining 384. These are testbench detections. [Coverage matrix](docs/evidence/spi4c_coverage.csv)
3. **Follow a command through to its effect.** Two simulated engines exchanged 96 seeded commands. Retries raised confirmations from 43 to 85. The receiver accepted 90 commands, including 17 more than once. A separate display model makes repeated writes visible. [Experiments 17–19](docs/exp17.md)

## Verification and implementation

The [reviewed main build](docs/reviewed-build.md) passed 50 RTL tests, 50 functional gate tests and 10 hosted prechecks. Its worst setup and hold slacks were +0.415 ns and +0.107 ns across three corners. The routed standard cells occupy 436,528 µm². The [formal campaign](docs/formal7.md) proved 118 named assertions under stated assumptions, reached 23 covers and caught eight mutations.

| Goal | Start here |
| --- | --- |
| Inspect the machine | [Architecture and datapath](docs/architecture.md) · [ISA](docs/isa.md) · [Timing-aware assembly](docs/timing24.md) |
| Reproduce a result | [Test setup](test/README.md) · [Experiments 0–19](docs/experiments.md) · [Evidence tables](docs/evidence/README.md) |
| Assess confidence | [Verification and AI use](docs/verification.md) · [Physical design and constraints](docs/physical-design.md) · [Activity-based energy](docs/exp12.md) |
| Bring up the design | [Host loader](host/pinseq_host.py) · [Board guide](docs/bringup.md) · [Tiny Tapeout datasheet](docs/info.md) |
| Check the release | [Reviewed build](docs/reviewed-build.md) · [Release procedure](docs/submission.md) |

## Limitations

All results are pre-silicon. Digital peers and functional gate simulation without SDF leave board interoperability, metastability, pad delays and measured power open. Short pulses can be missed. Open-drain lines need external pull-ups. WAIT and FIFO stalls change latency. The single engine schedules roles sequentially. The experiments document specific rates, inputs and expected failures, including silent corruption.

## License

An entry for the [Jane Street Protocol Emulator ASIC Competition](https://blog.janestreet.com/protocol-emulator-asic-competition/) built with the [Tiny Tapeout IHP template](https://github.com/TinyTapeout/ttihp-verilog-template). The original design, code and documentation use [Apache License 2.0](LICENSE). Third-party tools and PDK materials retain their respective licenses.
