# Reviewed PinSeq24 build

This evidence belongs to [ac9025721eefddb0eb16ec3a84c8020c9fd3c93e](https://github.com/Chu-PoJui/Jane-Street-Asic-Competition/tree/ac9025721eefddb0eb16ec3a84c8020c9fd3c93e). Use the Actions run matching any later revision selected for evaluation. The optional custom binary demo was added after this build.

| Hosted run | Evidence at this commit |
| --- | --- |
| [Tiny Tapeout GDS](https://github.com/Chu-PoJui/Jane-Street-Asic-Competition/actions/runs/52814053809) | ttihp27a, IHP SG13CMOS5L, 8×4, LibreLane 3.1.0. Antenna, LVS, DRC passed. |
| [Hosted precheck](https://github.com/Chu-PoJui/Jane-Street-Asic-Competition/actions/runs/52814053809/job/163528264516) | 10/10 including KLayout SG13CMOS5L DRC. |
| [Functional gates](https://github.com/Chu-PoJui/Jane-Street-Asic-Competition/actions/runs/52814053809/job/163528264555) and [RTL](https://github.com/Chu-PoJui/Jane-Street-Asic-Competition/actions/runs/52814053778) | 50/50 each with no skips. Functional gates use no SDF. |
| [Formal](https://github.com/Chu-PoJui/Jane-Street-Asic-Competition/actions/runs/52814054016) | 118 assertions plus a separate FIFO history proof, 23 covers, 8 expected mutation counterexamples. [Assumptions](formal7.md). |
| [Host loader](https://github.com/Chu-PoJui/Jane-Street-Asic-Competition/actions/runs/52814054062) and [datasheet](https://github.com/Chu-PoJui/Jane-Street-Asic-Competition/actions/runs/52814053872) | Portable loader tested over the RTL ports. The board adapter awaits hardware. |
| [Experiment 12](https://github.com/Chu-PoJui/Jane-Street-Asic-Competition/actions/runs/52814054051) | Fresh functional gate and RTL replay, 102,289 cycles each, 39 OpenSTA estimates. [Pinned physical inputs](exp12.md) originate at dd78e8ef. |

## Build identity

The commit and run in `tt_submission/commit_id.json` agree with the GDS run above. The GDS file in the submission archive is byte-identical to the final GDS in GDS_logs. Check the SHA-256 of the extracted file (not the enclosing ZIP).

```text
a9f2a301421e0721818d2421c2e7f99d460f47696c5418b3192971aef6c407bd  tt_um_pj_pinseq24.gds
03e0db7307534dd2186cfd8ca34d05759afc76d432a4c6b3ca967510d8868294  tt_um_pj_pinseq24.v
```

With GDS_logs extracted into a separate directory, run `python3 tools/imem_report.py /path/to/extracted/runs/wokwi` from this checkout. The report must show PASS for all four sections. Its CI step allows failures so check the report itself.

| PVT at 16.666 ns | Worst setup (ns) | Worst hold (ns) | Setup / hold TNS (ns) | Fanout / slew / cap violations |
| --- | ---: | ---: | --- | --- |
| SS 1.08 V 125 °C | +0.415286 | +0.628556 | 0 / 0 | 0 / 0 / 0 |
| TT 1.20 V 25 °C | +6.418851 | +0.300365 | 0 / 0 | 0 / 0 / 0 |
| FF 1.32 V −40 °C | +8.670902 | +0.107062 | 0 / 0 | 0 / 0 / 0 |

The routed standard-cell area is 436,528 µm². The 36.1313% utilization uses the standard-cell metric. For the CTS spacing, repair limits, implementation vs signoff constraints and energy-model limitations see [Physical design](physical-design.md). The [experiment index](experiments.md) distinguishes reference campaigns from the tests included in this build.
