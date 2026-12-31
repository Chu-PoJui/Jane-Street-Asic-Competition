# Experiment 8 · Four new programs on the same PinSeq24

**Question.** After freezing a protocol engine, can a developer add a new line code, talk to an open-drain device, operate a scan chain and define a custom handshake using the existing instructions?

[Experiment 7](https://github.com/Chu-PoJui/Jane-Street-Asic-Competition/commit/0df833b9cb714b0c87f2e37b510aa59d85b6dbdb) is the hardware baseline. The [runner](../tools/run_exp8.py) checks a digest over its eight files in `src/`, `info.yaml`, the assembler, the timing compiler and its path analyzer. All four programs use the existing host LOAD and START commands. The checkers interact only with the external Tiny Tapeout ports.

| Test | Program words | Host activity after START | Full RTL measurements |
| --- | ---: | --- | --- |
| [8A · WS2812B](../tools/ws2812.py) | 32 | Refill TX for frames above two pixels | 4,272 bits in six frames. All 4,266 observed periods met the exact cycle target |
| [8B · 1-Wire](../programs/onewire_read_rom.asm) | 44 | Drain RX after completion | Three 64-bit ROMs read correctly. One missing target timed out |
| [8C · JTAG](../programs/jtag_scan.asm) | 84 | Drain RX after completion | 256 scans. All byte values, 16 initial TAP states, 64 TCK pulses per scan |
| [8D · New handshake](../programs/custom_handshake.asm) | 53 | Drain RX after completion | 17 completed eight-symbol transactions and two expected timeouts |

These are separate programs loaded into the same hardware. They reuse pads and run one at a time. The tests demonstrate digital behavior on a frozen design. A physical board, analog pad measurements and protocol certification remain outside this experiment.

![Measured WS2812B output at the first GRB byte boundary for both schedules](exp8.svg)

## Run the experiment

Use the repository root in Linux or WSL, Python 3.10+, GNU Make, Icarus Verilog and the project's cocotb environment.

```bash
source test/.venv/bin/activate
python3 tools/run_exp8.py --waves
cat test/sim_build/exp8/status.txt
```

Open `test/sim_build/exp8/report.html` locally to inspect each edge. It embeds its data and works offline. A complete run prints `Experiment 8 FULL RTL PASS` only after checking the simulator results, every expected test name, table sizes, key timing values, fault outcomes and input hashes. Discard an incomplete run. `--waves` retains `tb.fst` for GTKWave or Surfer. Omitting it saves disk space.

| Invocation | What runs | Subdirectory of `test/sim_build/` |
| --- | --- | --- |
| `python3 tools/run_exp8.py --static-only` | Assembler sweep with standard Python only | `exp8_static/` |
| `python3 tools/run_exp8.py --quick` | Sweep and seven tests with CI-sized stimuli | `exp8_quick/` |
| `python3 tools/run_exp8.py` | Sweep and full RTL stimuli | `exp8/` |
| `python3 tools/run_exp8.py --gates` | Sweep and full functional gate simulation | `exp8_gl/` |
| `python3 tools/run_exp8.py --quick --gates` | Sweep and short gate simulation | `exp8_quick_gl/` |

The gate modes require the matching `ihp-sg13cmos5l` models under `PDK_ROOT` and the extracted top-level Verilog in `test/gate_level_netlist.v`. The reference uses Icarus 12 for RTL, Icarus 13 for gates, cocotb 2.1.0, Python 3.12 and the project Makefile. The netlist digest is recorded for each local gate run. Use the same PDK revision that generated the netlist. These are functional runs without SDF.

Experiment 8 brought the suite to 45 tests. Experiment 9 added five bridge cases. The [integrated suite](../test/README.md) now covers 50 tests in each of `test` and `gl_test`. The GitHub test job also checks existing IMEM and I²C encodings. The full local sweep, the formal proof job, physical signoff and Tiny Tapeout precheck have independent results.

## 8A · Make a data-dependent pulse without a conditional branch

In the [legacy program](../programs/ws2812_legacy.tasm), every ordinary data cell issues the same three instructions.

```asm
PIN   0 1   24
SHOUT 0 MSB 24
PIN   0 0   27
```

P0 starts high. SHOUT replaces its value with the next TX bit at clock 24. A zero makes an early falling edge. A one keeps the pin high until clock 48. Both paths take 75 clocks. There is no data-dependent branch penalty.

| Schedule | T0H / T0L in clocks | T1H / T1L in clocks | Period | Rate at nominal 60 MHz |
| --- | --- | --- | ---: | ---: |
| [Legacy](../programs/ws2812_legacy.tasm) | 24 / 51 | 48 / 27 | 75 | 800.00 kbit/s |
| [V6](../programs/ws2812_v6.tasm) | 19 / 57 | 38 / 38 | 76 | 789.47 kbit/s |

The [legacy datasheet, page 3](https://cdn-shop.adafruit.com/datasheets/WS2812B.pdf) and [Worldsemi WS2812B-V6, pages 4–5](https://www.world-semi.com/downloads/datasheets/en/ws2812b-v6-1.0.pdf) specify different windows. V6 requires at least 1.25 µs per data cell. The simulator uses 16,666 ps per clock. At that precision 75 clocks take 1,249.95 ns, so V6 uses 76 clocks, or 1,266.616 ns. Each frame reserves 18,000 clocks of low time before and after the data, about 300 µs each. Check the revision of a real strip before choosing a profile.

### A byte boundary that would otherwise drift

At the end of the eighth bit, LOOP and the next PULL take one clock each. The [Experiment 6 timing compiler](timing24.md) solves the last low instruction for 25 clocks on legacy or 36 on V6. The loop exit pays one DELAY clock in place of PULL. Removing this adjustment stretches the first measured legacy byte boundary from 75 to 77 clocks. This violates the scheduled period even if a particular LED tolerates the error.

The static sweep compiles 1–85 pixels for both schedules. Each of the 170 images has 11 fixed contracts, covering the final low segment, eight bit periods, frame duration and reset. These assume a successful PULL. The full simulation tests two two-pixel frames from the same load and a separate 85-pixel stream per schedule. Across those frames each profile transmits every byte value. The decoder classifies high times independently of the payload and then compares decoded color order and timing. All 528 byte boundaries, including 172 pixel boundaries, are in the timing total. Each frame's last bit has no following data rise, so the checker measures its high time and reserves its low tail before checking the remaining reset budget.

### Send your own colors

```bash
python3 tools/ws2812.py --profile legacy --rgb ff0000 00ff00 -o test/sim_build/strip
```

This emits timed source, expanded assembly, a little-endian 96-byte image, a JSON timing report and a GRB payload. For red followed by green the payload is `00 ff 00 ff 00 00`. Load the image once. Supply a new payload and START again to change colors at the same frame size. HALT holds P0 low. Changing the pixel count or profile requires loading a new image.

A single byte counter allows 255 bytes or 85 whole pixels in this program. Eight preloaded FIFO bytes cover two complete pixels. Longer frames need a host averaging one byte per 600 or 608 clocks with enough headroom for service jitter. The 85-pixel test uses the simulated port to refill TX while the program runs. It does not establish RP2350 throughput. An empty PULL stops at PC 3 with fault 9 and releases the pins. CLEAR and a reload restore operation. The [checker](../test/test_ws2812.py) also detects intentionally incorrect zero and one widths, bit order, latch duration and byte timing.

## 8B · A device controls the next event

The [1-Wire example](../programs/onewire_read_rom.asm) uses P0 as open-drain with an external pull-up. The [single-device model](../test/test_onewire.py) resolves the wire every clock and rejects any active-high drive. SETIO starts a low pulse and DELAY keeps it low for the remaining 29,999 clocks. After release, WAIT first observes high, then timestamps the presence interval. A missing device produces fault 4 at PC 6 and leaves RX empty.

The program sends Read ROM (33h), LSB first. Write slots pull low for 6 or 66 µs. Read slots start with 3 µs low and issue SHIN at 14 µs, using the synchronized input. A slot lasts 73 µs at nominal 60 MHz. The write-to-read transition adds one COUNT clock. The eight returned bytes fill RX exactly. The host checks CRC-8. See the [DS18B20 datasheet](https://www.analog.com/media/en/technical-documentation/data-sheets/ds18b20.pdf) for the single-device restriction and slot timing. This model assumes an ideal pull-up and an externally powered device. It covers neither Search ROM nor temperature conversion.

## 8C · A scan that crosses the instruction bank boundary

Use the [128-word loader](../tools/imem128.py) for the 84-word [scan](../programs/jtag_scan.asm). P0, P1 and P2 drive TCK, TMS and TDI. P3 receives TDO. Five rising edges with TMS high reset the target. The controller reads a 32-bit IDCODE, selects BYPASS with four ones and shifts the input byte through a one-bit register. TDO changes on falling edges. SHIN issues one core clock after TCK rises and reads the synchronized value. Control operations can stretch TCK. The checker requires at least six core clocks per half period.

The [target model](../test/test_jtag.py) uses the 16 TAP states with an assumed four-bit IR and IDCODE after reset. See the [TI TAP description](https://e2e.ti.com/cfs-file/__key/communityserver-discussions-components-files/908/lm3s9D92.pdf#page=184). The test uses 256 different IDCODE fixtures and 256 TX bytes over 16 starting states in total. Each scan returns the IDCODE in little-endian order and BYPASS equal to `(TX << 1) & 255`. The program loads once for the entire sweep and returns the TAP to Idle after each scan.

## 8D · Define a handshake after the design freeze

The [generator](../tools/custom8.py) embeds eight four-bit symbols and a setup time into an ordinary 53-word image. To reproduce the checked example, run `python3 tools/custom8.py 938f1c6a --setup 4`. Different sequences require a reload. This synthetic example was defined for this experiment and is independent of the three named protocol formats.

1. Wait for P5 (ACK) low, present a symbol on P3…P0 and wait 2–8 clocks.
2. Raise P4 (REQ). Hold the symbol while waiting up to 256 opportunities for ACK.
3. Sample the response on P6, lower REQ and wait for ACK to return low.
4. Repeat eight times and PUSH the result, first response in bit zero.

The [test target](../test/test_custom.py) changes ACK on a falling phase after it observes REQ. An ACK delay of 253 clocks becomes visible to WAIT on opportunity 256. That last legal sample succeeds. With 254 clocks or no ACK, the program times out, releases every output and leaves RX empty. The full sweep adds 16 symbol and timing combinations. This is a digital sampling experiment. The exact phase of an asynchronous transition on a board can change the sampled clock.

## Evidence and limits

The two WS2812B edge tables are `ws2812/reuse.csv` and `ws2812/stream.csv`. The remaining files are `ws2812/faults.csv`, `ws2812/starvation.csv`, `onewire/rom.csv`, `jtag/scan.csv` and `custom/handshake.csv`. Inspect `build/sweep.csv` for every static schedule. `manifest.json` records the actual simulation inputs.

The reference netlist comes from the [Experiment 7 GDS job](https://github.com/Chu-PoJui/Jane-Street-Asic-Competition/actions/runs/51377472504). Its SHA-256 is `4a729ff41b482999808359459c7e558e55abe4c270bdf2a1159cd101249a79fc`. The matching IHP revision is `e73adb4045731ddec21634146d536380057f6a26`. The new simulations do not update physical timing, power or area. A claim about fabricated hardware would require testing a real device, including voltage compatibility, pull-ups, edge rates and host bandwidth.

AI assistance helped design the software schedules, build cocotb targets, run the simulations, review discrepancies and prepare the report. The measurements come from simulated Tiny Tapeout pins. The earlier formal properties apply within their original assumptions. The new protocol cases are simulation tests.
