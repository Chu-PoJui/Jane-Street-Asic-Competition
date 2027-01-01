# Experiment 15 · Learn, classify and respond

Can a host learn width classes from an unlabeled calibration sequence and generate a program that responds to later pulses without real-time host traffic?

**Yes, for separated high-time bands with a sufficient low interval.** A 21-clock pulse triggers P7 (unknown) on the original program and P1 after retraining. Both responses start six clock cycles after the falling edge. These two programs run on the same hardware. Class numbers indicate increasing width. The user supplies the interpretation of each class.

## Try a different pulse alphabet

From the repository root, use Python 3.10+ with a fresh output directory. The compiler only needs the standard library.

```bash
python3 tools/learn15.py programs/widths15.json --out test/sim_build/learn15
diff -u programs/respond15.tasm test/sim_build/learn15/respond.tasm
```

The [input](../programs/widths15.json) is a flat array of high times in clocks, in acquisition order. Try a different set in a new directory.

```bash
mkdir -p test/sim_build
echo '[9,10,11,10,10,28,29,30,29,29]' > test/sim_build/two.json
python3 tools/learn15.py test/sim_build/two.json --out test/sim_build/two
```

That example maps widths 8–12 to P1 and 27–31 to P2. Other captured widths go to P7. Inspect the fitted bands in `model.json`, timing contracts in `respond.json`, and generated code in `respond.tasm` and `respond.asm`. Each `respond.bin` word occupies three bytes, least significant byte first. The [portable loader](../host/pinseq_host.py) accepts this format. With a connected transport as described in [bring-up](bringup.md), use the existing Host instance.

```python
with open("test/sim_build/two/respond.bin", "rb") as f:
    host.load_binary(f.read())
host.start()
```

Hold P0 low during programming and startup, leaving at least eight clocks after START before the first rise. Only the external source drives P0. The program drives **all** P1–P7, including unused pins held low. No command is needed during a valid stream. An idle or stuck-high timeout releases the pins and requires explicit recovery.

## 15A · Measure unlabeled pulses

The [runner](../tools/run_exp15.py) uses Experiment 13's single-pulse timestamp method. It loads the following four words once per dataset. During calibration the host issues one START per isolated pulse, waits for HALT, then reads the six elapsed nibbles. Training therefore requires a cooperative source. The training and response phases have separate program loads. Experiment 14's phase interleaving is unnecessary for a single high interval.

```asm
TMO 8192
WAIT 0 RISE START 1
WAIT 0 FALL STOP 1
HALT RELEASE
```

The host compiler receives only measured elapsed values. The separate test oracle knows the stimulus centres. For each centre, the test sends offsets −2, −1, 0, 0, 0, +1, +2 in shuffled order. The three profiles below use 84 measurements in total.

## 15B · Learn a decision rule

The [learner](../tools/learn15.py) sorts integer widths and starts a group whenever the next gap exceeds three clocks. It infers 2–6 groups, each requiring at least five measurements and a maximum span of six clocks. It expands each group's extrema by one clock by default. The CLI supports an explicit margin of 0–4 clocks. Expanded bands must lie within 2–8190, leaving room for both reject tails and the upper exclusive 13-bit threshold. Adjacent bands need at least one rejected integer width between them. Invalid training aborts before writing an image.

| Dataset | Source centres | Learned inclusive intervals | Words | Latency | Minimum low |
| --- | --- | --- | ---: | ---: | ---: |
| Initial | 16, 36, 64 | 13–19, 33–39, 61–67 | 27 | 6 | 10 |
| Shifted | 24, 48, 76 | 21–27, 45–51, 73–79 | 27 | 6 | 10 |
| Six | 12, 25, 39, 55, 69, 86 | 9–15, 22–28, 36–42, 52–58, 66–72, 83–89 | 47 | 7 | 11 |

All times are clocks. This deterministic clustering rule assumes separated distributions. Closely spaced classes can merge and a persistent spurious cluster can appear valid. A known class count or protocol semantics cannot be recovered in general from widths alone.

## 15C · Compile and execute

Each class contributes two cuts, its lower endpoint and one past its upper endpoint. The compiler emits a binary tree of BGEW instructions over the resulting 2K+1 intervals. Less-than falls through. The [Exp 6 timing assembler](timing24.md) balances every leaf from the successful falling-edge WAIT, then checks the emitted words again. See the [checked-in timing program](../programs/respond15.tasm).

Let F be the first external clock sampling low after the pulse. The two-stage synchronizer presents FALL at F+2. After the matching WAIT and a balanced comparison depth of ceil(log2(2K+1)), the reply starts at F+L, where L = 3 + ceil(log2(2K+1)). OUTM drives a one-hot value for three clocks and BR AL clear supplies a fourth. Clearing and branching back consume two more clocks. The next WAIT can see a synchronized rise at F+L+6, so the external gap must be at least L+4 clocks. There is no edge queue. At the nominal 60 MHz target, six and seven clocks correspond to 100 and 116.7 ns.

## 15D · Tests and counterexamples

Each profile has a single load and START for the response stream. All 153,419 recorded stream clocks keep the dedicated host input constant. The scoreboard checks the driven value and directions every clock, including idle periods. Counts below overlap only where explicitly indicated.

| Stimulus | Observed result |
| --- | --- |
| 21 shifted probes applied twice | All 21 produced P7 with the initial image. The retrained image classified all 21 correctly. The two distributions are intentionally disjoint. |
| 1,536 seeded jitter probes, offsets −3 through +3 | All returned the intended class. Some widths also occur in calibration. |
| 384 offsets of ±4, ±5 or ±6 | All returned P7. |
| 12 substitutions into a different valid band | All silently returned a different class. Width alone cannot detect a valid substitution. |
| 12 sets of gap tests at minimum −1, minimum, minimum +1 | The 12 early follow-up rises were missed. The other 24 follow-ups were received. |
| Additional probes | 288 width sweeps (1–96 for each profile), 60 boundary probes and six one- or two-clock glitches. |

The 2,400 pulses include both members of every gap pair. PASS includes the predicted losses and aliases. Separately, idle and stuck-high tests exhaust the 8,192-check WAIT budget, verify fault 4 and output release, then CLEAR, reload and exercise a valid reply. Three deliberately corrupted programs change a threshold, a delay and a response pin. The pin checker catches all three.

## 15E · Reproduce and inspect

Use Linux or WSL with Icarus and vvp. Each runner invocation requires a new results directory. Add `--quick` for a 180-pulse smoke run.

```bash
python3 test/exp15_checks.py
python3 tools/run_exp15.py --out test/sim_build/exp15-rtl
python3 tools/audit15.py test/sim_build/exp15-rtl
```

Open `report.html` in that directory. Select **Shifted input**, then switch the training set from **Initial** to **Shifted**. Use **Missed rise** and **Silent alias** for counterexamples. The latter is available in full runs. The viewer plots the recorded P0 input and the logical OR of response bits. The caption identifies the active pin.

For functional gates use matching Icarus 13 and vvp 13. Save [v1.0.0 tt_submission.zip](https://github.com/Chu-PoJui/Jane-Street-Asic-Competition/releases/download/v1.0.0/tt_submission.zip) in the repository root. Preparation verifies the release commit and netlist, and fetches hash-pinned PDK models. For offline use pass `--models DIR` to the preparation tool.

```bash
python3 tools/prepare13.py --submission tt_submission.zip --out test/sim_build/exp15-bundle
python3 tools/run_exp15.py --gate-bundle test/sim_build/exp15-bundle --out test/sim_build/exp15-gate
python3 tools/audit15.py test/sim_build/exp15-gate
```

- The [static decoder](../test/exp15_checks.py) independently checks five generated binaries for every width 1–8,192, totaling 40,960 width/image pairs, and tests 15 invalid training requests. This is bounded instruction-level checking.
- The targeted functional gate comparison covers all training reads, reset, load, START and the 180 directed pulses up to their final gaps. The three pairs match across 23,596 cycles. The seeded stress suffix, mutations and timeout recovery are RTL-only. There is no SDF. The inherited 16 ns bench measures digital clock counts. Silicon, asynchronous jitter, pad timing and metastability remain untested.
- The [audit](../tools/audit15.py) recovers edges from the recorded waveform, checks rearm and pin ownership, verifies recompiled images and compares paired trace bytes and hashes. Each `stream.gz` record contains five bytes in order P0, ui_in, uo_out, uio_out, uio_oe. Paired `rtl.gz` and `gl.gz` contain the final three output bytes per clock. Audit an extracted [workflow](../.github/workflows/exp15.yaml) artifact by passing the directory containing `status.txt`. Compact evidence omits the full traces.
- AI assisted with implementation, tests, reporting and documentation. A separate stimulus oracle, decoded instruction schedules, intentional failures and targeted gate simulations constrain the reported claims.

Reference [summary](evidence/exp15/status.txt) · [profiles](evidence/exp15/profiles.csv) · [case breakdown](evidence/exp15/breakdown.csv) · [controls](evidence/exp15/controls.txt) · [gate pairs](evidence/exp15/gate.csv) · [tool versions](evidence/exp15/metadata.json)
