# Experiment 5 · Event-driven adaptive protocol responder

Can PinSeq24 measure a pulse and choose a response with deterministic latency after a single host start?

In the full RTL run, the [16-word program](../programs/responder.asm) classified 512 consecutive pulses after one START. Every response began five clock periods after the first rising clock edge that sampled the input low. This includes the input synchronizer. The latency measured directly from an asynchronous input transition depends on clock phase.

![Measured pulse response waveforms and a grid of sampled widths for seven pulse durations at sixteen input phases](responder.svg)

## Reproduce the experiment

Use the same [PinSeq24 hardware as Experiment 4C](https://github.com/Chu-PoJui/Jane-Street-Asic-Competition/commit/3f9bb0fa0addaef01cc15fb5ea837e52a327a78a). The two programs use the legacy loader. The test drives only top-level ports. No RTL, timing constraints, floorplan or synthesis settings change.

In the project root with Icarus Verilog, Make and the test environment installed, run

```bash
source test/.venv/bin/activate
python3 tools/run_responder.py --quick
python3 tools/run_responder.py
```

The standalone ZIP runs from the same directory before installation. Replace the script path with the ZIP path. After editing the installed code, use the script so that the simulator picks up your changes.

Read `test/sim_build/responder/status.txt` first. A failed or interrupted run leaves an INCOMPLETE marker. Quick runs have a separate `responder_quick` folder. Both produce six CSVs, machine code in little-endian order, listings, the cocotb log, XML and a waveform file. Open `tb.fst` and inspect clk, ui_in, uo_out, uio_in[0], uio_out[3:1] and uio_oe. The times in stream.csv refer to the accompanying FST, in picoseconds.

The standalone runner always uses RTL. The project's normal Makefile also includes the six short tests in RTL and functional gate simulations. Run `bash tools/run_spi_lab.sh` for the default regression including the previous 28 cases. The dedicated SPI-only option still selects only SPI tests. The figures here use Icarus Verilog 12.0, cocotb 2.1.0 and a 16,666 ps clock. The long sweep runs separately from the default regression.

## Protocol and timing contract

Keep P0 low through CLEAR, LOAD and START. Wait until SETIO has set output enable to 0x0E. P0 is an input. P1, P2 and P3 are push-pull outputs, low while waiting. All other pins remain inputs. The chip stays BUSY between responses. Send no host commands while collecting a stream. Each accepted pulse produces exactly four high clocks on one output.

| Sampled P0 high time W | Output | Mask | Stream count |
|---|---|---|---:|
| 1–59 clocks | P1 short | 0x02 | 157 |
| 60–119 clocks | P2 medium | 0x04 | 186 |
| 120–65,536 clocks | P3 long | 0x08 | 169 |

Both edges pass through the same input synchronizer. WAIT RISE START records the initial timestamp, and WAIT FALL STOP subtracts it from the stop timestamp. The two waits are adjacent. Even consecutive sampled edges can be timed. The 60 and 120 clock thresholds are example protocol choices, approximately 1 and 2 microseconds at 60 MHz.

Define F as the first rising clock edge that samples P0 low after the high pulse. A pulse captured as W clocks had its first high sample at F − W. For the balanced program the schedule is

| Edge | Action |
|---|---|
| F | First input flop captures low |
| F + 1 | Second input flop captures low |
| F + 2 | WAIT consumes the synchronized fall and saves elapsed |
| F + 3 | BGEW tests the long threshold |
| F + 4 | BGEW tests the medium threshold, or DELAY 1 on the long path |
| F + 5 | OUTM asserts the selected output |
| F + 9 | OUTM clears all response bits |
| F + 10 | Branch back to arm |
| F + 11 | First available WAIT RISE sample |

The response takes three clocks from core recognition or five from F. Only the sampled latency is fixed. At 60 MHz, five clocks take about 83.33 ns and four clocks take about 66.67 ns. A physical input has up to an additional clock of sampling uncertainty in the ideal digital model. This experiment does not model metastability, pad delay, board loading or output skew.

## Measurements and controls

| File | Full campaign | Observed result |
|---|---|---|
| width.csv | 267 diagnostic pulses, 1–257 and ten longer widths through 65,536 | Every 24-bit readback matched the sampled interval |
| stream.csv | 512 identical input events per schedule, fixed seed 0x5EED | Direct path 4–5 clocks, balanced path 5 clocks throughout |
| rearm.csv | 9 ordered class pairs × 12 low intervals | 36/36 second pulses captured at gaps 9–12, 0/72 at gaps 1–8 |
| phase.csv | 7 high times × 16 rising phases | 104 captures and 8 expected misses of a half-clock pulse |
| timeout.csv | Last legal edge, missing rise and missing fall at budgets 16 and 65,536 | Both boundary cases responded, all four faults released pins |
| sparse.csv | 8 pulses without host access and 8 separate diagnostic readbacks | All classes correct with the one-clock timestamp correction |

### 5A · How accurate is the timestamp?

The checker holds the input steady after a response while it reads live pages 4–9. A concurrent STOP could change a multi-nibble value. Diagnostic reads occur separately from the autonomous stream. The synchronous sweep checks every width from 1 through 257 and selected larger values, including 65,535 and 65,536. An error of zero refers to the sampled interval.

### 5B and 5C · Does the decision affect latency?

The control image redirects the first BGEW straight to long, bypassing the alignment slot. Everything else, including program size and input sequence, stays fixed. The direct image answers long pulses one clock earlier. The balanced image spends that clock on DELAY 1. It aligns all outputs to the slower path.

The test precomputes widths and low intervals independently of the responses. It holds the host command pins constant, watches ACK and BUSY, and checks the pin mask and duration on every event. Each image gets one START. All nine ordered pairs of classes occur. Inspect rows with event 2, 3, 4 and 5 for the 59, 60, 119 and 120 clock boundary decisions.

A rise first sampled at F + 9 reaches the event logic at F + 11. A rise one clock earlier reaches it during the branch and is lost. There is no pending-edge queue. The gap sweep also sends a third pulse to check recovery in all 108 trials. Leave at least nine sampled low clocks between pulses and add margin for an asynchronous source.

### 5D · What does an asynchronous source see?

The testbench schedules both transitions in integer picoseconds at phases centered in 16 bins. It avoids exact clock coincidences. The independent oracle rounds each transition up to its first sampling edge and subtracts the indices. Each captured pulse is checked against readback, pin selection and registered response time. A missed pulse must produce no response and leave the previous timestamp unchanged.

At 59.75 clock periods, four phases produced 59 samples and twelve produced 60. A 0.5-period pulse was visible in eight phases. The time from the actual input transition to the registered response edge ranged from 83.851 to 99.476 ns in the finite sweep. The simulation period is 16.666 ns. Do not use these endpoints as silicon timing bounds.

## Idle time and fault recovery

The 16-word program permits 65,536 checks per WAIT, about 1.09 ms at 60 MHz. A matching event on the final check succeeds. An idle timeout traps at PC 2 and a missing falling edge traps at PC 3. Fault code 4 latches, BUSY clears and OE becomes zero. The test keeps the pins under observation after the fault and demonstrates CLEAR, reload and START. Recovery requires host action.

For devices with long quiet periods, use the [17-word program](../programs/responder_sparse.asm). BR LO polls P0 while it is low, so the low-idle path never enters a timed wait. WAIT HIGH START runs on the second high sample. The raw width is W − 1, so BGEW uses 59 and 119. Add one to the raw elapsed readback. The full test waits 131,076 low clocks before its first pulse and includes a 65,537-clock gap mid-stream. All eight responses take five clocks from F.

Use the sparse program only when every high pulse spans at least two sampled clocks. A one-sample glitch can leave it waiting for HIGH. Silence then causes a timeout, or a subsequent rising pulse can be measured with an incorrect offset. A separate negative test verifies that one isolated sample followed by silence traps at PC 3 with OE zero. The sparse variant retains a timeout on a stuck-high input. Its quiet loop costs active branch execution. No power comparison was made.

## Evidence scope

The results above come from RTL simulation. Confirm the six new short cases in the gate-level job for the same commit, together with precheck and the physical report. The existing physical summary may retain its 3F label because the hardware configuration is unchanged. A green earlier workflow describes its own commit only.

AI assistance was used to draft the assembly variants, cocotb checks, runner, diagram and this write-up. The timing claims come from executed simulations and the stated sampling model. The testbench checks predictions against public pins and readbacks. The direct image, early second pulses, sub-cycle inputs and watchdog faults serve as controls.
