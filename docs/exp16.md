# Experiment 16 · Pulse pair integrity and resynchronization

**Question.** Can the same receiver detect a pulse that changes into another valid symbol? [Experiment 15](exp15.md) established that a single measured width cannot distinguish such a change. Here a cooperating sender adds a second symbol and a frame marker. This changes the wire protocol. Existing single-pulse transmitters still need the original receiver.

**Result.** On the three- and six-class datasets, the original receiver silently accepted all 36 directed substitutions of the data symbol. The framed variant rejected the same 36 changes and all 36 substitutions of the check symbol. The trade-off is an approximately fourfold increase in clean message time. A change to another legal pair still passes.

## Run and inspect

Use Python 3.10+, Icarus Verilog and a matching vvp runtime on Linux or WSL. Run from the project root. Pick an unused output directory for each new simulation.

```bash
python3 test/exp16_checks.py
python3 tools/run_exp16.py --out test/sim_build/exp16-rtl
python3 tools/audit16.py test/sim_build/exp16-rtl
```

Open `report.html` in the results directory to compare the two receivers on a substituted pulse. The traces are actual top-level samples and have individual clock scales. Add `--quick` to the runner for the 78-record directed subset. The audit also works on an extracted [workflow](../.github/workflows/exp16.yaml) artifact. Point it to the directory containing `status.txt`.

To generate a receiver for another pulse alphabet, edit a copy of [the original widths](../programs/widths15.json) or [the six-class set](../programs/widths16_six.json). The inputs are measured calibration values from [the Exp 15 gate job](https://github.com/Chu-PoJui/Jane-Street-Asic-Competition/actions/runs/53128366169). The [compiler](../tools/code16.py) reuses Exp 15's clustering rule, requires the top of each expanded band to be below 96 and emits a model, assembly and little-endian 24-bit binary.

```bash
python3 tools/code16.py programs/widths15.json --out test/sim_build/pair-demo
diff -u programs/pair16.asm test/sim_build/pair-demo/pair.asm
```

With a connected [host transport](bringup.md), load `pair.bin` using `host.load_binary(blob, extended=len(blob)>192)` and call `host.start()`. Keep P0 low through programming and at least eight clocks after START. P0 is the input and P1–P7 are all driven outputs. The main experiment runs each receiver in one uninterrupted stream after START. The host can remain quiet while the sender meets the timing contract.

## 16A · Wire format

For K classes, send a marker, a data pulse in class i and a check pulse in class (i mod K)+1. Each symbol is a high interval separated by low clocks. The measured marker may be 96–8,192 clocks. The normal test marker is 100. Every new marker abandons any partial frame and arms the first-symbol wait. Widths 1–95 outside known bands are invalid data. Keep each low interval at least max(10, 2K+3) clocks. A wait that exhausts 8,192 checks faults and releases outputs. A new marker cannot recover a halted receiver. Use CLEAR and reload after a timeout.

| Example for three classes | Pulse widths in clocks | Observed response |
| --- | --- | --- |
| Intended message | 100, 16, 36 | P1 |
| Only data changes | 100, 36, 36 | P7 rejection |
| Only check changes | 100, 16, 64 | P7 rejection |
| Both change to a legal pair | 100, 36, 64 | P2, silently wrong |
| Missing check, then new frame | 100, 16, 100, 36, 64 | Only P2 for the new frame |
| Extra legal prefix | 100, 64, 16, 36 | P3, silently wrong |

The third symbol in a completed frame causes a four-clock reply. Unframed pulses are ignored. Incomplete frames produce no immediate reply. No retransmission or correction is implied.

## 16B · Where the state lives

The [generated program](../programs/pair16.asm) branches on captured width into a separate second-symbol WAIT for each data class. The PC remembers the first class. The second width overwrites the timestamp register safely because only the expected check interval is needed. The invalid-data path consumes the check pulse and emits P7. Each of these WAIT sites also recognizes another marker.

Let F be the clock at which the external check pulse is first sampled low. The synchronizer supplies FALL at F+2. A marker comparison and two interval comparisons, or equivalent DELAY padding, place OUTM at F+6. Three OUTM clocks and a branch hold the one-hot reply for four cycles. Output clear and the return branch finish before the next synchronized rise for a ten-clock gap. First-symbol classification can require a longer gap because it uses a descending search. The program occupies 11K+19 words. The six-class image exercises the upper bank.

## 16C · Cost of detection

| Classes | Receiver | Words | Low gap | Reply latency after final required fall | Mean clean clocks per message |
| ---: | --- | ---: | ---: | ---: | ---: |
| 3 | Single | 27 | 10 | 6 | 48.667 |
| 3 | Framed | 52 | 10 | 6 | 207.333 |
| 6 | Single | 47 | 11 | 7 | 58.667 |
| 6 | Framed | 85 | 15 | 6 | 240.333 |

Each mean gives equal weight to each nominal class, includes the final low gap and excludes setup and loading. The framed cost includes the 100-clock marker and all three gaps. These schedules take 4.26× and 4.10× as many clocks per message. Six clocks correspond to 100 ns at the nominal 60 MHz target. That latency begins after the check pulse. The complete message takes longer.

## 16D · Error matrix and negative controls

The [runner](../tools/run_exp16.py) tests 1,130 records across four streams with 198,997 host-quiet clocks. Records include faults, clean messages, partial frames and follow-ups. The matrix counts below exclude repeated demonstration cases.

- Per K, each data class has K−1 alternate legal data symbols and K−1 alternate legal checks. The code uses a one-to-one successor mapping. Changing just one of the two classes cannot produce another legal pair. All 72 such changes across K=3 and K=6 signaled P7.
- When both symbols change, K(K−1) of the K(K−1)² ordered changes form another valid pair. Across both alphabets, 126 of 162 were rejected and 36 passed silently. These deterministic proportions describe this enumeration only.
- All 256 framed jitter cases passed with independently seeded integer offsets within ±3 clocks. Both deliberately inserted legal prefixes caused an early wrong reply. All 262 immediately following clean framed messages were correct, including after dropped pulses and partial frames.
- The [word decoder](../test/exp16_checks.py) checks every ordered pair of data widths 1–95 for five generated alphabets, totaling 45,125 pairs. It checks restart at four marker widths, bank selection and rearm. Three RTL mutations change a threshold, balancing delay and marker cutoff. All were detected.

## 16E · Targeted functional gate check

Use Icarus 13 and vvp 13. Save [the v1.0.0 submission](https://github.com/Chu-PoJui/Jane-Street-Asic-Competition/releases/download/v1.0.0/tt_submission.zip) in the root as `tt_submission.zip`. The preparation tool checks the release SHA and file hashes, fetching pinned IHP models unless supplied via `--models DIR`.

```bash
python3 tools/prepare13.py --submission tt_submission.zip --out test/sim_build/exp16-bundle
python3 tools/run_exp16.py --gate-bundle test/sim_build/exp16-bundle --out test/sim_build/exp16-gate
python3 tools/audit16.py test/sim_build/exp16-gate
```

The gate comparison covers reset, load, START and the 78 directed prefix records through the final low gaps. Four pairs matched over 21,416 cycles. The full matrix, jitter suffix and program mutations run on RTL. No SDF is used. The digital bench does not measure pad timing, metastability or silicon behavior. These changes leave the RTL and physical constraints untouched.

The [offline audit](../tools/audit16.py) extracts widths from actual sampled inputs, checks replies against a separate protocol decoder, verifies constant host input, compares generated images and checks the paired gate trace hashes. Each single.gz or pair.gz record contains P0, ui_in, uo_out, uio_out and uio_oe. Paired traces contain the three output bytes. AI assisted with the generator, checks, report and documentation. Independent decoding, single-pulse controls, known undetectable changes and gate comparisons bound the claims.

[Summary](evidence/exp16/status.txt) · [Costs](evidence/exp16/profiles.csv) · [Breakdown](evidence/exp16/breakdown.csv) · [Controls](evidence/exp16/controls.txt) · [Trace hashes](evidence/exp16/gate.csv) · [Inputs](evidence/exp16/metadata.json)
