# Experiment roadmap and results

[Overview](../README.md) · [Verification](verification.md) · [Physical design](physical-design.md)

The research question is whether one small, cycle-deterministic instruction engine can replace several fixed protocol controllers, adapt to observed digital events and remain verifiable after physical implementation. This log distinguishes hardware exploration (Experiments 0–3) from later microprogram and verification experiments on the frozen hardware (4–19).

## Hardware development

| Stage | Question / contribution | Outcome |
| --- | --- | --- |
| 0 | Can post-GRT repair remove the initial fanout violation without degrading timing? | Electrical violations cleared in the tested run; small PPA changes do not establish a general optimization benefit. |
| 1 | Can byte queues decouple the host and wire timing? | Added independent eight-byte TX/RX FIFOs; [protocol, queue semantics and tests](fifo.md). |
| 2 | Can the primitives express an open-drain bus? | I²C controller programs for write, read and combined write/repeated-start/read, including ACK/NACK, stretching and timeout. [I²C examples](i2c.md). |
| 3A–3F | Can program memory double without changing existing cycle behavior? | Legacy 64-word mode retained; opt-in 128 words using two banks; 60 MHz timing/electrical closure after CTS and repair changes. [Memory experiment](imem128.md) · [PPA and failures](physical-design.md). |

The physical baseline is [b497bc56](https://github.com/Chu-PoJui/Jane-Street-Asic-Competition/commit/b497bc56e10a69623372e6d60099db2ba86f58f8). It is a 128-word flop-based engine within 8×4 Tiny Tapeout tiles; 436,528 µm² standard-cell area and positive setup/hold slack at all reported corners. The area increase is the cost of the larger program store and its implementation. Experiments 3B/3C did not close setup, and 3E still had clock fanout violations. The final result retains the failed runs as part of the design history.

## Microprogram research and verification

| Experiment | Research question | Reference result and scope |
| --- | --- | --- |
| [4A/B · SPI modes and timing](spi-modes.md) | Can one loaded image select CPOL/CPHA and preserve cycle contracts? | 79 words, four modes; lengths 1–8, half-period schedules and output/input data checked. Timing and phase observations are scoped to the reference waveform. |
| [4C · Fault injection](spi-faults.md) | Which faults can a data scoreboard miss? | 2,472 distinct injected cases, 960 RX-only hits, 2,088 stable-peer timing/data hits; 384 paired sample-position retests expose the rest. 384 clean controls and 48 FIFO fault trials. Detection belongs to the combined testbench, not a built-in protocol checker. [CSV](evidence/spi4c_coverage.csv). |
| [5 · Event responder](responder.md) | Can a sampled input width select an output without host commands? | 16 words, 512 consecutive classified pulses; responses start five clocks after the first low sample at the input. Clock phase affects latency from an asynchronous pin edge. |
| [6 · Timing-aware assembler](timing24.md) | Can scheduled paths meet explicit cycle contracts? | AUTO duration, loop overhead, branch balancing, static timing analysis and negative controls. Matched manual reference binaries. Event waits need separate timing bounds. |
| [7 · Formal verification](formal7.md) | Do safety invariants and a representative response contract hold under their assumptions? | 118 named assertions (including strengthening invariants), 23 reached covers, FIFO history proof, eight expected mutation counterexamples. [Proof summary](evidence/formal7_summary.md). |
| [8 · Firmware-only extensibility](exp8.md) | Can four additional protocols be implemented without changing hardware? | WS2812B (32 words, 4,272 bits), 1-Wire READ ROM (44 words, three ROMs), JTAG (84 words, 256 scans) and custom handshake (53 words, 17 successes and two expected timeouts). |
| [9 · Streaming bridge](exp9.md) | Can UART and SPI exchange live data without host commands during a burst? | 61-word UART/SPI bridge, mode 0/3 selection per frame; 512 nominal transfers, 603 reference frames and one timeout overall. Functional GL comparisons are frame-relative. Invalid UART stop cannot undo already transmitted SPI data. |
| [10 · Noise and adaptive scheduling](exp10.md) | Can repeated pin samples and training improve robustness in software? | 19,968 RTL sampling frames over six schedules, 5,256 clean adaptive frames and 30 injected ones; 294 targeted paired gate frames, 218,291 sampled cycles, zero port differences. Intentional silent errors, bad stops and single/split noise failures remain part of the results. |
| [11 · Integration stress](exp11.md) | Can UART, SPI and I²C run sequentially under sustained traffic and recovery? | 102-word image, 16,384 transfers in one load/START, 10,899 switches, 21,897,165 sampled cycles. 36/36 directed and 96/96 streaming following-transfer checks; 205,764 targeted paired gate cycles with zero port differences. [Reference results](evidence/exp11_status.txt). |
| [12 · Workload energy](exp12.md) | Can instruction scheduling change energy while preserving external traces? | 102 vs 119 words; 1,401 identical SPI port samples, 102,289 port cycles per implementation; 13 windows × three PVT estimates. TT SPI 54.615 versus 57.635 nJ/payload byte using duration versus explicit-delay encodings. Functional gate activity and OpenSTA estimates, not silicon measurements. [Paired table](../tools/exp12_ref/comparison.csv). |
| [13 · Waveform learning and replay](exp13.md) | Can sampled levels from an unfamiliar input generate a replay program on the unchanged release hardware? | 168 windows, 10,752 samples and 116,480 replay cycles with zero sample-grid/replay mismatches; nine targeted gate trials, 18,772 paired cycles, zero port differences. Finite 64-sample windows; off-grid and unresolved transitions are explicitly measured. |
| [14 · Adaptive replay](exp14.md) | Can interleaved captures and compensated loops improve fidelity and image size on repeatable inputs? | 34 exact replays in 40 stable trials, six over budget and one separate unstable rejection. Six functional gate comparisons matched across 57,869 port cycles. Phase-correlated changes can evade detection. |
| [15 · Learned pulse responder](exp15.md) | Can measured pulse widths produce an autonomous, fixed-latency classifier? | Three and six classes in 27 and 47 words, respectively. RTL response at 6 or 7 clocks. 2,400 pulses, 23,596 paired functional gate cycles. Short gaps and valid-width substitutions demonstrate limits. |
| [16 · Pulse pair integrity](exp16.md) | Can a cooperating sender make a substituted pulse detectable? | 72/72 valid single substitutions rejected in framed RTL. 36/162 double substitutions were silent. 262 following frames correct. Four targeted gate pairs matched for 21,416 cycles. |
| [17 · Bounded retries](exp17.md#17--bounded-retries) | Can a sender retry without host traffic during a transaction? | 43 of 96 seeded commands confirmed on the first attempt, 85 by the third. The receiver accepted 90 distinct commands, 17 more than once. |
| [18 · Indicator display](exp17.md#18--indicator-display) | Does an ACK guarantee one display update? | 33 observed latch events across 30 trials. Nine trials repeated the same state. A modeled 74HC595 decodes the actual pins. |
| [19 · Schedule selection](exp17.md#19--schedule-selection) | How much instruction space buys a faster update? | 16 RTL schedules, 69–88 words, 53–110 clocks to latch. Selector checks memory, ticks and deadline. |

## What the experiments establish

- A common ISA expresses the demonstrated protocol roles, event-driven behavior and several integrity-testing workloads. Execution is sequential with shared pins, not parallel independent controllers.
- Cycle contracts include instruction overhead and synchronized input latency. Exact output timing in the digital model does not establish metastability immunity or pad timing.
- Independent scoreboards, negative controls and explicit proof assumptions are stronger evidence than nominal waveforms alone. Fault cases that pass expected-checker tests may still produce incorrect application data.
- Functional gate replay compares sampled behaviors under the documented stimuli, rather than proving general netlist equivalence. Post-route STA and physical checks remain separate.
- The power experiment fixes the physical source and activity accounting. It compares microprograms, not two independent physical implementations.

Each linked report includes stimuli, bounds, test procedures and reproducibility instructions. The historical complete campaigns, short CI tests, formal proofs, and physical checks have different coverage; do not sum overlapping trials or extrapolate to untested rates. [Evidence index](evidence/README.md) identifies preserved reference data. The exact release candidate must receive its own final build and test record under the [submission checklist](submission.md).
