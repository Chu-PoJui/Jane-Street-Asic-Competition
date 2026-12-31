# Run PinSeq24 in simulation

Run from the repository root on Linux or WSL. The top-level module and HDL sources are already selected in [Makefile](Makefile) and [tb.v](tb.v). Use Python 3.10+, GNU Make and a matching Icarus Verilog compiler/runtime. The examples below were exercised with Python 3.12 and Icarus 13.

## First run without cocotb

```bash
python3 test/check_host_loader.py
python3 tools/custom8.py cafebabe --setup 6 > /tmp/custom.asm
python3 tools/asm24.py /tmp/custom.asm -o /tmp/custom.bin
python3 test/try_custom.py /tmp/custom.bin cafebabe --setup 6 --reply 0x3c
```

The last command loads your binary into the actual RTL through the public host interface. A digital peer acknowledges eight requests and supplies one response bit per symbol. Expect `PASS | 53 words | symbols=cafebabe | setup>=6 clocks | RX=0x3c`. Change the symbols and setup time in the generator and the checker together. To exercise a negative control, keep this binary and change just the checker's setup argument to 5. The first data transition should fail its timing check. Unchanged symbols only provide a lower bound on setup time. [Protocol details](../docs/exp8.md).

## Full default regression

```bash
python3 -m venv test/.venv
source test/.venv/bin/activate
python3 -m pip install -r test/requirements.txt
python3 test/check_i2c_images.py
python3 test/check_imem128.py
(cd test && make -B && python3 -m cocotb_tools.check_results results.xml)
```

Expect 50 tests, all passing, no skips. Use a clean shell without test filters. The host-driver checks above and the [dedicated experiment campaigns](../docs/verification.md) run separately. For waveform inspection, open `test/tb.fst` in GTKWave or Surfer.

## Functional gates

Use the hosted [GDS workflow](../.github/workflows/gds.yaml) or copy the matching routed Verilog netlist from the tt_submission artifact to `test/gate_level_netlist.v`. Use the corresponding IHP PDK under `$PDK_ROOT/ihp-sg13cmos5l` and matching Icarus 13 / vvp 13. From the root with the same Python environment active, run

```bash
(cd test && make -B GATES=yes && python3 -m cocotb_tools.check_results results.xml)
```

Expect 50 functional gate tests. The generated waveform and XML replace the previous ones. These simulations use no SDF. See [physical timing](../docs/physical-design.md) for the separate STA results.
