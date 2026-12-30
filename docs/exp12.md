# Experiment 12 · Energy per byte from switching activity

**Question.** When PinSeq24 emits exactly the same SPI samples, does expressing dwell time in the instruction duration field change estimated energy relative to executing one-cycle delays? How much does waiting cost on a continuously clocked design?

This lab keeps the RTL, 128 × 24-bit memory, SDC, nominal parasitics and cell placement fixed. It changes the microprogram or external stimulus. The implementation is [Exp 11 commit dd78e8ef](https://github.com/Chu-PoJui/Jane-Street-Asic-Competition/commit/dd78e8ef125324c71e43b0524c408afe04499458) from [GDS run 51737044507](https://github.com/Chu-PoJui/Jane-Street-Asic-Competition/actions/runs/51737044507). The same netlist appears in both the final LibreLane directory and the submission archive. No new hardware or clock gating is assumed.

## Results and scope

The 102-word program consumed **54.615 nJ per transmitted byte** in the TT model. The 119-word version consumed **57.635 nJ per byte** on the same 1,401-clock trace. A full eight-byte burst took 23.349066 µs in both cases.

| PVT | SPI with duration (nJ/B) | SPI with explicit delays (nJ/B) | Expanded vs original | Halt power (mW) |
|---|---:|---:|---:|---:|
| TT | 54.615 | 57.635 | +5.53% | 18.0467 |
| SS | 43.879 | 46.207 | +5.30% | 14.5210 |
| FF | 67.576 | 70.991 | +5.05% | 22.3558 |

The non-clock-name transition count rose from 440,708 to 812,150. The duration form spent fewer cycles changing instruction addresses and contents. The result measures the combined effect of encoding, layout of the instructions within memory, and the schedule. It does not isolate a single internal block.

The clock-running Halt window drew 96.44% of SPI average power in the TT model. Adding 896 idle clocks lowered average SPI power by 1.24% yet raised energy per payload byte by 61.92%. The I²C stretch experiment added 960 clocks and changed energy by +3.81%. In this workload the largest opportunity is to reduce the number of clocked cycles.

At the same 8,755 clocks, grouping the three protocols changed TT energy by -0.0034%. This small difference is specific to the modeled sequences. Further measurements would be needed before recommending reordering.

Read the [power and energy table](../tools/exp12_ref/power.csv), [paired deltas](../tools/exp12_ref/comparison.csv), [windows](../tools/exp12_ref/windows.csv), [activity](../tools/exp12_ref/activity.csv) and [original flow baseline](../tools/exp12_ref/baseline.csv). The stored precision supports reproducible comparisons. It does not describe model accuracy.

### 12A · Fix the external contract

The [generator](../tools/work12.py) uses the 102-word [Exp 11 dispatcher](../programs/mix11.asm) and constructs a second, 119-word image by replacing multi-cycle SPI PIN, SHOUT and SHIN instructions with one-cycle actions followed by DELAY 1 instructions. Labels are assembled again. Other operations, including LOOP, retain their original durations. The alternate SPI burst and the reference SPI burst are the first measured actions of separate simulations after the same priming procedure.

The three independent stimulus sequences have 39,119, 56,823 and 6,347 cycles. The [testbench](../test/tb_power12.sv) receives only the host inputs and peer behavior. The independent Exp 11 decoder checks UART frames, SPI clock edges and data, I²C ACKs, stretch, and terminal behavior. Every settled sample of reset, enable, host input, host output, resolved pins, output values and output enables must match the contract. Then RTL and gate samples must match byte for byte. The matched SPI windows also have identical time-relative port hashes. All 102,289 clocks per implementation include initialization and readback. Only 85,782 clocks are charged to the 13 windows.

Before opening each VCD, the driver loads all 128 locations, pads unused words with zero, then exercises all eight TX and RX entries. This primes storage that could otherwise remain unknown. Warm-up is excluded. To separate reprogramming cost, the regular 102-word image is subsequently written again in its own Reload window.

### 12B · Select a denominator and control the workload

A transfer window starts on the first full clock after START acknowledgement. The final included rising edge executes HALT RELEASE after the FINISH selector. The window charges for selection, dispatch, eight requests, intervening waits, responses and release. It excludes host FIFO prefill, initial programming, START handshake and readback. The P7 selectors are provided externally. Eight payload bytes means eight TX bytes even in full-duplex SPI. I²C address and ACK traffic are charged to the transfer. Drivers, pull-ups and external devices are outside the model.

| Workload | Clocks | Controlled input |
|---|---:|---|
| SPI, SPI_expanded | 1,401 each | Same TX, MISO, selectors and port timing. Only the image changes |
| SPI_zero, SPI_toggle | 1,401 each | Both directions use 0x00 or 0xAA throughout |
| SPI_gap | 2,297 | Same SPI data with seven additional 128-clock intervals |
| UART | 5,049 | 8N1, LSB first, 60 clocks per bit |
| I2C, I2C_stretch | 25,345 and 26,305 | Address 0x50 writes. Add 120 clocks at the fifth low phase per request |
| Mixed, Grouped | 8,755 each | Three UART, three SPI, two I²C. Same request multiset with seven or two protocol switches |
| Halt, Wait | 1,024 and 192 | Running clock, outputs released or P7 waiting below its timeout |
| Reload | 2,456 | CLEAR, extended addressing, 102 × six nibbles, four host clocks per command |

The regular payload is 00 FF 55 AA 81 18 C3 3C. SPI replies are A6 42 55 AA 00 FF 96 69. UART, SPI and I²C selection pulses last 12, 20 and 28 clocks respectively. FINISH uses 32. The SPI clock is Mode 0 with eight core clocks per half-period. These are transaction costs for these vectors and rates. Comparing protocols also changes the number of wire cycles and control actions. Group order and data comparisons can include differences in prior state and counter phase. There are no statistical confidence bounds.

### 12C · Reconstruct activity

[activity12.py](../tools/activity12.py) reads a depth-one DUT VCD on the functional IHP gate netlist. Activity is integrated in integer picoseconds. A window of cycles [a,b) uses [a × 16,666 − 1, b × 16,666 − 1) ps. The one-picosecond offset captures the falling edge at the start of each cycle, the following rising edge and their settled changes. The initial VCD values set the starting state without fabricating a transition. The script rejects X/Z, incorrect scopes, lost intervals, changed clocks, and any difference between the VCD and SPEF net sets.

Each compact gzip row holds net name, total number of transitions and time high in ps. The script derives time low from the duration, checks the clock and the named CTS branches, and emits SAIF at 1 ps precision. The net-by-net digest covers constant signals too. The **other TC** diagnostic excludes only clk and clknet_* names. Equal switching counts can still cost different amounts of energy.

### 12D · Model full-chip digital power

[OpenSTA 3.2.0](https://github.com/The-OpenROAD-Project/OpenSTA/commit/80ffd6de1bec95ecd3b2db9fecfd841543eb8b07) reads the original gate netlist, resolved 16.666 ns SDC, nominal SPEF and [IHP CMOS5L Liberty files](https://github.com/IHP-GmbH/IHP-Open-PDK/tree/e73adb4045731ddec21634146d536380057f6a26/ihp-sg13cmos5l/libs.ref). This uses a separate process for each of SS 1.08 V 125 °C, TT 1.20 V 25 °C, and FF 1.32 V −40 °C. Each receives the same functional switching traces. The SDC specifies 0.006 pF on each digital output. See [the Tcl script](../tools/power12.tcl).

Each measurement annotates 67,060 pins from 23,613 net records. Nine outputs are absent from the activity and parasitic maps. The netlist connects only the inputs of CTS dummy loads clkload0 through clkload8. The code checks the exact output names in both reports and the input-only instances in the netlist. Any other missing pin or any partially annotated driver fails. Each corner repeats SPI after the last workload and must recover the same power components.

OpenSTA reports watts. The parser verifies the component sum and the cell-group sum separately. Clock and sequential power are already included in total power. They must never be added to internal, switching and leakage again.

- Window energy in nJ equals total mW × duration in µs.
- Energy per TX payload byte divides the window energy by eight. Halt, Wait and Reload have no payload and use blank fields.
- Delta vs Halt subtracts the same-duration estimate at the corner's measured, clock-running Halt power. This is a diagnostic, not a realizable saving.
- The independent wire diagnostic uses ½ × V² × sum(C in pF × TC) / 1,000 in nJ. It omits pin capacitance and internal power and does not resolve coupling waveforms. It is never added to the OpenSTA estimate.

These are estimates for the routed digital design. Functional Icarus gates have no SDF. They cannot resolve physical delay-induced glitches or model a different logic waveform at each corner. Board devices, pull-ups, analog effects and silicon measurements are excluded. The original vectorless LibreLane numbers are historical context only. A separate vectorless OpenSTA trial reached the propagation iteration limit and is excluded from the results. Final annotated runs start with SAIF and reject warnings. Activity shifts and tool differences both matter when comparing against the old flow. Use the original STA signoff for timing.

## Reproduce

Use Python 3.10 or later. The lab was run with Python 3.12, Icarus Verilog 13.0 and matching vvp. It needs no cocotb or additional Python packages. Commands below assume the repository root.

~~~bash
python3 test/exp12_checks.py
python3 tools/run_exp12.py --rtl
~~~

Four unit tests check exact integration boundaries, VCD failure cases, the open-output list and energy units. The RTL run separately rejects a changed port value and a truncated trace. A fresh output directory is created each time. Results are marked INCOMPLETE until all checks finish.

### Standalone archive

With PinSeq24-Exp12.zip in the current directory, the following commands verify the saved evidence, generate fresh Icarus activity, or run fresh power estimation. The ZIP contains all compact traces, standard cell models, the gate netlist, SDC, SPEF and reports. It includes no EDA binaries. The archive remains usable after the upstream artifacts expire.

~~~bash
python3 PinSeq24-Exp12.zip --verify --repo .
python3 PinSeq24-Exp12.zip --all --jobs 2
python3 PinSeq24-Exp12.zip --power --sta "$HOME/pinseq-sta12/build/sta"
python3 PinSeq24-Exp12.zip --all --jobs 2 --sta "$HOME/pinseq-sta12/build/sta"
~~~

Without --sta, --all requires exact fresh activity digests and recomputes the energy from the saved reports. With --sta, the run also generates new reports and checks each total against the archived result within 0.1%. This threshold checks numerical reproducibility, not accuracy. The --power option uses archived activity. Use --keep-vcd with --all to retain the large waveforms. A result directory must be new. Avoid checking it into Git.

### Full analysis from Git

For Linux, the optional build helper downloads pinned source archives, checks their digests and builds OpenSTA in a new directory. Packages include build-essential, cmake, bison, flex, swig, automake, libtool, tcl8.6-dev, libeigen3-dev, libfmt-dev, zlib1g-dev, curl, tar and a C++20 compiler. The helper installs nothing globally. The GitHub job uses Ubuntu 26.04. Verify availability of the two original artifacts before starting this path.

~~~bash
bash tools/build_sta12.sh "$HOME/pinseq-sta12"
mkdir -p test/sim_build
gh api repos/Chu-PoJui/Jane-Street-Asic-Competition/actions/artifacts/17831873522/zip > test/sim_build/logs12.zip
gh api repos/Chu-PoJui/Jane-Street-Asic-Competition/actions/artifacts/17832373689/zip > test/sim_build/sub12.zip
python3 tools/prepare12.py --logs test/sim_build/logs12.zip --submission test/sim_build/sub12.zip --out test/sim_build/input12
python3 tools/run_exp12.py --all --bundle test/sim_build/input12 --sta "$HOME/pinseq-sta12/build/sta"
~~~

The two archives and six PDK files must match the [digest list](../tools/exp12_ref/inputs.json). Use a signed-in GitHub CLI for the artifact API. An extracted standalone ZIP root also works as --bundle and provides all data for --verify or --power.

The [Exp 12 workflow](../.github/workflows/exp12.yaml) runs RTL and unit tests on matching pushes. Add the exact token [power12] to the pushed head commit message or run the workflow manually for fresh gate activity and power. The power job requires the original Exp 11 artifacts in this repository. Subsequent GDS runs can differ, so the job never substitutes a newer netlist. Normal GDS jobs are independent. Open report.html in the power artifact and inspect status.txt, power.csv, comparison.csv, activity.csv, windows.csv and sta/ for detailed evidence.

## Verification and AI disclosure

An AI assistant helped construct the matched programs, stimulus, trace checks, SAIF conversion, workflow, report and documentation. The experiment checks external pins against the Exp 11 protocol contract, directly compares RTL and functional gates, tests deliberate input damage, checks activity coverage and repeats a window. These checks do not prove an absolute energy error bound. No power measurement was performed on silicon.
