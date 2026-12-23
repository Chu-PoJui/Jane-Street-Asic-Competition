# Experiment 6 · Timing-aware assembly and static cycle analysis

Can an assembler remove branch-dependent response jitter and loop overhead while preserving the PinSeq24 instruction set?

The assembler inserts one clock on the fast responder branch and deducts one clock from each UART data instruction. At 60 MHz nominal and 115,200 baud, the resulting responder and UART binaries match the two hand-scheduled reference programs byte for byte. The same hardware runs every example.

![Responder alignment, UART edge drift and timings for 64 generated programs](timing24.svg)

## Reproduce

Start from [Experiment 5](https://github.com/Chu-PoJui/Jane-Street-Asic-Competition/commit/3297c012a172741db451fb0ac2020c5586430c2c) with this experiment installed. Use Python 3.10 or newer. The static pass needs only the standard library. The simulation commands use Make, Icarus Verilog and the project's cocotb environment.

```bash
python3 tools/run_timing24.py --static-only
source test/.venv/bin/activate
python3 tools/run_timing24.py --quick
python3 tools/run_timing24.py
```

The ZIP launcher can run all three commands before installation. Substitute its path for the script. Use the installed script when testing edits to the new source files.

Read `test/sim_build/timing24/status.txt` first. The marker stays INCOMPLETE if an execution fails. The quick and static-only runs have separate folders ending in `_quick` and `_static`. Each contains `build/` with plain assembly, little-endian binaries and JSON timing reports. The full and quick runs also retain `tb.fst`, `run.log`, `results.xml` and the measurement CSVs.

To assemble your own program, start with [responder.tasm](../programs/responder.tasm), [uart_tx.tasm](../programs/uart_tx.tasm) or [event_bounds.tasm](../programs/event_bounds.tasm).

```bash
python3 tools/timing24.py programs/responder.tasm -o test/sim_build/demo/responder
python3 tools/timing24.py programs/uart_tx.tasm -o test/sim_build/demo/uart
python3 tools/timing24.py programs/event_bounds.tasm
```

The output prefix produces three files with extensions .asm, .bin and .json. Only use output from a successful invocation. The default capacity is 64 words. For 128 words pass `--extended` and enable extended loading on the host before the first LOAD. The original [asm24](../tools/asm24.py) handles instruction encoding and relocation.

## Writing a timing contract

Time is measured in core clock periods. Start at the issue of the named instruction. Stop just before the next issue of any listed endpoint. Listing the start as an endpoint measures the next visit. Prefix a WAIT start with @ to begin at its successful match. This includes the matched instruction's duration. It excludes the preceding stall and the input synchronizer.

| Directive | Meaning |
|---|---|
| `.clock 60000000` | Nominal clock in Hz for conversion of baud requests |
| `.report from to1 to2` | Return minimum and maximum path costs or explain an unresolved wait or cycle |
| `.check @trigger 3 out` | Require exactly three clocks from the matched WAIT to issuance of out |
| `.balance @fall auto short medium long` | Align all three outputs to the slowest incoming path by inserting DELAY instructions |
| `.balance @fall 6 short medium long` | Align to an explicit six-clock target from the match |
| `.period data 115200baud data stop` | Choose the AUTO duration at data so that loop-back and exit meet the bit period |
| `.period data 521 data stop` | Express the same period directly in clocks |

For example, the following loop is legal inside a program that loads TX and sets the output direction.

```asm
.clock 60000000
.period data 115200baud data stop
    COUNT 8
data:
    SHOUT 0 LSB AUTO
    LOOP data
stop:
    PIN 0 1 521
    HALT HOLD
```

The target rounds to the nearest whole clock, with half ties rounded up. LOOP costs one cycle whether taken or exiting. SHOUT gets 520 clocks. If the required duration exceeds a native field, the assembler uses additional DELAY words immediately after the instruction. For example, 9,600 baud uses 6,250 clocks per bit and the UART image grows from 8 to 11 words. Supported AUTO instructions are DELAY, PIN, SHIN, SHOUT, OUTM, DIRM, ODM and SETIO.

## Analysis method and limits

1. [timing24.py](../tools/timing24.py) parses labels and directives, substitutes one-cycle placeholders and invokes the original assembler.
2. [paths24.py](../tools/paths24.py) reads the encoded words. It expands the control-flow graph with states consisting of PC and loop count. A COUNT inside the region establishes a known trip count. It includes taken and exit costs for LOOP and explores both possible successors of conditional branches when needed.
3. The analyzer propagates minimum and maximum arrival cycles across the acyclic graph of states. A repeated unresolved state produces an unresolved result. A matched WAIT costs its encoded duration. Other WAITs and blocking FIFO operations introduce unknown latency. TMO limits waiting and can cause a fault. It does not define a successful completion time.
4. The compiler solves periods in declaration order and then schedules branch endpoints. It rejects unequal arrivals at a shared endpoint, padding an entry with an outside predecessor, insufficient targets, missing endpoints and oversized images. It keeps branch labels at the start of the inserted delay. The JSON operation_pc field locates the actual instruction after that delay.
5. Every edit goes back through assembly and relocation. A final pass rechecks all contracts against the emitted words. If a later edit breaks an earlier constraint, assembly fails. This local scheduling strategy can reject cases that a global optimizer or a program rewrite could solve.

A report can return FIXED, RANGE or UNRESOLVED. A fixed deadline cannot pass across an unresolved stall. The result applies only to successful executions of the declared region. The analysis assumes valid host setup, legal comparison state and data availability for immediate FIFO operations. It may include infeasible conditional paths. It does not prove liveness, freedom from runtime faults or correctness of GPIO masks. The RTL tests cover the selected stimuli separately.

This is instruction-cycle analysis. Physical static timing analysis still checks register and I/O paths, parasitics, setup, hold and PVT corners. Neither the compiler nor zero-delay simulation determines silicon Fmax.

## Experimental results

The full campaign used Icarus Verilog 12.0, cocotb 2.1.0 and a 16,666 ps test clock. Rate conversions use the nominal 60 MHz clock. The monitors read only Tiny Tapeout ports.

| Measurement | Workload | Result |
|---|---|---|
| 6A · Responder | Four schedules × 512 identical input widths | 2,048 responses, all with the predicted onset |
| 6B · UART | Eight rates from 9,600 to 3,000,000 baud, plus a deliberately naive control | Zero accumulated loop slip after compensation |
| 6C · SPI | Four modes × six half-periods × 33 measured intervals | 792 matches, including 24 byte boundaries |
| 6D · Generated programs | 64 programs × four selectors | 256 matches against a separate arithmetic oracle and RTL |
| Static controls | 15 existing assembly sources and 22 invalid cases | Legacy words preserved and every invalid case rejected |

### 6A · Is the response deadline independent of the chosen action?

For each schedule, a single START drives the same 512-event sequence, seed 0x5EED, with low intervals of 12–20 clocks. The input schedule has enough time for the slowest configuration to re-arm. See [Experiment 5](responder.md) for the minimum spacing and asynchronous limits of the original program. Increasing the target also increases the required gap.

| Schedule | Words | Core match to issue | First sampled low to output |
|---|---:|---:|---:|
| Unpadded control | 15 | 2–3 | 4–5 |
| Automatic | 16 | 3 | 5 |
| Explicit 4 | 18 | 4 | 6 |
| Explicit 6 | 18 | 6 | 8 |

The short and medium paths execute two comparisons. Long executes one. Aligning long costs one DELAY word. Each program emits one four-clock response on the correct pin. Compare `branches.csv` by event. The two picosecond columns locate the first sampled low and response in the matching waveform.

### 6B · How much error comes from the loop?

The 0x55 payload toggles at every bit boundary. The scoreboard measures the first stop edge relative to the start edge and independently checks every output clock, including 0x96 payloads in the full run. At 115,200 baud the uncorrected data bit lasts 521 + 1 clocks. The stop edge appears at clock 4,697. Compensation restores 4,689, which is 9 × 521. This removes eight clocks of accumulated control overhead. Integer rounding remains. The nominal baud is 115,163.15, an error of −0.0320%. See `uart.csv` for the other rates. No fractional scheduling is assumed.

### 6C · Are the existing SPI programs timed correctly?

The analyzer reads the 79-word extended SPI images and identifies the instructions that drive CS and SCK. It computes seven path intervals per mode and rate, including loop exit, the next byte and CS release. The testbench drives two bytes per transaction and observes every CS and SCK transition. The six H values are 8, 9, 10, 12, 15 and 30. Across 168 static path, rate and mode combinations, all observed intervals agree with the prediction. Filter `spi.csv` on cross_byte = 1 to inspect the FIFO boundary. These checks reuse the SPI generator without modifying the SPI program.

### 6D · Does the method generalize?

A fixed seed (0x6A24) generates four selectable paths per image. Each path uses COUNT, DELAY and LOOP with a random trip count of 1–8 and body delay of 1–13 clocks. Half the programs choose the earliest common deadline. The other half request 1–9 extra clocks. The oracle independently adds selector instructions, COUNT, n × (delay + 1) and the final branch. Each image is loaded once and run for all four selectors. The deadlines span 21–118 clocks. See `generated.csv`.

### Negative tests and integration

Inspect `rejected.csv` for timing diagnostics. The suite also checks cross-bank BGEW relocation, the 13-bit threshold, targets at words 64 and 127, oversized delays and constant loops through 255 iterations.

The default regression adds four short cocotb cases to the previous 34. Run `bash tools/run_spi_lab.sh` for the complete default RTL suite. The full sweep is a separate command. On GitHub check the same commit's RTL, functional gate-level results, GDS, precheck and physical timing summary. This experiment retains the Experiment 5 RTL and physical constraints.

AI assistance was used to develop the timing front end, graph analysis, test programs, automated comparisons and documentation. The measured results come from executable tests. The negative controls and independent pin checks make incorrect assumptions observable.
