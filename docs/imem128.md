# Experiment 3 · twice the program space

Can PinSeq24 execute 128 instructions with the same visible cycle timing as the 64-word design, run its existing binaries and meet 60 MHz? The reference is [6194070](https://github.com/Chu-PoJui/Jane-Street-Asic-Competition/commit/6194070f6879066c8e9aca7bf35360ade4eb3a60). Preserve that build as a fallback. The candidates share one RTL source, one host protocol and the existing 8 × 4 floorplan.

| Configuration | Program store | Read address |
|---|---|---|
| Reference | 64 × 24, 192 bytes | PC[5:0] |
| 3A flat | 128 × 24, 384 bytes | PC[6:0] |
| 3B banked | Two 64 × 24 banks, 384 bytes total | PC[6] chooses a bank. Each has six local address bits. |

Both candidates use flop storage and combinational reads. At a PC update, 3B writes the destination bank's address register on the same rising edge as the PC. The inactive bank keeps its previous address. A timed action moves the address when HOLD expires. This can reduce address loading at the cost of additional flops and control. Synthesis may restructure the muxes. Check the actual critical path before drawing conclusions about the cause of any timing change.

## Load a program

Keep the original transport and pinout. See [host handshaking](info.md) and [FIFO operations](fifo.md). Two choices are independent. The layout selects flat or banked storage at synthesis. The host selects the accessible capacity per load.

| Operation | Behavior |
|---|---|
| Reset or CLEAR | Empty image. Limit 64 words. The 65th complete word raises F_LOAD (8). |
| Command 7, data 3 | After reset or CLEAR, before any LOAD digit, enable 128 words. Expect reply 1 on page 15. A late request sets host error. |
| Command 1 | Six nibbles, least significant first. An 8-bit count distinguishes 128 from zero. Word 129 raises F_LOAD. |
| Command 4 | Begin at zero. Mode and program persist across HALTs and successive STARTs. |
| Command 6, data 1 | Read all seven PC bits from the reply. The ACK is separate. |

An old loader never needs the extension. A new loader must check the reply before sending data. Older chips reject this formerly reserved request. CLEAR invalidates all words without resetting each storage bit. LOAD locks the mode on the first nibble. The old assembler still rejects a 65-word image unless explicitly asked for the extension.

```sh
python3 tools/asm24.py --extended programs/multiprotocol128.asm -o /tmp/combo.bin
python3 tools/select_imem.py
```

To load through the test host, call `await load_extended(h.send, words)` from [imem128.py](../tools/imem128.py). It sends CLEAR and the extension request before appending each word. A subsequent call to the legacy `h.program` clears that mode.

## Control transfers

- BR and LOOP use bits 6 through 0 for an absolute target. Bit 6 remains illegal in legacy mode. Branches still take one cycle.
- BGEW retains the entire 13-bit threshold in bits 18 through 6. Opcode 16 selects addresses 0–63. Opcode 19 selects 64–127 and is illegal in legacy mode. Both use bits 5 through 0 for the low address. The assembler chooses the opcode.
- Fall-through compares the full eight-bit sum PC + 1 with the number loaded. At word 127, a HALT or valid taken branch can retire. Falling past the image raises F_PC (1) before changing a GPIO or consuming a FIFO byte.
- No instruction fetch bubble is inserted. The first issued instruction acts one rising edge after START acceptance. An action with duration N occupies N clocks including issue. The next instruction acts N edges later unless it waits for an external event.

## A use for the extra 64 words

The [97-word image](../programs/multiprotocol128.asm) links the existing I²C, SPI and UART TX examples with four entry instructions. Set P7 and P6 before START and hold them stable through dispatch. Each operation needs a new START. The host still handles payloads and selects a simulated peer. There is a single load across all four operations.

| P7 | P6 | Example | Code range | Expected terminal PC |
|---|---|---|---|---|
| 0 | 1 | SPI mode 0 sends 0x9F and receives 0x10 | 68–85 | 85 |
| 0 | 0 | I²C at 400 kHz uses 0x10 as a pointer at address 0x50 and receives 0xAB, 0xCD | 4–67 | 67 |
| 1 | Either | UART TX sends 0xCD with 521 clocks per bit | 86–96 | 96 |
| 0 | 1 | Repeat SPI without a reload | 68–85 | 85 |

The I²C target stretches one clock by 27 system cycles. The first two instructions release the output enables and clear open-drain mode when entering a new run. HALT HOLD may keep outputs driven between runs. Isolate inactive peers externally, including during transitions. Use I²C pull-ups on hardware. This is a sequential demonstration on shared pins.

## Reproduce and decide

From a clean checkout with test dependencies installed, select one variant per commit. Keep the original SDC and clock. The selection command edits only the top-level localparam.

```sh
python3 tools/select_imem.py banked
python3 test/check_imem128.py
python3 test/check_i2c_images.py
(cd test && make -B && python3 -m cocotb_tools.check_results results.xml)
python3 formal/prove_imem.py
python3 formal/prove_host.py
```

Use `python3 tools/select_imem.py flat` for 3A. Both SAT checks require Yosys and either the reference commit in Git history or `--baseline /path/to/6194070`. The core check compares one-step core transitions for a common symbolic instruction and inputs from corresponding states, first legacy versus 3A in legacy mode and then 3A versus 3B. It checks architectural PC, status, register state, FIFO strobes, pin values, write intent and usable fetch address. It abstracts the instruction arrays. The separate host check proves reset and a matching one-step transition with the same inputs and a six-bit legacy PC, excluding acceptance of the newly allocated command 7 with data 3. A coincident counter wrap and final HOLD can change a private bank address during terminal FAULT. The PC still matches. Instruction reads are irrelevant in FAULT and the only exits, reset and CLEAR, realign both banks.

For an automated comparison with the reference in Git history, run `bash tools/compare_legacy.sh`. To compare manually, run `make -B COCOTB_TEST_MODULES=test` in the test folder of both the reference and candidate for the 20 legacy tests alone. Save each tb.fst before running another test. Use `python3 tools/compare_pads.py old.fst new.fst` with fst2vcd installed. The comparator checks timestamps and all sampled top-level signals at falling edges outside reset. The full suite adds five tests for depth, duration, jumps, width thresholds, fault behavior and one-load operation.

| Acceptance gate | Required evidence |
|---|---|
| Legacy behavior | 11 byte-identical example images, all 20 old tests and zero differences in the legacy pad traces |
| Extended behavior | Five additional tests, including exact cycles at the 63/64 boundary and safe operation at 127 |
| Physical timing | Tiny Tapeout post-route STA at 16.666 ns. All three corners need nonnegative setup and hold slack, zero setup and hold TNS, and zero max fanout, slew and capacitance violations. |
| Integration | Same commit passes test, GDS, gl_test and precheck. Confirm 25 tests in both RTL and gate logs for Experiment 3. With [Experiment 4](spi-modes.md) the suite has 28 tests. |

The GDS job appends a nonblocking report to its summary. Its exit code is 0 for pass, 1 for a missed timing or electrical target and 2 for incomplete or mismatched inputs. A green workflow alone does not settle this experiment. Run `python3 tools/imem_report.py runs/wokwi` from the corresponding source tree to reproduce the table. Compare standard-cell area, utilization, wire length and estimated power under the same flow. Keep timing and safety as hard requirements. Prefer the larger worst-corner setup margin among passing designs, using area and power as tie breakers. A single run measures a particular layout and tool revision.
