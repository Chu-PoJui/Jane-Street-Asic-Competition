# Program, load and bring up PinSeq24

[Architecture](architecture.md) · [ISA](isa.md) · [Tiny Tapeout datasheet](info.md)

The supported design is a pre-silicon ASIC. The host transaction implementation below is tested against RTL; the board adapter follows the Tiny Tapeout MicroPython API and has not been run on an actual fabricated PinSeq24. Use the board firmware and pinout for the selected shuttle.

## 1. Run locally first

Linux / WSL with Python 3.10+, GNU Make, Icarus Verilog:

```bash
python3 -m venv test/.venv
source test/.venv/bin/activate
python3 -m pip install -r test/requirements.txt
python3 tools/asm24.py programs/duration.asm -o /tmp/duration.bin
python3 test/check_host_loader.py
(cd test && make -B && python3 -m cocotb_tools.check_results results.xml)
```

The standalone host test requires only Python and matching iverilog/vvp, without cocotb. It compiles the four actual RTL modules, uses a clock-stepped process adapter to drive the top-level pins, and checks the public driver with both legacy/extended loading, GPIO duration, queue ordering via loopback, staged-byte shift order, fault retention and an ACK-timeout reset recovery. It prints HOST LOADER PASS on success. CI runs [host-loader.yaml](../.github/workflows/host-loader.yaml). The original Makefile regression remains independent.

## 2. Electrical and clock setup

| Signal | Host connection |
| --- | --- |
| ui[3:0] | Data nibble |
| ui[6:4] | Command |
| ui[7] | REQ toggle |
| uo[6:0] | Reply/status |
| uo[7] | ACK toggle |
| uio[7:0] | Program-specific external protocol signals |
| clk | Project clock |
| rst_n | Active-low reset |

Keep the RP2 bidirectional port outputs disabled unless a program explicitly requires a host-driven input and there is no contention. Disconnect external drivers for the first GPIO test. Use compatible supply/logic levels, common ground and external pull-ups for I²C/1-Wire. Bias active-low chip selects and UART idle high as required while pads are released. Do not connect a driver to an ASIC output. Use the [Tiny Tapeout demo board guide](https://tinytapeout.com/guides/get-started-demoboard-etr/) and [firmware reference](https://github.com/TinyTapeout/tt-micropython-firmware).

The first bring-up uses 1 MHz so a logic analyzer can easily observe the basic sequence. For protocol rate examples, supply the nominal 60 MHz clock if supported by the board; measure the actual clock and I/O timing. A program assembled for 60 MHz changes baud/rates if the physical project clock changes. Maintain reset for several actual project-clock edges with REQ low. After reset, ACK and status must be zero. After deselection, reset and reload.

## 3. Host transaction contract

Set command and data while keeping REQ unchanged, allow the bundled payload to settle, toggle REQ once, wait for ACK to match, then allow the reply to settle before reading. Keep payload and REQ stable until acknowledged. Only one outstanding request is permitted. ACK is not a success flag.

| Command | Operation |
| ---: | --- |
| 0 | Select live status, no data |
| 1 | Append low-first nibble (six per instruction) |
| 2 / 3 | Set low / high nibble of TX staging byte |
| 4 | START at PC zero using staged TX; preserve FIFO queues |
| 5 | CLEAR, discard current image, TX/RX and errors; release pins |
| 6 | Select read page (data 0–15) |
| 7, data 1 | Try TX enqueue; reply 1 on transfer |
| 7, data 2 | Try RX dequeue to stable snapshot; reply 1 on transfer |
| 7, data 3 | Enable extended capacity before first LOAD nibble; reply 1 |

Status page 0: busy [6], done [5], host error [4], core fault [3:0]. Page 1 PC, pages 2–3 RX shift register, pages 4–9 elapsed time (low nibble first), page 10 partial word count, pages 11/12 TX/RX level snapshots, pages 13/14 last successful RX pop low/high, page 15 result of the latest FIFO request (including rejected enqueue or empty pop) or successful extension. Multi-nibble live readback is coherent only when the captured register cannot change. Failed RX pop leaves the previous snapshot unchanged. RX can be drained after a core fault.

The portable [Host](../host/pinseq_host.py) provides these commands. Transport callbacks write an eight-bit host input, read eight output bits, and wait long enough for a project clock and signal settling. Clock generation is outside the host driver. After an uncertain ACK or transport failure, do not replay a possibly executed command. Reset with REQ low and construct a new host. On a core fault, read the code/PC and drain committed bytes before CLEAR. CLEAR and reset deliberately destroy pending data.

## 4. RP2350 example (planned hardware use)

On a selected Tiny Tapeout shuttle containing the design, use the documented firmware project-selection API. Verify the top name and SDK version before enabling. The following is intended for MicroPython with the board in control mode and no competing external driver on the host pins. It is a starting point for board bring-up, not a completed board qualification.

On your PC:

```bash
python3 tools/asm24.py programs/duration.asm -o /tmp/duration.bin
```

Copy `host/pinseq_host.py`, `host/ttboard_adapter.py` and `duration.bin` to the board's MicroPython filesystem (for example with the Tiny Tapeout SDK file manager or Thonny). Run from the board console after verifying actual hardware selection:

```python
from ttboard.demoboard import DemoBoard
from ttboard_adapter import connect_after_select

tt = DemoBoard.get()
# On a shuttle containing this design:
tt.shuttle.tt_um_pj_pinseq24.enable()
h = connect_after_select(tt, clock_hz=1_000_000)
with open("duration.bin", "rb") as f:
    h.load_binary(f.read())
h.start()
print(h.wait_done())  # terminal PC 2
print(h.status())     # done=True, no fault
h.clear()             # releases all outputs and discards the image
```

Trigger the analyzer on the P0 rising edge; expect a high pulse of four clocks and a driven low interval of at least three clocks (HALT HOLD retains the low state). Verify the duration using the measured clock, not host software time. The host polls status only after START and does not generate the pulse itself. If the firmware API differs, adapt BoardTransport to the actual SDK; no physical-board compatibility or host throughput is claimed.

## 5. Try an actual protocol / define a new one

| Example | Assemble / load | Connect and run |
| --- | --- | --- |
| UART TX | `python3 tools/asm24.py programs/uart_tx_fifo.asm -o /tmp/uart.bin` | At 60 MHz, P0 TX at ~115163 baud, 8N1. Queue 1–8 bytes, START, wait for DONE. |
| SPI 0–3 | `python3 tools/asm24.py --extended programs/spi_modes.asm -o /tmp/spi.bin` | P0 SCK, P1 MOSI, P2 MISO, P3 CS_n. Set P7 CPOL/P6 CPHA externally before START; see [SPI procedure](spi-modes.md). |
| I²C | [Controller instructions and peer wiring](i2c.md) | Open-drain, external pull-ups, nominal 100/400 kHz for the respective programs. |
| Custom handshake | `python3 tools/custom8.py 938f1c6a --setup 4 > /tmp/custom.asm` then `python3 tools/asm24.py /tmp/custom.asm -o /tmp/custom.bin` | Generated image uses P3:0 data, P4 REQ, P5 ACK, P6 response. Review [Exp 8](exp8.md) for expected peer behavior. |

The UART program can be tested after copying uart.bin to the board and resetting with the target 60 MHz clock:

```python
h = connect_after_select(tt, clock_hz=60_000_000)
with open("uart.bin", "rb") as f:
    h.load_binary(f.read())
for b in b"HELLO":
    if not h.push_tx(b):
        raise RuntimeError("TX queue full")
h.start()
print(h.wait_done())
```

UART wire timing is generated by the sequencer. For SPI use `h.load_binary(image, extended=True)`, queue input bytes, set the mode pins before START and drain RX with `h.pop_rx()` until None. Do not use wait_done alone with an indefinitely listening program or a stream whose FIFO needs service. The board adapter is intentionally conservative and unbenchmarked; start with preloaded bursts. High-rate sustainable streaming requires measuring or improving host service latency.

For a new protocol, edit a documented .asm image, run asm24.py, load the resulting binary and connect an appropriate peer. For a complete edit–assemble–load–readback exercise using a simulated peer, see the [custom test](../test/README.md). The [custom generator](../tools/custom8.py) can change the symbols and setup delay without modifying RTL. Use [Exp 8](exp8.md) to reproduce the corresponding directed digital test. The [timed assembler](timing24.md) is useful for controlling branch overhead. New protocol programs still need their own verification and compatible electrical interface.
