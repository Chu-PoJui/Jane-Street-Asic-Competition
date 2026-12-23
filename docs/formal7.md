# Experiment 7 · Formal verification of a programmable protocol engine

Can a responder assembled by Experiment 6 select the correct output at the same clock offset for every legal pulse width? Which safety properties still hold if the loaded program or host requests are arbitrary?

**Result.** On the banked 128-word design, all 118 named assertions passed base-case checking and temporal induction. The existing FIFO history proof passed independently. All 23 cover goals were reached. Eight deliberate, isolated changes each produced the expected counterexample. The original RTL regression also passed all 38 tests.

![A one-clock input witness. Pin P1 rises at F+5 and remains high through F+8.](formal7.svg)

## A software timing contract checked on hardware

The runner compiles [responder.tasm](../programs/responder.tasm), compares all 16 words to the [hand-scheduled program](../programs/responder.asm) and builds a stimulus ROM. The [harness](../formal/exp7/responder.sv) writes those words into the real lower instruction bank, issues START once and drives P0. The upper bank and all initially unwritten words have arbitrary contents.

One arbitrary, constant 16-bit code represents the sampled width plus an offset. Specifically, **W = code + 1** with a 17-bit result. This includes both W=1 and W=65,536 without a wrap to zero. No output condition is assumed. Reset occurs on edge 0, the 16 writes on edges 1 through 16 and START on edge 17. The first high sample occurs on edge 20, after SETIO. The first low sample is **F = 20 + W**. All other input pins are low. No further host commands occur.

| Sampled high width W | Selected output | High mask | First high | First low |
| --- | --- | --- | --- | --- |
| 1–59 clocks | P1 | 0x02 | F+5 | F+9 |
| 60–119 clocks | P2 | 0x04 | F+5 | F+9 |
| 120–65,536 clocks | P3 | 0x08 | F+5 | F+9 |

The two input flops account for two clocks. WAIT accepts the fall at F+2. The two comparisons on the short and medium paths occupy F+3 and F+4. The long path uses the single padding cycle inserted by the assembler. Each path issues OUTM at F+5. The output is high through F+8 and the PC returns to the armed WAIT after edge F+10. The monitor observes the registered result of edge E in state E+1. The diagram uses the one-clock cover trace and labels physical sampling edges, not solver state indices.

The [schedule assertions](../formal/exp7/schedule.svh) check the PC, remaining time, timestamp, capture state, synchronizer and instruction sequence. [Bank checks](../formal/exp7/image.svh) require the real loaded words to equal the stimulus words. These are inductive invariants that must themselves pass. A separate external monitor checks direction, output mask, elapsed width, BUSY and fault. The checker never takes the expected latency from the assembler's timing report.

The proof covers one pulse for all 65,536 possible sampled widths with the specified start phase and no intervening reset. It stops checking after rearm. [Experiment 5](responder.md) separately tests repeated pulses, idle gaps and asynchronous phases. The core harness bypasses host serialization. The host and assembled top have separate properties below. No claim is made about analog metastability, inter-pad skew or asynchronous edge-to-pad delay.

## Safety under arbitrary inputs

| Scope | Named assertions | Reached covers | What is checked |
| --- | ---: | ---: | --- |
| [Core](../formal/exp7/core.svh) and [banks](../formal/exp7/bank.svh) | 57 | 11 | Loaded bounds, fetch integrity, PC, duration, countdown, timeout priority, fault isolation, TX data capture, mask and open-drain control |
| [Host](../formal/exp7/host.svh) | 17 | 4 | Nibble order, exact sixth-nibble load, partial START rejection, mode locking, ACK and snapshots |
| [FIFO](../formal/exp7/fifo.svh) | 7 | 4 | Occupancy, full exchange, flush, head stability and replacement |
| [Top](../formal/exp7/top.svh) | 10 | 3 | Real host, both queues, core, reset and deselection, byte conservation and fault behavior |
| [Responder](../formal/exp7/responder.sv) | 27 | 1 | End-to-end sampled timing from the core loader through GPIO and rearm |
| **Total** | **118** | **23** | Counts include strengthening invariants |

The first four harnesses require an asserted reset at the first edge. Subsequent resets, requests, data, readiness, clears and pin samples are unconstrained where exposed. This includes malformed command sequences. The host checks the sampled command domain. A real host must still obey the documented bundled-data handshake. A top-level cover trace can exploit any digital request pattern allowed by this model.

The [pre-existing FIFO proof](../formal/fifo8.ys) is also required. It checks a separate shift history against every valid circular-buffer slot and the observed head after reset or CLEAR. Its assertions are outside the 118. The historical compatibility comparisons against the older ISA in [Experiment 3](imem128.md) remain separate.

### Why these properties matter

- **Instruction integrity.** The checker follows one arbitrary constant 7-bit address, saving the bytecode when that address is appended. For every valid address, the corresponding physical slot must still match. The selected bank's local address must agree with the PC while busy. Both 64 × 24 arrays remain in the SMT model. No assumptions initialize program RAM.
- **Timeout boundary.** The reference budget counts the current opportunity with 17 bits. A legal WAIT, blocking PULL or blocking PUSH can succeed on the last opportunity. An unavailable operation times out on that opportunity. The stalled PC remains fixed and no byte transfers while blocked. Reset, CLEAR and a timestamp-wrap fault have their documented priorities.
- **Fault behavior.** A trap inhibits queue side effects, preserves the PC and data registers checked by the monitor, and releases output enables on the fault edge. Reset and deselection also gate OE directly. CLEAR resets the queues synchronously. Raw combinational strobes are distinct from committed queue transfers.
- **Scope of progress.** The generic core may intentionally loop. Local countdown checks and the responder proof establish specific timing guarantees. There is no general assertion that all programs halt.

## Reproduce

Start with [Experiment 6 at dd8f8b1](https://github.com/Chu-PoJui/Jane-Street-Asic-Competition/commit/dd8f8b1fe69addadba8f5fa8bd7e4a091cdebe15) and apply this lab. No files in the RTL, simulation suite, constraint set or GDS workflow change.

Use Python 3.10+, Git, Yosys including yosys-smtbmc, and Z3. The reference run used Debian 13, Yosys 0.52 and Z3 4.13.3. The [formal workflow](../.github/workflows/formal.yaml) installs those tools from Debian trixie in its own job. A branch push with the workflow installed runs it independently of GDS. Open the formal run summary and download the formal7 artifact for the same commit. This job needs no PDK or cocotb.

From the project root in Linux or WSL, with the tools on PATH, run

```bash
yosys -V
command -v yosys-smtbmc
z3 --version
python3 tools/run_formal7.py --quick
python3 tools/run_formal7.py --jobs 2
cat test/sim_build/formal7/status.txt
```

The optional quick run proves 91 assertions in four groups plus FIFO history. It skips the responder, covers and mutations. Its output goes to a separate formal7_quick directory. Use one job on a memory-constrained machine. The standalone ZIP accepts the same flags before installation. A ZIP uses its bundled monitors and the checkout's design. After editing the lab use the installed script.

The runner works in temporary copies and inserts monitors at unique checked source anchors. No instrumented or corrupted RTL is passed to synthesis for fabrication. The solver pipeline uses Yosys, yosys-smtbmc and Z3 directly. The FIFO history job uses Yosys SAT. Each new group requires a base check of four states and a successful temporal induction step. The four states specify the base window. The inductive result holds beyond that window under the stated assumptions. Disabling ROM inference for the stimulus case table keeps the ROM combinational in the induction step.

The coverage searches use bounds of 12, 13, 19, 14 and 34 states for core, host, FIFO, top and responder, respectively. A witness shows an example of reachability. It cannot by itself establish the universal claim. The counts describe the chosen properties and mutation set. They are neither line coverage nor a probability of defect freedom.

## Negative controls

Eight changes are applied to separate temporary copies. Counterexample generation keeps reset released after the initial reset and holds the separate clear input inactive when present. This restriction is used only in the mutation jobs. A tool error, a timeout, a missing VCD or failure of an unrelated assertion cannot qualify as a detection. The runner requires BMC failure at the expected assertion.

| Mutation | Expected assertion | BMC search bound in states |
| --- | --- | ---: |
| Allow fall-through to one word beyond the program | no_falloff | 6 |
| Leave OE active on open-drain release | od_release | 10 |
| Delay EVENT timeout by one opportunity | timeout_exact | 10 |
| Add one clock to a timed PIN | duration | 8 |
| Overwrite unselected GPIO bits | mask_data | 8 |
| Invert a bit on lower-bank write | word_intact | 5 |
| Permit START with a partial word | start_complete | 9 |
| Reject simultaneous pop and push when full | full_exchange | 12 |

## Read the evidence

Open `test/sim_build/formal7/status.txt` first. Only FULL PASS certifies completion of this campaign. A nonzero exit or INCOMPLETE invalidates the run. The solver logs of deliberate negative controls contain FAILED by design.

| File under the result directory | How to use it |
| --- | --- |
| summary.md | Read the per-group totals and negative controls |
| properties.csv | Look up every proved name, including invariants |
| covers.csv | Find a reachable scenario, its solver step and the associated VCD |
| mutations.csv | Compare the expected and actual assertions and open the counterexample VCD |
| manifest.json | Compare tool versions, HEAD tree and hashes of the proof inputs |
| image.json | Inspect the 16 machine words and the assembler's path balancing report |
| core/base.log and core/induction.log | Check base and induction separately for the core |
| history/sat.log | Check the original FIFO history proof |
| responder/cover0.vcd | View a one-clock pulse, the two synchronizer stages and the four high clocks |
| late_timeout/counterexample.vcd | Inspect state, f_left, remaining, f_ready and trap at the missed deadline |

Trace time in SMTBMC VCDs is a display convention. Count clock steps for this experiment. Electrical setup and hold, slew, load, fanout, DRC, LVS and the external bus timing budget require their own checks.

AI assistance was used to draft the monitors, build the runner, inspect counterexamples and prepare this write-up. The reported results come from the proof tools, trace checks and a separate RTL regression.
