# Experiment 13 · Protocol Learning & Replay

**Question.** Can the released PinSeq24 capture an unfamiliar digital waveform, reconstruct its sampled representation on the host, and replay it on the same silicon design without a protocol-specific RTL block?

This experiment is a finite, one-channel waveform recorder and programmable replay engine. It learns sampled levels. It does not identify a protocol's semantic fields, infer its clock, recover a continuous analog waveform, or capture a multi-wire bus. Input trigger and sample period are provided by the user. It uses unchanged [v1.0.0](https://github.com/Chu-PoJui/Jane-Street-Asic-Competition/tree/v1.0.0) hardware.

## 13A · Analysis and instruction scheduling

The existing timestamp interval is 24 bits and can be read when the engine stops. There is no instruction to copy that register into RX, no pending edge queue, and no simultaneous capture and replay. Reading multiple live timestamp nibbles while a new interval is written could produce an incoherent value. We use two separate modes:

- A four-word single-pulse characterization program with adjacent WAIT RISE START and WAIT FALL STOP instructions. The host reads elapsed after HALT.
- A triggered, uniformly sampled capture image. SHIN writes one bit into an eight-bit RX register. PUSH transfers a complete byte into the existing FIFO. The host drains all eight bytes after capture, so it need not service the FIFO during acquisition.

A SHIN samples at issue, and its duration is the number of clocks before the next instruction can issue. Both PUSH and LOOP consume one clock. A uniform sample interval D requires compensation at byte boundaries.

| Capture configuration | Words | Clocks/sample | Nominal rate at 60 MHz | Samples/window |
| --- | ---: | ---: | ---: | ---: |
| Unrolled capture | 76 | 2 | 30 Msps | 64 |
| Looped capture | 15 | 3 | 20 Msps | 64 |
| Looped capture | 15 | 4, 8, 16, 32 | 15, 7.5, 3.75, 1.875 Msps | 64 |

For D=2, every eighth SHIN uses duration 1, followed by PUSH. For D>=3, every eighth SHIN uses D−2, followed by PUSH and LOOP. At D=3 a PUSH and LOOP replace the two remaining hold clocks. Without an intervening PUSH, the register can retain only eight samples. This implementation does not support uninterrupted D=1 acquisition across byte boundaries. The unrolled 76-word image needs extended mode. The 15-word implementation is the checked-in [example](../programs/capture13.asm).

At the 60 MHz timing target, 64 samples at D=2 cover 128 clocks (about 2.13 μs of sampled-and-held replay), and at D=3 cover 192 clocks (3.20 μs). The first-to-last sample span is 63D clocks. The allowed D range is 2–4,096, but full waveform experiments sweep D=2–32. Generator/decoder boundary checks also cover D=4,095 and 4,096.

### Pin-level contract

- P0 is the observed signal; P1 provides an external rising start trigger. Keep P1 low until WAIT is armed.
- P7 is a capture-active marker; no other outputs are enabled during capture. P0 and P1 are inputs.
- T is the clock index at which the external trigger is first sampled high. The two-flop input synchronizer means WAIT consumes the transition at T+2. SETIO asserts P7 at T+3, and first SHIN issues at T+4. Its input value comes from clock T+2.
- The sample indices, defined at the external port, are T+2+iD for i=0..63. The marker remains asserted until HALT RELEASE, at T+4+64D. The external stimulus is predetermined and does not wait for the marker.
- The engine halts with eight bytes in RX FIFO; chronological sample zero is bit zero of the first byte. The host pops all eight bytes.
- For replay, disconnect/disable the external driver on P0. P0 becomes the reconstructed output, P7 marks the replay window. No subsequent host operation is required after START. HALT RELEASE makes both outputs high impedance.

The 16 ns functional testbench step is inherited from the host-loader test. All timing checks are in integer cycles. Nominal rates are calculated for 60 MHz, not measurements at the pad. The externally scheduled stimuli change away from active clock edges; asynchronous sampling phase and metastability are not characterized here.

## 13B · Capture and waveform reconstruction

The independent source constructs grid-aligned patterns, single-transition off-grid intervals, constant signals, alternating samples, dense random transitions and one-clock glitches. Its samples are calculated from the trigger index and chosen sample spacing, independently of the observed chip marker. The testbench uses only the public top-level ports. It checks marker timing, FIFO fill, exact chronological bits and output-enable release.

The host extracts samples from the eight bytes. Reconstruction uses a zero-order hold: each observed level occupies D clocks. For an isolated transition between two samples, the reconstructed edge occurs at the next sample, with 0..D−1 cycles of lag in this clock-aligned model. The final interval after sample 63 has no subsequent sample. More than one transition can be hidden between sample instants. Multiple transitions cannot be recovered from sampled levels alone.

## 13C · Automatic microprogram generation

[learn13.py](../tools/learn13.py) takes only the eight FIFO bytes plus D; it has no access to the source stimulus, protocol name or oracle. Run-length encoding merges identical bits. SETIO simultaneously raises the replay marker and selects the first data bit. PIN changes subsequent levels; DELAY extends a long run. Every instruction duration accounts for the issue cycle. The final HALT RELEASE terminates the replay exactly at the end of the reconstructed window.

Worst-case alternating samples use up to 66 words across the supported D range (including HALT). Long constant runs need as few as three words at the tested periods. An image exceeding 64 words is loaded in extended mode through the existing host API.

Generate standalone assembly and binary files:

```bash
python3 tools/learn13.py capture --period 2 --out /tmp/capture.asm
python3 tools/learn13.py replay --period 2 --hex aa55aa55aa55aa55 --out /tmp/replay.asm
```

The hex in this example is an illustrative eight-byte FIFO payload. For the actual lab, replay generation consumes the bytes returned by the simulation's host API. The runner saves both real binaries and decoded sample data.

## 13D · Verification, reference results and limitations

Reference tests on the exact released hardware and Icarus 13 are included in [evidence/exp13](evidence/exp13/). The source seed is 130024; eight distinct seeds per random profile per period. Constant, alternating and glitch cases use one seed.

| Evidence | Observed reference result |
| --- | --- |
| Static generator/decoder checks | 54 replay schedules, nine capture configurations and three rejected spacings |
| RTL capture/replay | 168 windows, 10,752 sample-grid comparisons, 116,480 replay clock comparisons, zero mismatches |
| Grid-aligned/constant/alternating | 66 windows, zero source-cycle differences |
| Off-grid, one transition per interval | 48 windows, no unresolved edges; 1,036 source edges, maximum lag D−1 over the sweep |
| Dense random source | 48 windows; 15,130 of 16,618 source transitions unresolved |
| Sub-grid glitch control | Six windows, all six one-clock glitches hidden (12 unresolved transitions) |
| Independent timestamp experiment | Ten widths (1–4,096 clocks), zero sampled-width error |
| Negative controls | Seven expected outcomes, including rejected D=1, timeout, ninth FIFO PUSH and three instruction mutations |
| Functional gate replay | Six waveform windows + three timestamp trials; 18,772 port cycles, zero differences; no SDF |

The off-grid windows intentionally have 5,378 source-to-replay cycle disagreements due to quantization. Dense and short-glitch stimuli produce additional losses; PASS means agreement with the independent sample-grid oracle and expected outcomes, not lossless reconstruction of those inputs. The ninth PUSH fault is a deterministic capacity test using the normal FIFO instruction, which retains previously committed bytes. The mutation controls change an actual capture/replay microprogram and require the checker to reject it.

Each paired gate case compares every settled top-level output (uo_out, uio_out, uio_oe), from reset and loader activity through capture/replay or timestamp readback. The gate runner verifies the netlist and PDK model SHA-256s. The local functional netlist is from the previously verified exact SHA 4ab20df; it is also the expected functional netlist hash for the release. This is targeted functional replay of an existing routed design, not a new physical build or general equivalence proof. The same-commit v1.0.0 GDS, STA and precheck are [recorded here](https://github.com/Chu-PoJui/Jane-Street-Asic-Competition/actions/runs/53010436258). A future submitted SHA still needs its own fresh checks.

## Run locally

Use Python 3.10+ and a matching Icarus compiler/runtime. The standalone test does not need cocotb. The normal RTL regression remains independent.

```bash
source test/.venv/bin/activate
python3 test/exp13_checks.py
python3 tools/run_exp13.py --quick --out test/sim_build/exp13-quick
python3 tools/run_exp13.py --out test/sim_build/exp13-rtl
```

Choose a fresh output path for each run, preserving existing measurements. Read status.txt first. INCOMPLETE means a check failed or execution was interrupted. Open report.html for summary tables and the aligned waveform, example/wave.vcd in GTKWave, or the CSV files. The VCD uses the 16 ns functional step and aligns the windows for visual comparison. It is generated from the source and actual sampled replay outputs, rather than an analog pin trace.

For the complete paired gate campaign, use matching Icarus 13 / vvp 13 and the v1.0.0 tt_submission.zip from the public release or archived run. The preparation tool verifies the embedded commit SHA and netlist hash and obtains the three PDK Verilog models at a pinned commit (or use --models with an offline directory containing those files).

```bash
export PATH="$HOME/.local/iverilog-13/bin:$PATH"
iverilog -V 2>&1 | head -1
vvp -V 2>&1 | head -1
python3 tools/prepare13.py --submission /path/to/tt_submission.zip --out test/sim_build/exp13-bundle
python3 tools/run_exp13.py --gate-bundle test/sim_build/exp13-bundle --out test/sim_build/exp13-gate
```

The [Exp 13 workflow](../.github/workflows/exp13.yaml) runs separate RTL and paired functional gate jobs on push. It uses the released submission asset (or its original release-description attachment) and verifies the exact netlist hash, model hashes and hardware source freeze. Artifacts contain the sample tables, example assembly/binaries and report; paired port traces are compressed CSV. CI installation uses the pinned Tiny Tapeout Icarus 13 package for the gate job.

AI-assisted code generation was used for the microprogram generator, independent stimuli, checking, CI, report and this document. Actual RTL simulation, measured port data, exact gate replay, and negative controls establish the results. No board measurements, asynchronous analog behavior, unbounded capture, simultaneous acquisition and replay, protocol-semantic inference or continuous multi-lane learning are claimed.
