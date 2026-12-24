# Experiment 9 · UART to SPI in both directions

Can one PinSeq24 image relay live data between two different serial protocols, choose a target on each frame and deliver a deterministic reply without a host command during the burst?

The [61-word bridge](../programs/uart_spi_bridge.tasm) fits the legacy 64-word mode. It uses BR to inspect a synchronized pin and takes two equal-length paths to drive a zero or one. SHIN logs a MISO sample separately. The target supplies a reply **while it receives** the request. A target that must decode the entire request before replying would need a later transaction.

## Interface and assumptions

Use the [Experiment 8 tree](https://github.com/Chu-PoJui/Jane-Street-Asic-Competition/commit/54f5074559f57e202a80ffced4a2e9942b950a88) for the hardware, constraints, assembler and timing compiler. Load in legacy mode, empty both FIFOs and hold RXD high before START. The test configures a nominal 60 MHz clock, a 60-clock bit, UART 8N1 at 1 Mbaud and SPI at 1 MHz. Both directions use LSB first.

| Pin | Direction | Signal |
| --- | --- | --- |
| P0 | In | UART RXD |
| P1 | Out | SPI MOSI |
| P2 | In | Shared SPI MISO. Only the selected target may drive this wire |
| P3 | Out | SCK |
| P4 | Out | Active-low chip select for the mode 0 device |
| P5 | Out | Active-low chip select for the mode 3 device |
| P6 | Out | UART TXD |
| P7 | In | Select mode 0 when low, mode 3 when high |

The two selects stay high while the program changes idle polarity. The same edge samples data in both modes. Mode 0 presents the first MISO bit after select. Mode 3 launches it at the first falling edge. Share SCK and MOSI only with targets that ignore deselected traffic. Use compatible logic levels. This is a digital simulation with ideal external stimuli.

## Follow one frame

Let F be the first rising system clock sampling the RX start low at the external input. Pin inputs pass through the two-flop synchronizer. The table uses pin sample times, including the two clock difference between sampling a pin and using it inside the core. An asynchronous source may change which clock is F.

| Clocks from F | Event |
| --- | --- |
| 0, 30 | Detect the start and confirm it is still low. A 30-clock low glitch followed by idle is rejected |
| 31 | Sample P7 once. The test flips P7 at 32 to challenge the decision |
| 34, 38, 44 | Set SCK idle level, assert the selected CS, then start the outgoing UART frame |
| 90 + 60i | Sample RXD bit i, where i runs from 0 to 7 |
| 93 + 60i | Drive MOSI. Both branch paths cost the same |
| 100 + 60i | Selected rising SCK edge. Capture MISO for the FIFO |
| 101 + 60i | Sample MISO for the UART response |
| 104 + 60i | Drive that TXD bit |
| 558, 560 | Deselect, then return SCK and MOSI low |
| 570, 584 | Sample the input stop and emit the output stop |
| 586 | Re-arm the listener if the RX FIFO has space |
| 644 | With a full FIFO, end after the stop at PC 56, holding idle pins |

**A valid stop commits a receipt.** Without host service, eight valid frames fill RX. Drain the eight replies and issue another START to reuse the image. The measured 44 clocks (about 733 ns at nominal 60 MHz) end at the reply start bit. The first reply data bit starts at 104. A frame takes 600 clocks. The simulator clock is 16,666 ps. The test uses no commands between acceptance of START and the terminal state.

**A bad stop cannot undo SPI traffic.** The last SPI edge and CS release precede the stop check. A bad stop produces a low UART stop slot, one high bit of idle, DONE and PC 60. No FIFO receipt is written for that frame. The previously committed receipts remain readable. Inspect the terminal PC, drain them and START again. Use a buffered design for targets where invalid UART frames must never trigger a write.

**A timeout is a different outcome.** With a valid idle line, the first falling-edge WAIT starts at START+4. It has 1,024 opportunities. The first sample at +1025 reaches the core at +1027, the last legal opportunity. An input at +1026 misses the deadline and gives fault 4, PC 3 and output enable zero. CLEAR invalidates the image. Reload before retrying.

## Evidence and controls

The [pin-only cocotb tests](../test/test_bridge.py) use the eight Tiny Tapeout ports. The SPI target reacts to observed CS and SCK edges. A [second decoder](../tools/bridge9.py) reconstructs bytes from changes on the pins. The independent [FST check](../tools/check_bridge_fst.py) checks the sampled traces against the RTL waveform, including OE, ACK, command stability and the terminal status.

| Test | Full run | Observation |
| --- | --- | --- |
| Nominal traffic | 64 bursts of 8 frames | 512 transfers, 4,096 selected SCK rises, all 256 byte values in each direction per mode. All four adjacent mode transitions occur |
| Rate sweep | Nine isolated 0x55 frames | 57 through 63 clocks per bit decode correctly. At 56 the result is 0x95 with a valid stop. At 64 it is 0xD5 with a bad stop |
| Framing and restart | Two frames then eight | A bad second stop suppresses one receipt. The next burst reuses the program |
| Timeout | One missed deadline and eight recovery frames | The last legal input succeeds after CLEAR and reload |
| MISO perturbations | 2 modes × 8 bits × 4 offsets | 16 cases split the two observations exactly as predicted |

The rate sweep uses one pattern and controlled phase. It is not a UART tolerance specification. The MISO test changes one bit at offsets −1, 0, +1 or +2 relative to a selected SCK rising edge. The FIFO uses the pin level at the edge, the UART branch uses it one clock later. Hold MISO stable over both samples. A change at +1 splits the two values. The two earlier changes can make both values agree on the wrong bit. These are deliberately injected outcomes. This test does not model metastability or analog setup and hold.

The [timing compiler](timing24.md) checks 25 fixed contracts on successful instruction paths. It sets both AUTO durations to 22. Eight timing mutations exercise route alignment, data-dependent branches, loop length, capture timing and error signaling. The timing contracts do not place a bound on an arbitrary external idle interval.

The full reference contains 603 frames and one input timeout without a frame. Both decoders agree across 11 RTL and functional gate CSV files. The reference used the [Exp 7 routed netlist](https://github.com/Chu-PoJui/Jane-Street-Asic-Competition/actions/runs/51377472504) with matching hardware source files. Its SHA-256 is `4a729ff41b482999808359459c7e558e55abe4c270bdf2a1159cd101249a79fc`. IHP revision `e73adb4045731ddec21634146d536380057f6a26` supplied the cell models. The full nominal RTL test sent 64 STARTs on one load. Gate reference traffic used eight independent simulations of eight bursts each. Pin comparisons are relative to F for each frame. The gate batches did not exercise a single continuous 64-burst session. Functional comparison excludes SDF, physical timing signoff, formal equivalence and board measurements.

## Reproduce

Use Python 3.10 or newer on Linux or WSL with GNU Make and the dependencies in `test/requirements.txt`. The reference used Python 3.12, cocotb 2.1.0, Icarus 12 for RTL and Icarus 13 for gates. Run from the project root.

```sh
source test/.venv/bin/activate
python3 tools/run_exp9.py --static-only
python3 tools/run_exp9.py --waves
cat test/sim_build/exp9/status.txt
```

Open `test/sim_build/exp9/report.html`. The viewer works offline. Select the MISO tab to compare F+220 with F+221. To re-read the saved FST, install fst2vcd and run the command below.

```sh
python3 tools/check_bridge_fst.py test/sim_build/exp9 > test/sim_build/exp9/fst_audit.csv
```

For local gates set PDK_ROOT to the directory containing ihp-sg13cmos5l. Supply the corresponding top-level structural Verilog at `test/gate_level_netlist.v`. Select Icarus 13 for this model. Run the following after the RTL command.

```sh
python3 tools/run_exp9.py --gates
python3 tools/compare_exp9.py
```

Inspect `test/sim_build/exp9_comparison/status.txt`, `comparison.csv` and `report.html`. The local gate runner uses a continuous 64-burst test. Add `--quick` to all three simulation and comparison commands to use the shorter CI inputs. The short run produces 43 frames, including the extra tests. Quick and full outputs use separate directories. A push runs the existing workflows with five new short tests in both test and gl_test, for 50 expected cases each. Verify the GDS, STA and precheck from that commit separately.

AI assistance helped design the schedule, implement the assembly and test fixtures, run simulations, inspect edge cases and prepare the documentation. The formal properties from Experiment 7 retain their original scope.
