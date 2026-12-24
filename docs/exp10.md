# Experiment 10 · How much reliability can we buy with microcode?

The 60-clock receiver in [Experiment 9](exp9.md) forwarded 0x95 to SPI when given 0x55 at 56 clocks per bit. The stop bit still looked valid. At 64 clocks per bit the same receiver sent 0xD5 before detecting a bad stop. This experiment separates two causes of data loss. A brief disturbance corrupts individual samples. Persistent baud mismatch shifts successive sample points across a frame.

The same banked 128 × 24-bit design runs all tests. No RTL, clock constraints, pin assignments or physical flow settings changed. All rates use the nominal 60 MHz clock. The simulator uses 16,666 ps per clock. All measurements below are digital simulation results.

## Reproduce from the repository

Run from the project root with GNU Make, Icarus, Python 3.10+ and the existing test virtual environment. The short and full RTL tests can use Icarus 12. The reference replay uses matching Icarus 13.0 and vvp 13.0 with cocotb 2.1.0. A new result folder under `test/sim_build` is chosen automatically. These are separate commands.

```bash
source test/.venv/bin/activate
python3 tools/run_exp10.py --static
python3 tools/run_exp10.py --quick --waves
python3 tools/run_exp10.py --rtl --jobs 3
```

The additional CI workflow runs the full RTL campaign for relevant pushes or by manual dispatch. Its success covers 10B and 10C. The existing GDS job, its normal gate tests and the more detailed 10D replay have independent results.

For 10D, provide the functional netlist at `test/gate_level_netlist.v` and set `PDK_ROOT` to the parent of `ihp-sg13cmos5l`. The standalone archive includes the reference netlist and the three cell model files. In a checkout, the manifest records which files you actually used. Check the hashes before attributing a result to a particular netlist. Icarus 12 previously produced X values with this set of models.

```bash
python3 tools/run_exp10.py --replay --jobs 3
python3 tools/run_exp10.py --all --jobs 3
```

In the viewer, change the lead time to compare feasible spacing choices. The training slider follows the 81 captured sync spans and shows the measured SCK interval in the next payload.

The second command also runs the complete RTL campaign and produces an offline `report.html`. The short test captures 294 payloads and the full test includes the same payloads. Do not count them twice. A full run uses 10 full RTL jobs and 9 short RTL + 9 functional gate jobs. Use `--out` with a new directory to name the run. The main CSVs are `sampling.csv`, `autobaud.csv`, `adaptive_contracts.csv`, `speed_contracts.csv`, `mutation_checks.csv` and `gate_comparison.csv`. A simulation failure leaves an incomplete status and the log.

## 10B · Paired sampling sweep

[The generator](../tools/vote10.py) derives the six images from the same bridge source. For bit i, the nominal wire center is C = F + 90 + 60i. F is the first edge sampling the payload start low. For spacing d, the candidates are C−d, C and C+d. Two matching observations settle the vote, so the third read is only needed on disagreement. Both paths have equal duration. Instructions observe a synchronized pin two clocks after the physical sample in this model. No additional registers are required.

At 60 clocks per bit MOSI writes occur at F+93+d+60i and SCK rises at F+100+60i. UART TX starts at F+44 for every variant. We chose a minimum **four-clock MOSI lead** before ranking the candidates by single-pulse errors. This is an engineering choice for this experiment. Pad delays and the target's input requirements still matter.

| d | Words | MOSI lead | Errors in 2,496 single pulses | Errors in 800 split pulses |
|---:|---:|---:|---:|---:|
| 0 (center) | 61 | 7 | 672 | 0 |
| 1 | 71 | 6 | 640 | 32 |
| 2 (10A) | 81 | 5 | 544 | 32 |
| **3** | **81** | **4** | **384** | **32** |
| 4 | 81 | 3 | 192 | 32 |
| 5 | 79 | 2 | 64 | 32 |

Each image sees exactly 3,328 payloads. The base cross is two SPI modes × two bytes (0x55 and 0xAA) × eight disturbed positions. Each of the 32 combinations has one control, 78 contiguous inversions and 25 separated pairs. Single inversions start from C−6 through C+6 and last one through six clocks. Split pairs flip one tick on each side, with independently chosen distances one through five. Every control passed. All five voting images exercise all eight candidate triples.

An error counts when SPI receives a different byte while the stop check passes. MV-3 cuts that count by 42.86% relative to the center-only receiver under the single-pulse distribution. All 1,248 pulses of lengths one through three are rejected. For a one bit, a center glitch gives 101 and the vote stays correct. Two pulses at the outer samples yield 010 and the vote fails. For example, B0013 injects at −3 and +3 into D5 of 0xAA. MV-3 forwards 0x8A even though the MISO receipt is correct. The center-only receiver delivers 0xAA in this case. These are deterministic stress counts. They do not estimate field BER.

[The schedule audit](../tools/schedule10.py) also compiles 72 fixed schedules across six images and even periods 50 through 72. All six transmit eight clean frames each at the fastest tested setting, W=50 or 1.2 Mbaud. The fixed CS schedule leaves one clock from CS at F+38 to TX at F+39 there. W=48 would require TX and CS in the same issue slot under this template. Faster implementations may be possible with a different schedule. The 18 separate drift probes reproduce the original 56 and 64 failures for both center sampling and MV-3.

## 10C · One adaptive program

The [115-word program](../programs/uart_spi_auto10.tasm) occupies 345 bytes, leaving 13 words. It uses the original 128-word loader. The host loads the same program for every rate. RXD is P0, MOSI P1, MISO P2, SCK P3, CS0_n P4, CS3_n P5, TXD P6 and SELECT P7. Use UART 8N1 with idle high and LSB first at both interfaces. SELECT chooses Mode 0 or 3 at F+31 on each payload. The test toggles it on the next tick.

1. Empty the RX FIFO and issue START. The sender transmits a 0x55 training byte. SPI remains deselected during training.
2. WAIT captures the first falling edge and the ninth subsequent transition, the rising edge into stop. The program waits for alternating edges in 45–69-clock windows. It checks the final high level and rejects spans outside [500,580]. The edge checks do not guarantee detection of arbitrary malformed preambles.
3. The measured span S stays in the width register. A chain of BGEW branches implements W = floor((S+4)/9) using thresholds 509, 518, 527, 536, 545, 554, 563 and 572. No divider is used. The CMPW flag stores SPI mode independently, so both modes share the same bit loop.
4. Send eight payloads at that rate. The host remains silent until completion. A normal run stops after eight receipts. If fewer arrive the next WAIT eventually times out. A bad payload stop suppresses its receipt, sends an invalid reply stop and ends at the framing HALT. The SPI transaction has already happened. Read accepted bytes before restarting. A rejected span can restart without a reload. A hardware timeout releases the pins and needs CLEAR and a fresh load.

Let h = floor(W/2). Data centers are F+W+h+iW and the program uses MV-3. The first SPI rising edge is F+W+h+10, with h low ticks and W−h high ticks. TX begins at F+h+14. CS is active from F+38 until F+9W+18. The UART stop sample is F+9W+h. The last valid frame holds idle for 64 clocks before DONE. A bad stop holds low then high for 64 clocks each. This end-of-burst guard can extend DONE beyond the final nominal stop. The clock profile changes only at training.

| W | Baud at 60 MHz | TX start | First SCK rise | Clean frames |
|---:|---:|---:|---:|---:|
| 56 | 1,071,428.57 | 42 | 94 | 584 |
| 57 | 1,052,631.58 | 42 | 95 | 584 |
| 58 | 1,034,482.76 | 43 | 97 | 584 |
| 59 | 1,016,949.15 | 43 | 98 | 584 |
| 60 | 1,000,000.00 | 44 | 100 | 584 |
| 61 | 983,606.56 | 44 | 101 | 584 |
| 62 | 967,741.94 | 45 | 103 | 584 |
| 63 | 952,380.95 | 45 | 104 | 584 |
| 64 | 937,500.00 | 46 | 106 | 584 |

Three independent simulation groups load the same binary once each. Each group varies W over three rates using START and the training byte. Every rate covers all 256 values in each direction under each mode, eight nominal examples and eight training offsets from −4 to +4 excluding zero, with eight payloads per offset. The payload period remains the selected integer W. All 5,256 undisturbed payloads passed. Three short framing runs and three fault bursts add 30 payloads, including three invalid stops and six expected silent errors. Rejection tests exercise spans 499 and 581, a truncated training stop, missing start and stuck-low timeout. A separate static audit specializes only width-dependent branches after successful training and checks 15 contracts for each of the 81 spans. Increasing any of the eight transition thresholds by one is detected. The tests do not cover arbitrary fractional rates, analog metastability or drift within a burst.

## 10D · Functional gate replay

The reference uses the [Exp 7 Tiny Tapeout netlist](https://github.com/Chu-PoJui/Jane-Street-Asic-Competition/actions/runs/51377472504) from 0df833b9cb714b0c87f2e37b510aa59d85b6dbdb. The frozen design and assembler digest matches the reference. The IHP model revision is e73adb4045731ddec21634146d536380057f6a26. The netlist SHA-256 is `4a729ff41b482999808359459c7e558e55abe4c270bdf2a1159cd101249a79fc`.

The budgeted replay uses the first 32 frames per spacing and 34 per adaptive group. The 294 payloads cover both modes, every nominal adaptive rate, faults, failed training and timeouts. The short runs include host transactions and only the adaptive groups exercise training and timeout. They do not repeat the whole 25,320-payload RTL campaign at gate level.

The monitor records seven bytes per falling-edge observation after reset in the order ena, rst_n, ui_in, uo_out, uio_in, uio_out and uio_oe. Compare the decompressed streams, frame tables, marker tables, training tables and machine words. Across 218,291 observed cycles there were zero differences. Simulation uses functional cells without SDF. This is a finite differential test and makes no new propagation-delay, STA, layout or silicon claim.

The test framework, microcode and documentation were developed with AI assistance. A separate arithmetic vote oracle, external-edge SPI decoder, FIFO readback, forced threshold changes and a deliberate one-tick trace corruption exercise the checkers. Keep the generated logs and review the assumptions before using the results in a competition submission.
