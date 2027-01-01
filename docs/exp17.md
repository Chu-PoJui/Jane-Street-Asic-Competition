# Experiments 17–19 · From retries to a visible result

**What does an acknowledgment establish?** In a controlled trial the sender received no acknowledgment in three attempts, yet the receiver updated the same display three times. In another trial the return lines were stuck high and the sender reported success without delivery. This lab separates sender confirmation, receiver acceptance and the observable effect on a peripheral.

A transmitter and a receiver run as **two simulated instances** of the same frozen PinSeq24 design. Each has its own image, clock steps and host loader. The harness steps them together during a transaction. The roles do not run simultaneously on a single instance. The receiver can instead be tested alone with a cooperating source.

## Run the three experiments

From the project root use Python 3.10+, Icarus Verilog and its matching vvp. The tools use the Python standard library. Pick fresh output directories for each run.

```bash
python3 test/exp17_checks.py
python3 tools/run_exp17.py --out test/sim_build/exp17-rtl
python3 tools/audit17.py test/sim_build/exp17-rtl
python3 tools/select19.py test/sim_build/exp17-rtl/schedules.csv --budget 72 --min-ticks 4 --deadline 90 --out test/sim_build/exp17-rtl/selected
```

Open `test/sim_build/exp17-rtl/report.html`. Compare **Nack Recover**, **Ack Loss**, **Lost All** and **False Ack**. Every plot uses captured port values. Add `--quick` to the runner to omit the 96 seeded trials. The [workflow](../.github/workflows/exp17.yaml) runs all three labs on a relevant push. Recheck an extracted artifact by passing its directory to the audit script.

Generate a different command and both receiver options with

```bash
python3 tools/link17.py --symbol 2 --attempts 3 --unroll 2 --ticks 4 --out test/sim_build/link-demo
```

Load `sender.bin` on one engine and either `pair.bin` or `indicator.bin` on the other. Use the `extended` flag in `manifest.json` with the [host loader](../host/pinseq_host.py). Arm the receiver first, with P0 low. Start the sender once per new command. The symbol is compiled into its program. Changing it requires reloading. Hardware wiring and electrical timing still need board validation.

## 17 · Bounded retries

The [22-word sender](../programs/retry17.asm) sends a 100-clock marker, a data width and its cyclic successor, with ten low clocks between pulses. The three data/check combinations are 16/36, 36/64 and 64/16. The [52-word receiver](../programs/pair16.asm) is unchanged from [Experiment 16](exp16.md).

| Signal | Transmitter | Receiver |
| --- | --- | --- |
| P0 | Frame output | Frame input |
| P1–P3 | Expected class input | One-hot class acknowledgment |
| P7 | NACK input | NACK for a malformed pair |
| P4–P6 | Local diagnostics | Low in Exp 17, display control in Exp 18 |

Only P0 and the four feedback wires connect the peers. Keep P4–P6 separate on each device. Each direction incurs one modeled clock of link delay. The host issues commands before and after a trial. From the first marker through the retry sequence and tail, both dedicated input buses remain constant. The Python channel forwards or damages signals. Branches in the sender microprogram decide whether to retransmit.

Let F be the sender's final falling edge. The receiver observes the fall at F+1 and starts its four-clock reply at F+7. Feedback arrives at F+8. After synchronization the sender tests P7 at F+10, then the expected class at F+11. The slot is fixed. Absence of the expected reply causes a software timeout in the program. A blocking WAIT that exhausted its hardware timeout would halt the engine, so this path uses scheduled BR instructions. The receiver's own idle WAIT still faults after 8,192 checks without a match.

Local sender status lasts four clocks. P4 indicates a NACK, P5 a missed slot, P6 success and P4+P5 exhaustion. On failure the next marker, or exhaustion indication, starts at F+130. COUNT 3 allows the initial attempt and **two retries**. HALT releases the pins. A clean class-1 transaction takes 188 clocks from first marker to sender release. With one failed attempt it takes 490. The long retry delay also accommodates the indicator update.

The directed campaign exercises all three symbols with ten scenarios each. A malformed frame shortens the start of the data pulse by six clocks. Other cases drop a whole frame, suppress the reply, delay it by four clocks, or hold all three class inputs high while blocking the frame. The latter is a deliberate false positive. Only the expected class bit and NACK are sampled, so the sender cannot validate a full one-hot vector or detect a stale echo.

The seeded campaign uses 32 commands per symbol and seed 170024. Each planned attempt independently selects clean, damaged data, lost acknowledgment or dropped frame with weights 50/20/15/15. Execution stops on success. The first-attempt baseline is the prefix of these same trials.

| Observation | Commands / 96 |
| --- | ---: |
| Confirmed on first attempt | 43 |
| Further confirmations from retries | 42 |
| Confirmed within the budget | 85 |
| Receiver accepted at least once | 90 |
| Receiver accepted more than once | 17 |
| No confirmation despite receiver acceptance | 5 |
| No delivery | 6 |

There were 172 attempts across 96 seeded commands. These measurements are specific to this fault mix. The protocol provides neither guaranteed delivery nor duplicate suppression.

## 18 · Indicator display

The [69-word example](../programs/indicator18.asm) keeps the reply timing and emits a display byte after acceptance. P4 is SER, P5 is SRCLK and P6 is RCLK. A digital peripheral model assumes enabled outputs and inactive clear. It shifts one bit on each SRCLK rising edge and copies the byte to the display on RCLK rising. See the [TI SN74HC595 data sheet, sections 8.1 and 8.4](https://www.ti.com/lit/ds/symlink/sn74hc595.pdf). Eight bits are sent MSB first. Classes 1–3 select 0x01, 0x0F and 0xFF.

The audit reconstructs edges from the receiver port, checks eight shifts before every latch, verifies the byte, and requires zero writes on a rejected or missing frame. In 30 directed trials it measured 33 writes, with nine trials producing repeated writes. Repeating an absolute indicator setting leaves the same final pattern. This would be unacceptable for a command such as incrementing a counter. The ACK indicates acceptance before the shift completes. It does not confirm a physical display update.

This is a digital application demo. No physical LED, load, board, jitter or analog timing measurements were made. The peer must wait until the display routine has finished before starting another frame. The sender's release alone is too early to signal that the display is ready. The harness includes an additional 110 quiet cycles after sender release.

## 19 · Schedule selection

The [generator](../tools/link17.py) varies unroll factor U over 1, 2, 4, 8 and duration H over 2, 3, 4, 5. H sets both the programmed data setup duration and SRCLK high duration in clocks. The falling instruction takes one clock. Every U bits, LOOP adds one clock for U below 8. Each of the 16 compiled receiver images runs three valid frames and one malformed frame. There are 48 checked updates and 16 NACKs. The pulse reply starts six clocks after the receiver's final input fall for every image.

| U | Words | H=2 | H=3 | H=4 | H=5 |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 69 | 62 | 78 | 94 | 110 |
| 2 | 72 | 58 | 74 | 90 | 106 |
| 4 | 78 | 56 | 72 | 88 | 104 |
| 8 | 88 | 53 | 69 | 85 | 101 |

The table reports clocks from the final falling edge **at the receiver** to the display latch. At fixed H=4, full unrolling saves nine clocks and costs 19 words. The 53-clock point also changes H. It cannot be attributed to unrolling alone. The lab checks scheduling in clock units. Physical setup and hold limits for a chosen external part must be evaluated separately.

The [selector](../tools/select19.py) accepts a measured CSV and minimizes latch delay subject to a word budget, minimum H, and optional deadline. It breaks ties by word count. The illustrative constraints 72 words, H at least 4 and deadline 90 yield U=2 and H=4. Tightening the deadline to 89 under those same constraints gives no fit. Only these 16 designs are considered. This is a microprogram cost comparison on one hardware design, with no new chip PPA result.

## Verification and reproducibility

Use matching Icarus 13 and vvp 13 for gates. Save [the release archive](https://github.com/Chu-PoJui/Jane-Street-Asic-Competition/releases/download/v1.0.0/tt_submission.zip) as `tt_submission.zip`. The preparation tool checks the release and pinned netlist and model hashes. With local models add `--models DIR` to preparation.

```bash
python3 tools/prepare13.py --submission tt_submission.zip --out test/sim_build/exp17-bundle
python3 tools/run_exp17.py --gate-bundle test/sim_build/exp17-bundle --out test/sim_build/exp17-gate
python3 tools/audit17.py test/sim_build/exp17-gate
```

- The [static decoder](../test/exp17_checks.py) executes final 24-bit sender words for 465 feedback histories at limits 1–3, plus maximum-count exhaustion. This includes wrong-class echoes and conflicting NACKs.
- The [runner](../tools/run_exp17.py) uses the public port bridge. Each link record has two five-byte groups, sender then receiver. Each group contains ui_in, uio_in, uo_out, uio_out and uio_oe per clock. Exp 19 records only the receiver group. CSV start and size fields are decompressed byte offsets.
- The [audit](../tools/audit17.py) checks the actual channel against the planned fault and timing, verifies sender output and release, reconstructs receiver responses and peripheral edges, and compares archived traces. Run it against the extracted artifact containing metadata.json. Compact evidence lacks the raw streams.
- The targeted functional gate run compares four link traces and two output schedules. All 5,406 recorded clock steps match, counting a two-peer step once. Startup, loading and host readback are outside the paired windows. No SDF or post-silicon data is included.
- AI assisted with the programs, implementation, report and tests. Separate word decoding, observed port checks, examples of silent failure and gate replay bound the claims.

[Reference summary](evidence/exp17/status.txt) · [Transactions](evidence/exp17/transactions.csv) · [Design sweep](evidence/exp17/schedules.csv) · [Gate hashes](evidence/exp17/pairs.csv) · [Inputs](evidence/exp17/metadata.json)
