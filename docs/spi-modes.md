# Experiment 4 · SPI modes 0–3 with one program load

Can a single PinSeq24 program switch between all four SPI controller modes on consecutive transactions, keep SCK periodic across byte boundaries and sample the intended bit? Keep the [3F banked hardware](https://github.com/Chu-PoJui/Jane-Street-Asic-Competition/commit/236306e0035a15e8f5b6677991bd1e5df9a7abc7), clock constraints and legacy images unchanged. The new [program](../programs/spi_modes.asm) uses 79 of 128 words (237 bytes). Seven dispatch instructions lead to four 18-word routines. Mode 3 spans both instruction banks.

![The first four one-byte transactions from the RTL test, aligned at chip select assertion](spi-modes.svg)

The gold dots mark the SPI sample edges. These traces come from the first four frames of the one-load test. The target returns 0x3C while the controller sends 0xA5. All four transfers use MSB first.

## Run the lab

Use Bash in the repository root with Icarus Verilog, Make, Python and the existing test environment. If the environment is missing, run `python3 -m venv test/.venv` once, activate it and install `python3 -m pip install -r test/requirements.txt`.

```bash
source test/.venv/bin/activate
bash tools/run_spi_lab.sh --spi-only
bash tools/run_spi_lab.sh
```

The short run selects three SPI tests. The full run checks the frozen binaries, branch encodings, I²C images and the [current regression](../test/README.md). The original Experiment 4 suite had 28 cases. The integrated suite now has 50. Each run replaces the local waveform and results. To zoom into just this experiment, run the short command last and open `gtkwave test/tb.fst`.

| Output | What to check |
|---|---|
| `test/output/spi_modes.csv` | 32 frames. Each mode visits every length from 1 to 8. For N bytes, expect 16N SCK transitions, 8N samples, min_half = max_half = 8, and cs_low = (16N + 1) × 8 clocks. |
| `test/output/spi_trace.csv` | Clock-by-clock pins for the first frame of each mode, aligned to cycle 0 at CS_n falling. Filter on sample = 1 and read MOSI and MISO down the columns. |
| `test/sim_build/spi_modes.bin` and `spi_modes.lst` | Little-endian program image and PC listing. Inspect the mode 3 path at addresses 63 and 64. |
| `test/results.xml` and `test/tb.fst` | Test verdicts and the full waveform. View clk, uio_out[3,1,0], uio_in[7,6,2], uio_oe and uo_out. |

## Drive the chip

Connect P0 to SCK, P1 to MOSI, P2 to MISO and P3 to active-low CS_n. P7 and P6 are mode inputs. P4 and P5 stay inputs. The driven mask is 0x0B. See [host commands](info.md), [extended loading](imem128.md) and [FIFO operations](fifo.md).

| Mode | P7 CPOL | P6 CPHA | Idle SCK | Sample on | First sample (H = 8) | HALT PC |
|---|---|---|---|---|---|---|
| 0 | 0 | 0 | Low | Rising | 8 | 24 |
| 1 | 0 | 1 | Low | Falling | 16 | 42 |
| 2 | 1 | 0 | High | Falling | 8 | 60 |
| 3 | 1 | 1 | High | Rising | 16 | 78 |

1. Load once with `await load_extended(host.send, words)`. This clears state, enables extended addressing and loads six low-first nibbles per word.
2. With CS_n inactive, set P7:P6 to the desired mode before filling the FIFO. Hold them stable for at least three core clocks before START and through dispatch. The branches read the two synchronized pins on separate cycles. Keeping them fixed through DONE is simplest.
3. Begin with RX empty. Queue 1–8 TX bytes and send START (command 4). Leave the queues alone until DONE. There is no provision for a ninth byte or for FIFO stalls in this schedule.
4. Check DONE without host or core faults, read PC from page 1 and drain exactly one RX byte per TX byte. HALT HOLD leaves CS_n high. Repeat from step 2 with no CLEAR, reset or LOAD.

A new mode applies to a new frame. The program cannot change modes during a selected transfer. CS_n is high when the program sets the new idle polarity. Keep CS_n pulled high while pads are released at reset or during loading. The target must support the selected mode and meet its timing limits.

## Account for each cycle

All dispatch paths execute three branches, followed by eight clocks of SETIO with CS_n high. With CS_n falling at cycle 0, SCK changes every H clocks from H through 16NH. CS_n rises at (16N + 1)H. DONE follows one clock later. At 60 MHz nominal, H = 8 gives 3.75 MHz SCK. A one-byte frame uses 136 clocks with CS_n low. The payload rate within a frame excludes host and frame overhead.

| Phase | Sample edge | MOSI update for bit k (k starts at 0) | Clocks from update to sample |
|---|---|---|---|
| CPHA = 0 | (2k + 1)H | 2kH + 5 | H − 5 |
| CPHA = 1 | (2k + 2)H | (2k + 1)H + 1 | H − 1 |

The [generator](../tools/spi24.py) charges one cycle for LOOP after bits 7 through 1. On bit 0 it reserves time for PUSH, BR, PULL and COUNT when another byte follows. The final path uses a compensating DELAY. The two-flop input synchronizer makes the value captured at core edge t visible to SHIN at t + 2. The program schedules SHIN there. This is a digital timing model. Physical pad delays, board propagation, target setup and hold, and asynchronous input uncertainty require separate checks.

To build a second rate, change H at assembly time. Switching mode within either image still needs only the selector pins and START. The generator accepts integer H from 8 through 4096. The regression simulates H = 8 and H = 12.

```bash
python3 tools/spi24.py --half-cycles 12 -o /tmp/spi12.asm
python3 tools/asm24.py --extended /tmp/spi12.asm -o /tmp/spi12.bin
```

## Evidence and controls

- **Runtime mode changes.** The [test](../test/test_spi_modes.py) runs the sequence `0123002031133221` twice under one load. This covers all 16 ordered pairs, including four repeats. Each mode gets lengths 1–8. Payloads combine fixed patterns and seeded random bytes. The monitor checks CS_n, OE, SCK and MOSI every core clock from first issue through DONE. It also checks the target's independently driven MISO response, RX FIFO, TX depletion and terminal PC.
- **Rate change.** Another image uses H = 12 for 2.50 MHz SCK at 60 MHz. Run modes 3, 2, 1 and 0 on three-byte frames under that single load.
- **Sampling fault injection.** A diagnostic target makes each MISO bit valid for exactly the intended core clock and puts its complement on both neighbouring clocks. The nominal image reads 0x3C, 0xA5. Two transient images move SHIN by −1 and +1 clock while holding SCK and MOSI fixed. Both must read 0xC3, 0x5A in every mode. This deliberately narrow stimulus is a simulation probe. The production image stays unchanged.

After pushing, check the RTL job and the independent GDS, gate simulation and precheck jobs for the same commit. The physical summary retains the 3F label because the hardware and constraints are unchanged. Inspect timing, slew, capacitance and fanout there even when the workflow is green. The RTL artifact includes the two CSVs. Archive test results separately from the 3F baseline.

For the mode definitions see [Analog Devices, Introduction to SPI Interface, Table 1](https://www.analog.com/en/resources/analog-dialogue/articles/introduction-to-spi-interface.html).
