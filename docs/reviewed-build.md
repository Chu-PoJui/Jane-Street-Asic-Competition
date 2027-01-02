# Reviewed main build · a8981388

This record covers [a8981388b9e4868ab37a9b47f161b09e50182f3c](https://github.com/Chu-PoJui/Jane-Street-Asic-Competition/tree/a8981388b9e4868ab37a9b47f161b09e50182f3c) after merging Experiments 13–19. A later documentation commit has its own Actions run. Use the [release procedure](submission.md) to attach the final SHA, run URL and checksums to the release without another source edit.

## Hosted results

| Run on main | Evidence |
| --- | --- |
| [GDS 53230437112](https://github.com/Chu-PoJui/Jane-Street-Asic-Competition/actions/runs/53230437112) | Tiny Tapeout ttihp27a, SG13CMOS5L, LibreLane 3.1.0. Zero reported final routing DRC, Magic DRC, LVS and antenna violations. |
| [Hosted precheck](https://github.com/Chu-PoJui/Jane-Street-Asic-Competition/actions/runs/53230437112/job/164875024434) | 10/10, including KLayout SG13CMOS5L DRC |
| [Functional gates](https://github.com/Chu-PoJui/Jane-Street-Asic-Competition/actions/runs/53230437112/job/164875024483) and [RTL](https://github.com/Chu-PoJui/Jane-Street-Asic-Competition/actions/runs/53230437123) | 50/50 each, zero skips. Functional gates use the matching routed netlist without SDF. |
| [Formal](https://github.com/Chu-PoJui/Jane-Street-Asic-Competition/actions/runs/53230437120) | 118 assertions proved, separate FIFO history proof, 23 covers reached, 8/8 mutations detected. [Scope](formal7.md) |
| [Datasheet](https://github.com/Chu-PoJui/Jane-Street-Asic-Competition/actions/runs/53230437048) | Documentation job passed. Physical-board validation remains open. |
| [Exp 12](https://github.com/Chu-PoJui/Jane-Street-Asic-Competition/actions/runs/53230437100) | RTL passed. **Power skipped** on this push. [Earlier full run](https://github.com/Chu-PoJui/Jane-Street-Asic-Competition/actions/runs/52814054051) uses [pinned Exp 11 inputs](exp12.md). |

## Implementation identity

The four release ZIPs and GDS_logs matched their GitHub artifact digests. The submitted GDS matches the final GDS in GDS_logs byte for byte. Running [imem_report.py](../tools/imem_report.py) on the archived reports returned PASS for timing, slew, capacitance and fanout.

The commit and workflow URL in `tt_submission/commit_id.json` match the main GDS run above. SHA-256 below covers the extracted files. GitHub also supplies a separate digest for each complete ZIP.

```text
75ba3d687e3908edfacc3539b1b21338606dd1518033b061432a895feb689933  tt_um_pj_pinseq24.gds
03e0db7307534dd2186cfd8ca34d05759afc76d432a4c6b3ca967510d8868294  tt_um_pj_pinseq24.v
```

The routed Verilog and both project SDC files match [v1.0.0](https://github.com/Chu-PoJui/Jane-Street-Asic-Competition/releases/tag/v1.0.0) byte for byte. Comparing copies with only the GDS BGNLIB/BGNSTR date fields zeroed also gives identical geometry records. The nominal SPEF matches after omitting its `*DATE` line. These comparisons explain the relationship between the two builds. Preserve the original bytes and use the exact candidate's hosted precheck for submission.

| PVT at 16.666 ns | Worst setup (ns) | Worst hold (ns) | Setup / hold TNS (ns) | Fanout / slew / cap violations |
| --- | ---: | ---: | --- | --- |
| SS 1.08 V 125 °C | +0.415286 | +0.628556 | 0 / 0 | 0 / 0 / 0 |
| TT 1.20 V 25 °C | +6.418851 | +0.300365 | 0 / 0 | 0 / 0 / 0 |
| FF 1.32 V −40 °C | +8.670902 | +0.107062 | 0 / 0 | 0 / 0 / 0 |

Source · `tt_submission/stats/metrics.csv`. All setup and hold violation counts are zero. The standard-cell metrics give 23,653 cells, 436,528 µm² and 36.1313% utilization. See [flow changes, constraints and denominators](physical-design.md).

## Software experiments on the same revision

These separate workflows test the merged software against the RTL and a **pinned v1.0.0 netlist**. The GDS workflow above supplies the ordinary 50-test gate regression on the main build. The paired samples below cover selected windows, without SDF.

| Workflow | RTL campaign | Matched targeted gate cycles |
| --- | --- | ---: |
| [13 · Capture and replay](https://github.com/Chu-PoJui/Jane-Street-Asic-Competition/actions/runs/53230437074) | 168 windows, 10,752 samples | 18,772 |
| [14 · Adaptive replay](https://github.com/Chu-PoJui/Jane-Street-Asic-Competition/actions/runs/53230437082) | 34 exact, six over budget, one unstable rejection | 57,869 |
| [15 · Learned response](https://github.com/Chu-PoJui/Jane-Street-Asic-Competition/actions/runs/53230437182) | 84 measurements and 2,400 pulses | 23,596 |
| [16 · Pair integrity](https://github.com/Chu-PoJui/Jane-Street-Asic-Competition/actions/runs/53230437142) | 1,130 records, including silent errors | 21,416 |
| [17–19 · Retry and scheduling](https://github.com/Chu-PoJui/Jane-Street-Asic-Competition/actions/runs/53230437083) | 126 link trials, 30 indicator trials and 16 schedules | 5,406 |

Each targeted comparison reported zero port differences. The two-peer comparisons count a shared step once. [Experiment index](experiments.md) · [Compact evidence](evidence/README.md) · [Verification methods](verification.md)

Earlier records remain available for [ac902572](https://github.com/Chu-PoJui/Jane-Street-Asic-Competition/actions/runs/52814053809) and the [original physical baseline](physical-design.md).
