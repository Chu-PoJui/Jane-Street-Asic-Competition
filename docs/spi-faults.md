# Experiment 4C · Which SPI faults can a data check miss?

The same [PinSeq24 RTL](https://github.com/Chu-PoJui/Jane-Street-Asic-Competition/commit/710ace5cdee97afe9697fec34b8bfda729968ce6) runs both nominal and intentionally altered programs. Each program is assembled and loaded through the public host interface. The target also injects return-data faults. All observations come from the Tiny Tapeout ports and FIFO readback. No internal nets are forced.

![Four levels of SPI checking and one example with two different timing faults](spi-fault-coverage.svg)

## Reproduce

Use the existing Experiment 4 environment with Icarus Verilog, Make, and cocotb. The reference run used Icarus 12.0 and cocotb 2.1.0. Run from the repository root. The short command tests H = 8 only. The second command runs the complete matrix. Adjust parallelism with `--jobs 1` through `--jobs 6`.

```bash
source test/.venv/bin/activate
python3 tools/run_spi_4c.py --quick
python3 tools/run_spi_4c.py
```

If using the standalone ZIP, substitute the path to PinSeq24-4C.zip for tools/run_spi_4c.py. The optional patch installs the sources for the commands above. Both routes run the same simulation. They leave the default 28-test regression and physical flow unchanged.

- Read `test/sim_build/spi_4c/status.txt` first. An incomplete run invalidates any earlier results in that directory. Quick runs use `test/sim_build/spi_4c_quick/`.
- Inspect `coverage.csv` by fault family. Trace individual trials in `trials.csv` using H, mode, bytes, fault and target. A detected value of 1 means the testbench observed a discrepancy. The pass condition also requires the expected signature, valid controls and a complete test matrix.
- Use `H8/tb.fst` for H = 8, or the corresponding H directory. The start_ps and end_ps columns bracket host setup, transfer and readback in that rate's simulation. Inspect uio_out bits 0, 1, 3 (SCK, MOSI, CS_n), uio_in bits 2, 6, 7 (MISO, CPHA, CPOL), uio_oe and uo_out. The images folder contains the actual controller programs. External MISO faults use clean.asm.
- Open `fifo.csv` for the independent hardware fault tests. Each H directory also preserves its log and cocotb XML. One cocotb test drives many transactions.

## Cases and denominator

One distinct case is a tuple of H, SPI mode, byte count and fault type. H is the number of system clock cycles in a half-period. The nominal 60 MHz core yields 3.750, 3.333, 3.000, 2.500, 2.000 and 1.000 MHz SCK at H = 8, 9, 10, 12, 15 and 30. Every rate runs modes 0–3 and lengths 1–8. Payloads are deterministic, with a non-palindromic first TX byte (0x96) and a mixed first response byte (0x3C). The same payloads are used for paired trials.

| Injection | Source and change | Cases |
|---|---|---:|
| cs_setup_short, cs_hold_short | Shorten either CS interval by one core clock | 384 |
| sck_short, sck_long | Change each active SCK half-period by one core clock | 384 |
| boundary_gap | Insert a branch only between successive bytes | 168 |
| seven_clocks, nine_clocks | Change COUNT to generate seven or nine bits per queued byte | 384 |
| mosi_lsb | Shift TX least-significant bit first instead of MSB first | 192 |
| miso_bit_flip | Target flips the least significant bit of the first return byte | 192 |
| miso_stuck_0, miso_stuck_1 | Target returns constant zeros or ones at every sample | 384 |
| sample_early, sample_late | Move SHIN by one clock and compensate the adjacent duration | 384 |

A one-byte frame has no internal boundary. Excluding the 24 impossible boundary cases leaves 13 × 192 − 24 = 2,472. Apply one fault at a time. For the two sample shifts only, repeat with the diagnostic target. These 384 repeat trials share the original case IDs. Add 192 clean transfers per target type for a total of 3,240 SPI trials. Separate FIFO checks do not enter these counts.

## How the checker works

The stable target responds to observed SCK launch edges. The diagnostic target makes each MISO bit correct for just the intended clock, with the complement on neighbouring clocks. It is a directed simulation stimulus for measuring sample placement. A normal target may keep the same bit valid across all three cycles.

The monitor receives the nominal mode, payloads, observed pins and RX bytes. It has no fault label. It checks CS, SCK edge count, half-periods, byte boundaries, MOSI at the specified sample edges and RX data. A separate function validates the injected signature after scoring. Unexpected pin directions, timeouts, status codes, missing trials and skipped tests fail the run. They never count as hits.

| Cumulative checker | Distinct cases detected | Coverage |
|---|---:|---:|
| RX readback only | 960 | 38.83% |
| MOSI and RX data | 1,152 | 46.60% |
| Data plus pin timing and framing | 2,088 | 84.47% |
| Above plus paired diagnostic retests | 2,472 | 100.00% |

The 936 additional timing detections comprise 384 CS faults, 384 SCK width faults and 168 gaps. The 384 stable-data misses were exactly the sample shifts. Every probe retest exposed an RX mismatch while the output waveforms matched the clean case. All 384 clean controls had zero alarms. A blank max_boundary_error means there was no valid eight-bit boundary to measure. The digital timing contract is specific to this program. A deviation can be legal for a different SPI target.

For H = 8, mode 0 and two bytes, the normal transfer occupies 264 clocks with CS low and receives 0x3C99. The boundary fault still receives 0x3C99 but holds CS low for 265 clocks. A late sample keeps CS low for 264 clocks and returns 0x3C99 on the stable target. It returns 0xC366 on the diagnostic target.

## Hardware fault handling and limitations

Protocol cases complete with core status 0x20 (DONE). Their detection is external. A separate set of 6 rates × 4 modes × 2 FIFO conditions checks F_TX_EMPTY (9) and F_RX_FULL (10). All 48 trials reported the expected code, fault PC and released outputs. The overflow test verified the eight older bytes were intact. Each trial verified a successful nominal transaction after CLEAR and reload.

This is an RTL functional simulation of the specified faults. It does not establish exhaustive device fault coverage or physical timing margins. The 28 tests from the earlier gate-level run exclude this extended campaign. There is no SDF, board, or silicon measurement here. The Python testbench, runner and analysis were developed with AI assistance.
