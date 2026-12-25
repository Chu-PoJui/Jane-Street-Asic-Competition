# Experiment 11 · How reliably can one program switch protocols?

A 102-word image ran 16,384 sequential transfers under one START on the existing banked PinSeq24. The host kept the FIFOs moving. The external selector changed to a different interface 10,899 times. All decoded bytes, RX readbacks and sampled I/O matched the specified behavior. The test also exposes an important limit. The chip forwards a corrupted SPI reply silently. Recovering the next transaction does not establish integrity of the current one.

## What changed since the original demo

The 97-word example in [Experiment 3](imem128.md) shares pins and requires a new START for every transaction. [mix11.asm](../programs/mix11.asm) dedicates lines to each peer and loops on an external request. In one run three devices can stay attached. A single sequencer handles transactions in order. The entire image occupies 306 of 384 bytes, leaving 26 words. The chip RTL, constraints, pad interface, ISA and core clock are unchanged.

| UIO | Function while running | Idle condition |
|---|---|---|
| P0 | UART TX, 8N1, LSB first, 60 clocks/bit | High |
| P1, P2 | SPI SCK, MOSI, Mode 0, MSB first, 8 clocks/half-period | Both low |
| P3 | SPI MISO input | External peer |
| P4 | SPI CS_n | High |
| P5, P6 | I²C SDA, SCL, open-drain controller, 7-bit address 0x50 | Released |
| P7 | Selector input, active-high pulse | Low |

The nominal clock is 60 MHz. Simulation has a 16,666 ps period. Nominal interface rates are 1 Mbaud, 3.75 MHz and 400 kHz before stretching. Use pull-ups on both I²C wires and bias CS_n and UART TX high while outputs are released. Only the controller's digital pin behavior is modeled. The example assumes a single I²C controller, ideal pull-ups and no arbitration.

### Execution contract

1. Hold P7 low during reset and setup. CLEAR, request extended mode (command 7, data 3), check the reply and load six low-first nibbles per word. See the [host interface](info.md). Preload one TX byte for each planned transfer, up to eight.
2. START once. The first rising-edge WAIT issues four clocks after START acceptance. Supply P7 pulses only while the program is listening. The selector has no queue. An external sequencer or the host must respect the rearm window. Width is measured at the synchronized input. Leave margin from boundaries on hardware.
3. Each valid transfer reserves one TX byte and returns one RX byte. The host may refill TX and drain RX while busy. Wait until the preceding operation is complete before requesting another. The test controls request spacing from the known schedule, including programmed stretch delays. Unknown peers require a conservative bound or an RX occupancy check before the next request. The latter requires host supervision.
4. A finish pulse releases all outputs and preserves the image. A new START resumes at PC zero. A hardware fault requires CLEAR and a fresh load. Drain committed RX data first. CLEAR discards unsent TX bytes. Consult the application before retrying a transaction with ambiguous external effects.

| Observed P7 high cycles | Action | RX result |
|---|---|---|
| 1–7 | Reject a short pulse, consume no TX | 0xE0 |
| 8–15 | Transmit one UART byte | 0x55 completion marker |
| 16–23 | Exchange one SPI byte | Received MISO byte |
| 24–31 | Write one byte to I²C target | 0xA0 success, 0xA1 address NACK, 0xA2 data NACK |
| 32–256 | End the run | None |
| Missing rise or falling edge outside the wait budget | Timeout, fault 4 | No new receipt |

These ranges specify the program. The campaign exercises valid width endpoints, a 7-cycle malformed pulse, 32-cycle finish and 260-cycle timeout. Every WAIT has a separate 256-sample budget. Use a request log to interpret RX in order because SPI can return any byte, including the marker values.

**Timing.** Let F be the first rising edge sampling P7 low after its pulse. The fall is observed at F+2. RX space is checked at F+4. Every valid request takes TX at F+8, including I²C address NACKs. UART start and SPI CS_n assertion occur at F+10. On an idle I²C bus START occurs at F+100. SCL stays low for 90 clocks and high for 60. The initial address is emitted as literal GPIO operations, leaving the requested TX byte intact until its data phase. The program can consume the byte before any bus activity, including when the target rejects its address.

| Case under tested bus conditions | Receipt PUSH | Back at rising-edge WAIT |
|---|---|---|
| Short rejection | F+10 | F+12 |
| UART | F+612 | F+614 |
| SPI | F+148 | F+150 |
| I²C address NACK | F+1,783+stretch | F+1,785+stretch |
| I²C ACK or data NACK | F+3,133+stretch | F+3,135+stretch |

Stretch is the sum of the extra low-clock intervals. These offsets presume idle SDA/SCL at entry and no bus delay at STOP. In the synchronized model a 253-clock stretch on the first address bit succeeds on the last allowed sample. One more clock triggers fault 4. No claim is made about analog margins.

**RX backpressure.** The guard checks space before consuming TX or changing an interface. Full RX selects HALT RELEASE at PC 7. Read the terminal PC because DONE also indicates a requested finish. Drain RX and START again, then repeat the request without adding a duplicate TX byte. This works under the single-producer discipline. If the host pops on the check edge, the conservative branch may still stop. If RX is full, the guard also takes priority over a short invalid pulse. The finish command has priority over the guard.

## What was exercised

| Group | Stimulus and coverage | Result |
|---|---|---|
| 11A | Two bursts of eight. No host commands inside either burst. The selector source remains active. | One load, 2 STARTs, 9/9 ordered pairs including repeats |
| 11B | Four shuffled runs of 768 requests. Each permutes all 256 TX byte values per interface and 256 SPI replies. | 3,072 checked transactions |
| 11C directed | 12 injected conditions × 3 next interfaces. Address/data NACK, corrupted MISO, short pulse, pressure, SCL timeout, occupied SDA, two selector timeouts, TX starvation on each bus. | 36/36 next transfers correct |
| 11C streaming | 1,536 requests with continuous host servicing. One injection every 16 requests. | 32 address NACKs, 32 data NACKs, 32 silent SPI flips. All 96 next transfers correct. |
| 11D | Single run with 16,384 receipts, FIFO turnover and scheduled stretch. | 10,899 protocol changes, 21,897,165 sampled cycles including setup and teardown |
| 11E | Matched short RTL and functional gates with the same external requests. | 205,764 sampled cycles, zero port differences |

### Continuous run

The 11D capture spans about 365 ms of simulated time. Each interval contributes one ordered pair, excluding the first transfer. The diagonal is a repeat. The other six cells are switches.

| From / to | UART | SPI | I²C |
|---|---:|---:|---:|
| UART | 1,909 | 1,821 | 1,865 |
| SPI | 1,851 | 1,812 | 1,748 |
| I²C | 1,835 | 1,779 | 1,763 |

The first five edges use reset. At zero-based transaction 12,585 the test issues a 25-clock pulse starting at sample 16,777,214. The two synchronized captures straddle the 24-bit wrap. The program dispatches I²C and the decoder observes 0x90. The wrap point is derived from the reset sequence and clock count. No internal counter is read. The scheduler uses a few short SPI requests to align the pulse.

### Recovery boundaries

Of the 36 directed disturbances, 12 continue in the current run, 3 require only a drain and restart, and 21 need a reload. Each hard fault leaves one committed SPI reply. The host checks the fault, PC, released pins, levels, rejected START and preserved receipt, then clears and reloads the same binary and sends a distinct recovery byte. The test peer releases its forced low condition before recovery. A permanently stuck external device would need separate treatment.

Three directed and 32 streaming MISO flips change bit 3. These changed bytes reach the RX FIFO with no internal flag. Only an external expected value identifies corruption. End-to-end integrity would require a suitable protocol-level check. No automatic retry is claimed. NACK recovery consumes one byte and returns the reason. The pressure guard preserves the unsent byte. All other errors follow the explicit host sequence above.

## Verification method

[The Python planner](../tools/mix11.py) generates timed input vectors and a separate expected transition list from the interface contract. The [SystemVerilog testbench](../test/tb_mix11.sv) reads only durations, reset, host inputs and peer levels. It models open-drain feedback and captures the top-level ports on every falling edge. SDA and SCL target changes occur in the nonblocking assignment phase after the rising edge. Host and selector inputs settle before that edge. Each ACK is expected two edges after sampling the changed REQ. The peer drives a scheduled response, so a wrong clock or address is detected by the independent monitor, not hidden by peer adaptation.

[The audit](../tools/audit11.py) checks every sampled port tuple and capture length, independently decodes UART centers, SPI rising edges, I²C address/data/ACK and START/STOP, and reconstructs loader writes and RX snapshots from host ACK transitions. Five single-word mutations change a UART stop, SPI high time, I²C high time, RX guard and selector threshold. Each must produce a discrepancy in the expected type of transaction. These are deliberate negative controls, excluded from coverage totals.

Each trace line gives the first zero-based sample of a new value and a 42-bit hex tuple packed as {ena,rst_n,ui_in,uo_out,uio_in,uio_out,uio_oe}. A final END line supplies the sample count. Comparison checks exact transition times, values and total length. The clock itself is common. The test does not compare sub-cycle glitches, analog behavior, metastability or SDF delays.

| Functional replay | Samples |
|---|---:|
| A, both directed bursts | 23,665 |
| Bf, first 24 payloads of B0 with its own FIFO drain | 46,944 |
| C, all 36 directed recovery cases | 135,155 |

The short run covers the same payloads in the full campaign. Do not add them twice. The archive uses the [Exp 7 functional netlist](https://github.com/Chu-PoJui/Jane-Street-Asic-Competition/actions/runs/51377472504) from 0df833b and the corresponding IHP CMOS5L model set. The design digest includes the RTL, constraints and assembler. Results are digital simulation evidence for that implementation. This experiment did not run new place-and-route or physical signoff.

## Reproduce

Use Python 3.10+ and Icarus with its matching vvp in PATH. The reference uses Python 3.12 and Icarus 13.0. This lab compiles its own testbench directly with Icarus. The original Makefile and cocotb regression stay available independently. Run one option from the project root.

```bash
python3 tools/run_exp11.py --quick --waves
python3 tools/run_exp11.py --rtl --jobs 3
python3 tools/run_exp11.py --all --jobs 3
```

For --all or --replay in a checkout, set PDK_ROOT to the parent of ihp-sg13cmos5l and supply test/gate_level_netlist.v. The standalone ZIP includes the reference models and netlist. The separate PinSeq24 Exp 11 RTL workflow runs --rtl and uploads pinseq24-exp11-rtl. The existing GDS workflow can still run on push. Its ordinary gate tests do not include 11E.

Each run uses a fresh folder in test/sim_build unless --out names a new directory. Open report.html, status.txt, transitions.csv, recovery.csv, dispatch.csv, mutations.csv and gate_comparison.csv when applicable. Each group includes the transaction plan, decoded observations, log and compressed measured capture. The viewer embeds selected time windows from those captures. --waves keeps top-level FSTs for the short groups. A failure retains the diagnostic files and leaves the run incomplete.

The campaign uses fixed seeds recorded in manifest.json and protocol timings in clock units. Pair counts include uninterrupted transfers within each run. Recovery rows measure time from the disposition of the first case to the next bus launch and include all scheduled host work. They are scenario measurements, not universal latency guarantees.

## AI assistance

An AI assistant helped design the microprogram and fault matrix, implement the file-driven testbench and independent trace decoder, and prepare the offline viewer and reproduction scripts. The test strategy uses explicit expected outcomes, negative controls and a functional netlist replay. These checks supplement code review and physical verification.
