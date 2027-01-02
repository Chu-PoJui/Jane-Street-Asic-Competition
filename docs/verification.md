# Verification strategy and evidence

[Experiment index](experiments.md) · [Formal verification](formal7.md) · [Physical design](physical-design.md)

The verification strategy pairs a public pin/host contract with independent executable checks. A successful simulation is meaningful only for its declared stimulus and sampling model. Whenever a lab deliberately injects errors, PASS means the checker observed the expected disposition (including deliberately silent data corruption where appropriate).

## Layered verification

| Layer | Method / evidence | Boundaries |
| --- | --- | --- |
| Encoding / timing | Assembler listing, binary comparisons, static path contracts, deliberately invalid schedules | WAIT and FIFO stalls need explicit bounds; timing of a general program is not automatically provable |
| RTL | cocotb and direct Icarus; sampled external pins, queue transactions, readback and fault status | Digital model, defined test matrix |
| Independent checking | Expected edge/data traces, external protocol decoders, scoreboard and exact sample comparisons | Does not establish analog signal integrity or all possible input combinations |
| Negative controls | Microprogram timing mutations, formal mutants, MISO noise, bad framing, FIFO starvation and pressure | Count only defined cases; fault injection is a verification feature, not universal hardware error detection |
| Formal | Yosys / SMT / Z3 base-case and temporal induction, coverage witnesses | Assumptions and property scope in formal7.md |
| Functional GL | Matching routed netlist and cell models, sampled RTL vs gate traces | No SDF; no sub-cycle glitch or post-silicon equivalence claim |
| Physical | Post-route STA across three PVT corners, electrical limits, DRC/LVS and hosted precheck | No actual silicon measurement; external board path is outside these constraints |
| Power | VCD-derived activity/SAIF and nominal extracted RC with OpenSTA | Model estimate, not measured power on packaged silicon |

## Formal proof

[Experiment 7](formal7.md) reports 118 named assertions (including strengthening invariants), 23 reached covers and eight isolated mutations producing expected counterexamples. A separate FIFO history proof also passed.

| Harness | Named assertions | Reached covers |
| --- | ---: | ---: |
| Core and banks | 57 | 11 |
| Host | 17 | 4 |
| FIFO | 7 | 4 |
| Top | 10 | 3 |
| Responder | 27 | 1 |
| Total | 118 | 23 |

One pulse proof covers all 65,536 sampled widths under the documented phase, initialized image, and absence of intervening reset; it checks actual registered output selection and response edge, independently of the assembler's timing report. The other groups check core, loader, FIFO and top safety under arbitrary modeled inputs after initial reset. This does not assert that every microprogram terminates or every asynchronous edge is captured.

## Fault coverage and controls

![Four independent levels of SPI error detection](spi-fault-coverage.svg)

[Experiment 4C](spi-faults.md) measures 2,472 distinct fault cases across modes, lengths, rates and types. RX-only checks detect 960, data checks 1,152, data plus pin timing/framing 2,088, and paired diagnostic MISO retests expose the remaining 384 deliberately shifted sample positions (2,472 total). The testbench detects these failures using external expectations. A stable-data peer can hide a one-cycle sampling shift. The 384 clean controls produced no alarms. The separate 48 FIFO fault trials verify fault code, released OE, retained committed data and deliberate restart/reload.

[Experiment 11](exp11.md) checks 16,384 sequential operations from one START, 10,899 protocol changes, fault recovery (36 directed cases and 96 streaming injected requests), queue pressure and timestamp wrap. Some corrupted SPI bytes reach the RX FIFO silently; software integrity checks or protocol-specific CRC are required to detect such behavior in an application. A subsequent successful transaction is recovery evidence, not proof the preceding payload was correct.

## Running the tests

From the repository root, use the setup in [Bring-up](bringup.md). The full experiments use longer separate campaigns and result folders. For formal, install Yosys with yosys-smtbmc and Z3 available on PATH (the [CI recipe](../.github/workflows/formal.yaml) provides a Debian environment).

| Command | Purpose |
| --- | --- |
| `python3 test/check_host_loader.py` | Public blocking host loader against the actual top RTL |
| `(cd test && make -B && python3 -m cocotb_tools.check_results results.xml)` | Standard RTL regression |
| `python3 tools/run_spi_4c.py --quick` | SPI fault quick matrix |
| `python3 tools/run_responder.py --quick` | Event response quick campaign |
| `python3 tools/run_timing24.py --static-only` | Static timing contracts |
| `python3 tools/run_formal7.py --jobs 2` | Full proof, covers and negative controls |
| `python3 tools/run_exp8.py --quick` | Firmware-only extensibility |
| `python3 tools/run_exp9.py --help` | RTL/GL replay options and bridge recipe in exp9.md |
| `python3 tools/run_exp10.py --rtl --jobs 3` | Full adaptive and noise rejection campaign |
| `python3 tools/run_exp11.py --rtl --jobs 3` | Full sequential stress campaign |
| `python3 tools/run_exp12.py --rtl` | Matched RTL workloads |
| `python3 tools/run_exp12.py --all --bundle /path/to/bundle --sta /path/to/sta` | Fresh RTL, functional gates and power, with pinned inputs |

### Capture, response and retry campaigns

Use a new output directory per run. The [competition write-up](competition.md) walks through the most useful waveforms. Each report includes its separate functional gate replay instructions.

| Lab | RTL command | Check |
| --- | --- | --- |
| [13](exp13.md) | `python3 tools/run_exp13.py --out test/sim_build/exp13-rtl` | Compare captured bits and replay against the sample grid. Inspect off-grid losses separately. |
| [14](exp14.md) | `python3 tools/run_exp14.py --out test/sim_build/exp14-rtl` | Run `python3 tools/audit14.py test/sim_build/exp14-rtl` |
| [15](exp15.md) | `python3 tools/run_exp15.py --out test/sim_build/exp15-rtl` | Run `python3 tools/audit15.py test/sim_build/exp15-rtl` |
| [16](exp16.md) | `python3 tools/run_exp16.py --out test/sim_build/exp16-rtl` | Run `python3 tools/audit16.py test/sim_build/exp16-rtl` |
| [17–19](exp17.md) | `python3 tools/run_exp17.py --out test/sim_build/exp17-rtl` | Run `python3 tools/audit17.py test/sim_build/exp17-rtl` |

### Functional gate tests

For the ordinary functional gate regression, extract the routed netlist into test/gate_level_netlist.v, set PDK_ROOT to the matching PDK parent, and use matching Icarus 13.0 compiler/runtime. Run `(cd test && make -B GATES=yes && python3 -m cocotb_tools.check_results results.xml)`. The [GDS workflow](../.github/workflows/gds.yaml) runs post-route functional gate tests with the matching artifact and PDK. Do not confuse the standard GL regression with targeted long-campaign replay. For Exp 12, the exact pinned physical inputs, activity hashes and workflow instructions are in [exp12.md](exp12.md); the fresh analysis succeeds only after all contracts and reference checks. Exp 12 is separate CI gated by a commit containing the literal marker [power12], or workflow_dispatch.

Always inspect the result status, expected case counts, and failure logs; quick subsets cannot substitute for full campaigns when quoting full-run counts. Historical linked implementations can be studied via their exact commits, without changing the submitted source. Some earlier tools can deliberately select alternate hardware configurations; use an independent checkout for those experiments.

## AI use and confidence

AI-assisted work covered portions of architecture exploration, RTL, assembler/tooling, verification infrastructure, review of logs and counterexamples, and documentation. Independent pin-level checks, deliberately failing controls, formal monitors with explicit assumptions, binary/trace comparisons and physical reports provide executable evidence. Three examples show how the checks can disagree with a plausible implementation.

- [Timing](exp15.md) · An independent decoder exercises five generated images across widths 1–8,192. The port monitor catches deliberate changes to a threshold, duration and pin. The same campaign records valid-width aliases that the receiver silently accepts.
- [Safety](formal7.md) · Reset assumptions and covers constrain the proof claim. Mutation counterexamples show that the selected monitors can fail on changed logic.
- [End-to-end behavior](exp17.md) · The audit decodes the receiver's shift and latch edges separately from the sender's ACK. Lost replies produce repeat writes even when the displayed byte looks correct.

Some checks share the stimulus plan or compiler helpers. Agreement on those inputs cannot rule out a common specification mistake. The external pin observations, deliberately failing controls and explicit limits make those assumptions reviewable.

There is no fabricated-silicon measurement yet. See [known limitations](../README.md#limitations) for board, asynchronous timing, protocol scope, fault coverage and model limitations.
