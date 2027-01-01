# Experiment 14 · Adaptive waveform capture and loop compression

Can the existing eight-byte RX FIFO and 128-word program store reproduce a 256-clock single-wire signal? The key assumption is that the source can repeat the same waveform at the same trigger phase. [Experiment 13](exp13.md) covers single captures. This experiment trades repeated triggers and host computation for finer time resolution and smaller replay programs.

**Result.** Of 40 stable inputs, 34 replayed exactly and six exceeded the compiler's budget. A separate unstable trial was rejected. The measured replay error was zero across 8,704 active clocks on accepted inputs. The compiler made seven additional exact images fit. The tests also exhibit an undetected change in the source, described below.

## Reproduce from the repository root

Use Python 3.10+ and Icarus Verilog with its matching vvp runtime. Use a new output directory for every run. The scripts use the Python standard library.

```bash
python3 test/exp14_checks.py
python3 tools/run_exp14.py --out test/sim_build/exp14-rtl
python3 tools/audit14.py test/sim_build/exp14-rtl
```

Open `test/sim_build/exp14-rtl/report.html` in a browser. For an 11-trial smoke test add `--quick` to the runner. To regenerate the [five-word sample](../programs/replay14.asm) from measured calibration bytes, run

```bash
python3 tools/adapt14.py test/sim_build/exp14-rtl/fast_0/sweeps.json --out test/sim_build/exp14-demo
diff -u programs/replay14.asm test/sim_build/exp14-demo/replay.asm
```

The JSON input consists of two arrays, each containing four 16-digit hex strings in phase order. Each string contains eight bytes in FIFO order, earliest sample at bit zero. The offline tool emits the selected capture programs, replay assembly, little-endian 24-bit binary and choice metadata directly from these sweeps. The simulation runner additionally measures a fresh acquisition and checks it before loading replay.

For targeted functional gates, use Icarus 13 and vvp 13 with [the v1.0.0 submission archive](https://github.com/Chu-PoJui/Jane-Street-Asic-Competition/releases/download/v1.0.0/tt_submission.zip) saved as `tt_submission.zip`. Preparation checks the release commit and hashes of the netlist and downloaded IHP models. Use `--models DIR` with local copies for offline preparation.

```bash
python3 tools/prepare13.py --submission tt_submission.zip --out test/sim_build/exp14-bundle
python3 tools/run_exp14.py --gate-bundle test/sim_build/exp14-bundle --out test/sim_build/exp14-gate
python3 tools/audit14.py test/sim_build/exp14-gate
```

The [workflow](../.github/workflows/exp14.yaml) runs these campaigns on relevant pushes or manual dispatch and uploads the report, tables, example programs and paired traces. To audit a downloaded artifact, extract it and pass the directory containing `status.txt` to the audit script. The compact repository evidence omits the raw trace pairs.

## 14A · Acquisition

PinSeq24 runs a 15-word capture program, first waiting for a rising trigger on P1. P0 carries data and P7 marks activity. For trigger sample T, phase p selects the first external sample at T+2+p. Subsequent samples occur four clocks apart. The device fills RX with 64 bits and halts. The host reads eight bytes and rearms for each new trigger. Only the WAIT duration changes between phases. The original RTL, constraints, loader and assembler are checked against the [frozen hashes](../tools/exp13_frozen.json).

| Equivalent spacing | Phases captured | Fresh triggers | Reconstruction |
| ---: | --- | ---: | --- |
| 4 | 0 | 1 | Hold each level for four clocks |
| 2 | 0, 2 | 2 | Interleave, then hold for two clocks |
| 1 | 0, 1, 2, 3 | 4 | Interleave all samples in time order |

At a nominal 60 MHz a single pass samples at 15 Msps. One-clock equivalent resolution requires four separate occurrences. A one-shot transient cannot be recovered this way. The functional bench uses a 16 ns test clock and synchronous stimuli. All comparisons use integer clocks. Pad delay, jitter, metastability and board operation remain unmeasured.

## 14B · Selection and calibration cost

The [host tool](../tools/adapt14.py) compares two complete sweeps, eight captures per input. A changed byte rejects calibration. It reconstructs three candidate windows solely from FIFO data. It counts disagreements against the full interleave, compiles each candidate and chooses the fewest fresh passes within the memory and error budgets. Defaults are 128 words and zero mismatched clocks. The independent stimulus is available to the checker only. For replay, disable the external P0 driver. The engine drives P0 and P7 until HALT RELEASE. Align comparisons to the first active marker cycle.

Seven exact trials needed one fresh pass, seven needed two and twenty needed four. That costs 101 fresh acquisitions versus 136 for four phases on every accepted case, a 25.7% reduction **after calibration**. Including all 41 trials, the campaign used 328 calibration acquisitions plus 101 fresh acquisitions. Calibration alone already provides a full window. Fresh captures exercise reuse of the selected plan. For the 34 accepted sources, reusable calibration costs 272 triggers. Under the same stable mix, 272 + 101N first beats 136N at eight subsequent rounds. This counts triggers only, excluding host time and rejected sources.

## 14C · Timing-preserving loops

Flat run-length encoding uses SETIO to start the marker, DELAY for any excess first duration, PIN for later runs and HALT RELEASE to stop. Dynamic programming chooses the shortest representation within a restricted grammar of complete runs and non-nested loops. A body repeats an even number of runs. COUNT consumes a pre-roll clock or takes one clock from a preceding literal. LOOP consumes one clock on **every** iteration, including fall-through, so the final run in the body must contain at least two clocks. Consecutive loops need a compensating literal between them. Rejection only means this compiler found no fitting exact candidate within its grammar.

For `fast_0`, the source repeats `0011` 64 times. Flat encoding needs 128 runs plus HALT. In the compiled program COUNT executes before P7 rises. Each iteration occupies two low clocks and two high clocks, with the second high clock supplied by LOOP. The result occupies five words and spans exactly 256 active clocks.

```asm
COUNT 64
repeat0: SETIO 0x81 128 2
PIN 0 1 1
LOOP repeat0
HALT RELEASE
```

## 14D · Measurements and limits

| Metric | Reference result |
| --- | --- |
| Stable images fitting 128 words | 27/40 flat, 34/40 with loops |
| Words summed over the same 34 exact images, including HALT | 1,929 flat, 1,047 compiled, 45.7% smaller |
| Source disagreements on those windows | 1,794 for the modeled phase-0 hold, 0 for measured adaptive RTL replay |
| Cases rejected by budget | Five dense random windows and one alternating single-clock pattern |
| Functional gates | Four exact and two rejected cases, 57,869 paired port cycles, zero differences, no SDF |

The [policy sweep](evidence/exp14/policy.csv) recomputes decisions from measured candidate costs. At zero error, 16, 32, 64 and 128 words admit 15, 17, 31 and 34 stable cases. With 128 words, allowing one wrong clock per window would reduce fresh triggers from 101 to 80 and introduce seven wrong clocks in total. These relaxed settings are offline estimates. The RTL campaign loads exact images only.

## 14E · Falsification and audit

- The [runner](../tools/run_exp14.py) drives predetermined patterns with seed 140024, checks each FIFO byte against the trigger-relative stimulus, checks output enables and compares replay against the original source one clock at a time. A missing LOOP correction and an incorrect COUNT produce 320 and 252 active clocks respectively. Both are detected.
- In a separate negative control, each phase p sees zero at indices congruent to p modulo four and one elsewhere. Both sweeps read all zeros. The selector accepts a constant image even though each individual source has 192 high clocks. Matching sweeps alone cannot establish repeatability.
- The [independent instruction decoder](../test/exp14_checks.py) tests 256 eight-clock motifs and 512 seeded windows. It checks 628 fitting binaries, including 529 using loops, and verifies rejection of 140 oversized schedules.
- The [audit](../tools/audit14.py) reconstructs the phases from 429 FIFO payloads, checks 120 candidate records, evaluates 20 policy settings and validates available paired traces and hashes. Each trace stores three bytes per cycle in uo_out, uio_out, uio_oe order. The full run includes reset, loading, FIFO access and replay. The targeted comparison uses the released netlist without delay annotation. Physical sign-off is unchanged.
- AI assisted with the compiler, tests, workflow and documentation. Independent binary decoding, pin-level simulation, deliberate failures and targeted gate comparisons bound the claims here.

See the [summary](evidence/exp14/status.txt), [trial outcomes](evidence/exp14/cases.csv), [FIFO bytes](evidence/exp14/captures.csv), [candidate costs](evidence/exp14/frontier.csv), [controls](evidence/exp14/controls.txt), [paired hashes](evidence/exp14/gate.csv) and [tool versions and input hashes](evidence/exp14/metadata.json).
