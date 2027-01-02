# Physical design and PPA

[Project overview](../README.md) · [Memory architecture](imem128.md) · [Power experiment](exp12.md)

## Verified hardware baseline

See the [merged main build](reviewed-build.md) for the later GDS, gate tests and hosted precheck. The historical baseline for the comparisons below is [b497bc56e10a69623372e6d60099db2ba86f58f8](https://github.com/Chu-PoJui/Jane-Street-Asic-Competition/commit/b497bc56e10a69623372e6d60099db2ba86f58f8). [GDS run 52707296154](https://github.com/Chu-PoJui/Jane-Street-Asic-Competition/actions/runs/52707296154) passed hardening, functional gate simulation and all ten hosted prechecks on its corresponding GDS. The associated [Exp 12 workflow](https://github.com/Chu-PoJui/Jane-Street-Asic-Competition/actions/runs/52707296052) passed RTL and power jobs. These links refer to the established baseline. A later submission release needs a matching run for its exact commit.

The flow is the official Tiny Tapeout ttihp27a action targeting IHP SG13CMOS5L. The configuration specifies 8×4 tiles and a 16.666 ns clock. No SRAM macro or manual GDS edits are used. The template disables in-flow KLayout DRC/XOR via RUN_KLAYOUT_DRC and RUN_KLAYOUT_XOR; the independent hosted ttihp27a precheck includes KLayout SG13CMOS5L DRC and passed. See [info.yaml](../info.yaml), [config.json](../src/config.json), and [.github/workflows/gds.yaml](../.github/workflows/gds.yaml).

| PVT | Setup slack (ns) | Hold slack (ns) | Reported Fmax (MHz) | Estimated flow power (mW) | Fanout / slew / cap violations |
| --- | ---: | ---: | ---: | ---: | --- |
| SS 1.08 V, 125 °C | +0.415286 | +0.628556 | 61.54 | 14.2615 | 0 / 0 / 0 |
| TT 1.20 V, 25 °C | +6.418851 | +0.300365 | 97.59 | 17.9765 | 0 / 0 / 0 |
| FF 1.32 V, −40 °C | +8.670902 | +0.107062 | 147.41 | 22.2632 | 0 / 0 / 0 |

Setup/hold TNS and violation counts are zero in all three corners.

| Metric | 64-word reference (6194070) | Banked 128-word (b497bc56) |
| --- | ---: | ---: |
| Sequential cells | 1,970 | 3,528 |
| Standard cells (reported stdcell metric) | 13,955 | 23,653 |
| Standard-cell area (µm²) | 250,266 | 436,528 |
| Standard-cell utilization | 20.7144% | 36.1313% |
| Routed wire length (µm) | 597,899 | 1,318,074 |
| SS setup slack (ns) | +0.335975 | +0.415286 |

Area and count are from the explicitly reported standard-cell metric in the experiment summary. The flow also reports fill/tap-inclusive metrics and a different utilization in the routing summary; avoid substituting those denominators. The routed standard-cell area is 0.436528 mm² within the assigned tile floorplan. Flow estimated power uses its own activity assumptions; do not directly compare it to workload energy estimates without matching the activity model.

## Why we changed the flow

| Stage | Outcome and decision |
| --- | --- |
| 3B banked | SS setup −1.319336 ns, 194 setup violations. Physical design needed further work. |
| 3C | SS setup −0.778330 ns, 80 violations; improved but failed target. |
| 3D | First positive setup margin; electrical constraints still required attention. |
| 3E | Post-GRT max repair wire length 650 → 400 µm; slew/cap violations cleared, eight clock-buffer fanout issues remained. |
| 3F | CTS buffer distance 250 µm; all timing and electrical violations cleared, with positive worst setup and hold margins. |

See [3B](https://github.com/Chu-PoJui/Jane-Street-Asic-Competition/actions/runs/50770279360), [3C](https://github.com/Chu-PoJui/Jane-Street-Asic-Competition/actions/runs/50862577513), [3E](https://github.com/Chu-PoJui/Jane-Street-Asic-Competition/actions/runs/50954297955) and final baseline run above.

The custom [P&R SDC](../src/fifo8_pnr.sdc) sources the fallback SDC and adds max fanout 7 during implementation; [signoff SDC](../src/fifo8_signoff.sdc) sources the fallback without the temporary repair override. Post-global-routing design/timing repair is enabled, max wire repair length 400 µm, CTS spacing 250 µm, and requested GRT setup margin 3.75 ns. Hold margins are 0.1 ns at placement and 0.05 ns at GRT. The final experiment report uses the flow/library signoff limits, not the temporary repair target. The final checker covers all clock and non-clock fanout pins; no constraint waiver or false-path exception was introduced here to mask these violations.

## Workload-dependent power

Exp 12 fixes the actual hardware and physical inputs from [dd78e8ef](https://github.com/Chu-PoJui/Jane-Street-Asic-Competition/commit/dd78e8ef125324c71e43b0524c408afe04499458) ([GDS run](https://github.com/Chu-PoJui/Jane-Street-Asic-Competition/actions/runs/51737044507)). The fresh CI at the verified baseline matches the pinned input digests and reference tables. It compares 102 vs 119 words with identical SPI pin traces (1,401 cycles, 8 payload bytes) and obtains 13 windows × 3 PVT = 39 estimates using functional gate activity and nominal extracted parasitics.

| Corner | Duration fields (nJ/B) | Explicit DELAY words (nJ/B) |
| --- | ---: | ---: |
| SS | 43.879 | 46.207 |
| TT | 54.615 | 57.635 |
| FF | 67.576 | 70.991 |

At TT, the duration-field formulation reduces estimated energy per byte by 5.24% relative to explicit delays (explicit delays increase energy by 5.53% relative to duration fields). External cycle count and waveform are fixed. The result reflects the microprogram's encodings, address transitions and scheduling together, not an isolated hardware-block energy measurement. The clock continues in HALT; adding idle can reduce average mW yet increase nJ per payload byte. See [exact paired data](../tools/exp12_ref/comparison.csv), [power table](../tools/exp12_ref/power.csv), and [method and reproduction](exp12.md). The independent OpenSTA build and Icarus 13 are pinned in [build_sta12.sh](../tools/build_sta12.sh) and [exp12.yaml](../.github/workflows/exp12.yaml).

## Reproducibility and signoff scope

Record the exact submitted commit, successful GDS workflow, GDS/LEF/netlist, hosted precheck report, metrics, tool and PDK revisions. Download and retain final CI artifacts because GitHub artifact retention is finite. Avoid committing PDK files, generated simulations, or huge intermediate logs to the repository; save a separately identified archive and a checksum manifest. Exp 12's older pinned physical source must remain available for fresh replay. If artifacts expire, retrieve the preserved originals or explicitly qualify a new matched baseline; do not silently substitute another netlist or library.

Digital functional gate tests have no SDF. STA does not include the external board clock source, pad/mux/PCB delays or external pull-up behavior. Actual silicon power, interoperability, margin, and high-speed physical signaling remain unmeasured.
