# Compact reference evidence

These files are selected outputs preserved from the existing laboratory campaigns and the hosted baseline. CSV and text line endings are normalized to LF. They are historical evidence, not newly executed results on a documentation-only commit. Case definitions and reproduction commands live in the linked reports.

| Files | Origin and interpretation |
| --- | --- |
| [SPI coverage](spi4c_coverage.csv) | Full Experiment 4C matrix; [method and counts](../spi-faults.md). Paired diagnostic probes are not additional distinct cases. |
| [Formal summary](formal7_summary.md), [status](formal7_status.txt), [covers](formal7_covers.csv), [mutations](formal7_mutations.csv) | Experiment 7 formal runner outputs; [proof scope and assumptions](../formal7.md). |
| [Integration status](exp11_status.txt), [campaign](exp11_campaign.csv), [dispatch](exp11_dispatch.csv), [gate comparison](exp11_gate_comparison.csv), [mutations](exp11_mutations.csv), [recovery](exp11_recovery.csv), [transitions](exp11_transitions.csv) | Experiment 11 archived reference campaign; [test sequences](../exp11.md). Full RTL and targeted functional gates. |
| [Archived Exp 12 status](exp12_archived_status.txt) | Archived RTL/GL/STA replay record. Fresh hosted RTL and power pass listed separately below; [power inputs and units](../exp12.md). Exact [power](../../tools/exp12_ref/power.csv) and [comparison](../../tools/exp12_ref/comparison.csv) tables are already versioned. |
| [Hosted baseline job metadata](baseline_ci.json) | Selected fields from GitHub Actions jobs for runs 52707296154 (GDS, precheck, GL) and 52707296052 (Exp 12). The recorded head SHA is b497bc56e10a69623372e6d60099db2ba86f58f8. Follow the URLs for authoritative hosted status. |
| [Experiment 13 tables](exp13/) | Window, timestamp, control and gate comparisons. [Acquisition limits](../exp13.md). |
| [Experiment 14 tables](exp14/) | Local Icarus 13 reference campaign, including sampled bytes, candidate costs and targeted functional gate checksums. See [reproduction and controls](../exp14.md). |
| [Experiment 15 tables](exp15/) | Local RTL, controls and targeted gate runs on frozen hardware. See the [training protocol and acceptance criteria](../exp15.md). |
| [Experiment 16 tables](exp16/) | Local framed and single-symbol comparisons, negative controls and targeted functional gate pairs. [Run instructions](../exp16.md). |
| [Experiments 17–19](exp17/) | Local reference captures summarized by transaction, compiled schedule and targeted gate comparison. [Reproduction and limitations](../exp17.md). |

Full intermediate logs, routed netlists, GDS, waveforms and power artifacts are deliberately not duplicated here. Archive the matching files from GitHub Actions before retention expires. The [release checklist](../submission.md) explains how to record the final candidate and its own build.
