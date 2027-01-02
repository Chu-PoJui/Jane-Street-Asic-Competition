# What can change after tapeout?

[Try a program](../README.md#add-a-new-protocol-without-touching-rtl) · [Read the ISA](isa.md) · [Inspect the build](reviewed-build.md) · [Browse all experiments](experiments.md)

A device sends a pulse that stays high for 21 clocks. Should the receiver reject it or select output 1? PinSeq24 can do either. The designer supplies a calibration sequence, then changes the program in the same 384-byte store. The response still starts six clocks after the first low sample.

The design separates **what to send** from **when to drive the pins**. The host can afford to search schedules and fit a classification rule before a transaction. The chip executes the resulting instructions against synchronized inputs. This split is useful when the peer determines the next action and a host round trip would make the response time unpredictable.

## Read the trace

![Two trials of the same input, aligned at the first low sample](figures/retraining.svg)

The figure uses [Exp 15](https://github.com/Chu-PoJui/Jane-Street-Asic-Competition/actions/runs/53230437182), artifact `pinseq24-exp15-gate`, RTL streams `initial/stream.gz` and `shifted/stream.gz`. In `events.csv` select `kind=transfer` and `case=35`. Align clocks F−21 through F+11 at F=1676 and F=2028 respectively. These are separate loads. P0 is the input, P1–P7 are enabled outputs. The host input bus remains constant during each stream.

| Image | First accepted band | Decision at width 21 | High output interval |
| --- | --- | --- | --- |
| Initial · 27 words | 13–19 clocks | Unknown, P7 | F+6 to F+9 inclusive |
| Retrained · 27 words | 21–27 clocks | Class 1, P1 | F+6 to F+9 inclusive |

The two-stage synchronizer presents the fall to WAIT at F+2. Three balanced comparisons take the next three clocks. The output issues at F+6. The output lasts three clocks and remains asserted through the one-clock branch to the clear instruction. At the nominal 60 MHz target this is 100 ns from F to reply. An asynchronous pin transition adds sampling uncertainty.

**Reproduce the decision.** From a Linux or WSL checkout with Python 3.10+ and Icarus, use a fresh directory. The following two RTL labs and the schedule selector use the standard library.

```bash
lab=$(mktemp -d)
python3 tools/run_exp15.py --out "$lab/response"
python3 tools/audit15.py "$lab/response"
echo "$lab/response/report.html"
```

Open that file, select **Shifted input** and switch profiles. Inspect `initial/respond.asm` and `shifted/respond.asm`. To fit your own bands edit a copy of [widths15.json](../programs/widths15.json) and follow [the compiler and loader example](exp15.md#try-a-different-pulse-alphabet). A new calibration requires host participation. The response program runs autonomously after START.

The test used 84 calibration measurements and 2,400 stimulus pulses across three profiles. All 21 shifted probes went from unknown to the intended class. Twelve early rises were missed and twelve valid substitutions looked like another class. [The audit](../tools/audit15.py) checks each port sample against the expected response, including the losses. The model infers separated width bands. The user assigns meaning to them.

## Why the instruction timing matters

![Host, program store, sequencer, queues and peer](figures/system.svg)

Each instruction has a visible issue cost. A timed action of duration N can issue its successor N clocks later. LOOP, PUSH and ordinary branches consume one clock each. The [timing assembler](timing24.md) can budget these costs and balance paths. A WAIT needs a separate bound because the peer sets the arrival time.

That detail changes what fits on the chip. A [capture loop](../programs/capture13.asm) collects 64 samples in the eight-byte RX queue. At a period of three clocks the eighth shift takes one clock, PUSH takes one and LOOP takes one. Dropping the period to two clocks leaves no room for LOOP, so the compiler unrolls the code. The image grows from 15 to 76 words. A second bank makes this schedule possible while preserving the legacy loading mode.

[Exp 13](exp13.md) reproduced 10,752 sampled levels over 168 finite windows. Transitions between samples can disappear. [Exp 14](exp14.md) uses a repeatable, trigger-aligned source to interleave phases. Timing-compensated loops increased exact 256-clock replays fitting the store from 27 to 34 of 40 stable trials. Six exceeded the budget. One separate unstable input was rejected. Phase-correlated drift can still fool calibration.

For conventional buses, [one 102-word program](../programs/mix11.asm) serviced UART, SPI and I²C sequentially for [16,384 transactions](evidence/exp11_status.txt). An external selector chooses the next role. The host can supply and drain bytes while the sequencer handles pin timing.

## A correct reply can still hide a fault

[Exp 16](exp16.md) changes the wire format. A cooperating sender transmits a marker, a data width and a check width. The receiver rejected all 72 single substitutions in the test matrix. Two coordinated substitutions can form another legal pair. That happened silently in 36 of 162 trials.

[Exp 17](exp17.md) then asks what the sender knows after a reply goes missing. Two simulated instances run different programs. The channel can suppress a request, damage it or drop its acknowledgment. Each direction has a modeled one-clock delay. The sender allows three attempts total. Neither host chooses the retry.

| Observation | Result | Interpretation |
| --- | ---: | --- |
| Confirmed on attempt one | 43/96 | First-attempt prefix of the same seeded trials |
| Confirmed within three attempts | 85/96 | Retries added 42 confirmations |
| Accepted by the receiver | 90/96 | Five accepted commands remained unconfirmed |
| Accepted more than once | 17/96 | Duplicate side effects are possible |

These are counts for seed 170024 and the [specified fault mix](exp17.md#17--bounded-retries). In a separate directed test, stuck-high feedback caused false success. An ACK alone cannot establish exactly-once delivery.

[Exp 18](exp17.md#18--indicator-display) decodes the receiver's actual shift and latch pins with a digital 74HC595 model. Nine of 30 directed trials repeated a write. Writing an absolute display pattern twice leaves the same final output. An increment command would have a different consequence.

## Try a tighter deadline

Continue in the same shell. The [Exp 19 selector](../tools/select19.py) searches 16 compiled and simulated schedules. No synthesis run is needed.

```bash
python3 tools/run_exp17.py --out "$lab/link"
python3 tools/audit17.py "$lab/link"
python3 tools/select19.py "$lab/link/schedules.csv" --budget 72 --min-ticks 4 --deadline 90 --out "$lab/choice"
echo "$lab/link/report.html"
```

Compare **Ack Loss** with **Lost All**. Inspect `choice.json` in the choice directory. The selected receiver uses 72 words, unroll factor 2 and four-clock setup and high durations. It latches at clock 90 relative to the final receiver input fall. Rerun the selector with `--deadline 89` and a fresh output path. It must reject the request. At the same four-clock durations, relaxing the word budget to 88 allows a latch at 85 clocks. All 16 schedules keep the reply edge at +6.

## How much confidence is justified?

- **Observed behavior.** The SPI monitor detects 2,088/2,472 fault cases with a stable peer. Moving MISO around the sample boundary exposes the other 384. The [coverage table](evidence/spi4c_coverage.csv) counts each injected case once.
- **Proof.** [Formal checks](formal7.md) cover 118 named assertions including strengthening invariants, a separate FIFO history proof and 23 reached covers. The exhaustive one-pulse proof concerns the [fixed five-clock responder](responder.md). Exp 15's generated six- and seven-clock responses have simulation evidence.
- **Implementation.** [Three-corner timing](reviewed-build.md) and hosted precheck address the physical design. The long campaigns use selected functional gate traces without SDF. [Energy comparisons](exp12.md) are estimates on fixed physical inputs.
- **Review and AI.** The [verification guide](verification.md#ai-use-and-confidence) describes AI assistance, independent checks and deliberate counterexamples. Hardware bring-up, pad timing and measured energy remain open.
