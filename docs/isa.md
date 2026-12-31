# PinSeq24 instruction set reference

[Architecture](architecture.md) · [Assembler](../tools/asm24.py) · [Timed assembly](timing24.md) · [Loading and running](bringup.md)

This reference describes the banked 128-word implementation. The opcode constants are in [pinseq24.svh](../src/pinseq24.svh), legality and execution are in [pinseq24.sv](../src/pinseq24.sv), and the encoder is [asm24.py](../tools/asm24.py). The 19 assembler mnemonics use 20 hardware opcode encodings (BGEW has two). An instruction is an unsigned 24-bit word, opcode in bits [23:19]. All unspecified operand bits must be zero. Numeric operands accept decimal or hexadecimal, labels are case-sensitive, mnemonics uppercase (the parser also accepts lowercase mnemonics), and `#` starts a comment. Branch operands are absolute labels, not relative offsets.

## Encoding and behavior

D is the requested duration in cycles; the encoded value is D−1. P is a GPIO index (0–7), M an 8-bit mask, V an 8-bit value, A an absolute loaded word address and N an immediate. All other actions take one cycle when successful unless specified below. HALT ends execution.

| Opcode (decimal) | Assembly syntax | Operand bits | Behavior |
| ---: | --- | --- | --- |
| 0 | `HALT RELEASE` / `HALT HOLD` | [0] 0/1 | DONE, release pins / retain pins |
| 1 | `PIN P V D` | [18:16] P, [15] V (0/1), [11:0] D−1 | Change one logical pin |
| 2 | `OUTM M V D` | [18:11] M, [10:3] V, [2:0] D−1 | Masked value update |
| 3 | `DIRM M V D` | same | Masked direction update (1 = output) |
| 4 | `ODM M V D` | same | Masked open-drain mode update |
| 5 | `SETIO M V D` | same | Replace entire direction with M and value with V |
| 6 | `SHOUT P LSB/MSB D` | [18:16] P, [15] 0/1, [11:0] D−1 | Drive selected TX bit, then shift TX toward that end, zero fill |
| 7 | `SHIN P LSB/MSB D` | same | Sample synchronized input, shift into RX (LSB-first stream enters at MSB; MSB-first stream enters at LSB) |
| 8 | `DELAY D` | [15:0] D−1 | No GPIO or shift-register change; wait D clocks (timestamp continues) |
| 9 | `TMO D` | [15:0] D−1 | Set permitted checks for subsequent WAIT/FIFO waits |
| 10 | `WAIT P EVENT CAP D` | [18:16] P, [15:14] EVENT, [13:12] CAP, [11:0] D−1 | Wait for level/edge, optional timestamp action, then D clocks including match |
| 11 | `COUNT N` | [7:0] N | Set loop count (1–255) |
| 12 | `LOOP label` | [6:0] A | Branch if count > 1, then decrement; zero count faults |
| 13 | `LDI TX/RX N` | [18] 0/1, [7:0] N | Load literal byte into selected shift register |
| 14 | `BR COND [P] label` | [18:16] P, [15:13] COND, [6:0] A | Conditional branch; P only for HI/LO |
| 15 | `CMPW N` | [15:0] N | Compare captured 24-bit width with unsigned 16-bit immediate; set LT/EQ |
| 16 | `BGEW N label` | [18:6] N, [5:0] low A | Branch if width ≥ N to address 0–63 |
| 17 | `PULL [WAIT]` | [0] 0/1 | Move TX queue head to TX register; fault or bounded wait when empty |
| 18 | `PUSH [WAIT]` | [0] 0/1 | Enqueue RX register; fault or bounded wait when full |
| 19 | `BGEW N label` | [18:6] N, [5:0] low A | Same as 16, destination 64–127; extended mode only, assembler selects automatically |

For OUTM/DIRM/ODM, mask=0 leaves all selected register bits unchanged; SETIO is a full direction/value assignment, not a masked assignment. LDI N is 0–255. CMPW N is 0–65,535, BGEW N is 0–8,191. The encoded GPIO/shift/WAIT duration is 1–4,096 clocks, mask instruction duration is 1–8, DELAY and TMO are 1–65,536. START initializes the timeout budget to 65,536 checks. TMO itself occupies one clock, and its operand is a budget rather than its execution duration.

| EVENT code | Meaning | CAP code | Meaning |
| ---: | --- | ---: | --- |
| 0 LOW | Sample 0 | 0 NONE | No capture |
| 1 HIGH | Sample 1 | 1 START | Save current timestamp, invalidate width/flags |
| 2 RISE | Synchronized rising edge | 2 STOP | Save sampled interval, close capture |
| 3 FALL | Synchronized falling edge | 3 reserved | Illegal |

| BR condition | Meaning |
| --- | --- |
| 0 AL | Always |
| 1 GE | Captured compare result ≥ |
| 2 LT | Captured compare result < |
| 3 EQ | Captured compare equal |
| 4 HI | Specified synchronized GPIO high |
| 5 LO | Specified synchronized GPIO low |
| 6 TXNE | TX head valid |
| 7 RXSPACE | RX queue can accept a byte |

GE/LT/EQ require a valid CMPW. BGEW and CMPW require a valid STOP width. STOP requires a preceding START capture. Conditional branches take one cycle. The selected next PC must be in bounds (the branch target when taken, the fall-through otherwise). The default mode is 64 words (addresses 0–63); BR/LOOP bit 6 is illegal in that mode. A hardware fault halts before a bad action.

## Fault codes

| Code | Symbol | Cause |
| ---: | --- | --- |
| 0 | F_NONE | No fault |
| 1 | F_PC | Empty start, invalid current or next PC |
| 2 | F_ILLEGAL | Invalid opcode, reserved bits or invalid legacy target encoding |
| 3 | F_LOOP | COUNT 0 or LOOP with count 0 |
| 4 | F_TIMEOUT | WAIT or blocking queue operation exceeds budget |
| 5 | F_CAPTURE | STOP without a pending capture |
| 6 | F_COMPARE | Missing width or compare validity |
| 7 | F_WRAP | Pending timestamp capture reaches a full wrap |
| 8 | F_LOAD | Memory bound exceeded or conflicting load/start at core |
| 9 | F_TX_EMPTY | Nonblocking PULL with no TX byte |
| 10 | F_RX_FULL | Nonblocking PUSH with no RX space |

Host error is a distinct status bit (invalid host command sequence). Do not retry an ambiguous host request simply by toggling REQ again; recover according to the [host protocol](bringup.md). A fault releases all output enables. CLEAR invalidates the image and queues; drain committed results first.

## Assemble and inspect

```bash
python3 tools/asm24.py programs/duration.asm -o /tmp/duration.bin
python3 tools/asm24.py programs/spi_modes.asm --extended -o /tmp/spi_modes.bin
python3 tools/timing24.py programs/responder.tasm -o /tmp/responder
```

Expected duration listing:

```text
00  28080B
01  100802
02  000001
```

The byte stream for the first word is `0b 08 28`. The host sends nibbles B, 0, 8, 0, 8, 2 (command 1 each). `--extended` only changes assembler capacity; the host must also request mode extension after CLEAR and before loading the first nibble.

The timing front end emits ordinary assembly, little-endian binary and timing JSON. It supports explicit deterministic path contracts, branch balancing, duration compensation for control overhead, and reports unresolved dynamic waits ([directives and analysis assumptions](timing24.md)). It is not a general-purpose compiler or an unconditional proof of arbitrary program timing.

## Program examples

See [README](../README.md#protocol-demonstrations) and [experiments](experiments.md) for documented roles and the relevant verification runs. The portable [host loader](../host/pinseq_host.py) accepts assembler-generated binaries without an RTL change.
