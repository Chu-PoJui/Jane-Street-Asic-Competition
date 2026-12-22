#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Run from WSL or Linux with the project's cocotb environment active.
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ $# -gt 1 || ( $# -eq 1 && "$1" != --spi-only ) ]]; then
    echo "Usage: bash tools/run_spi_lab.sh [--spi-only]" >&2
    exit 2
fi
for tool in python3 iverilog vvp make cocotb-config; do
    command -v "$tool" >/dev/null || { echo "Missing $tool. See docs/spi-modes.md." >&2; exit 2; }
done
mkdir -p test/sim_build
python3 tools/asm24.py --extended programs/spi_modes.asm -o test/sim_build/spi_modes.bin \
    >test/sim_build/spi_modes.lst
echo "Assembled $(wc -c <test/sim_build/spi_modes.bin) bytes"
args=()
minimum=28
if [[ ${1:-} == --spi-only ]]; then
    args=(COCOTB_TEST_MODULES=test_spi_modes)
    minimum=3
else
    python3 test/check_imem128.py
    python3 test/check_i2c_images.py
fi

cd test
make -B GATES=no "${args[@]}"
python3 -m cocotb_tools.check_results results.xml
python3 - "$minimum" <<'PY'
import csv
from pathlib import Path
import sys
import xml.etree.ElementTree as ET

cases = ET.parse("results.xml").findall(".//testcase")
names = {case.get("name") for case in cases}
required = {"spi_one_load_all_transitions", "spi_second_clock_rate", "spi_sample_cycle_probe"}
if not required <= names or len(cases) < int(sys.argv[1]) or any(
        case.find(tag) is not None for case in cases for tag in ("skipped", "failure", "error")):
    raise SystemExit("Incomplete regression. Check results.xml and remove test filters.")
with Path("output/spi_modes.csv").open(newline="") as src:
    rows = list(csv.DictReader(src))
    if len(rows) != 32:
        raise SystemExit("Incomplete SPI coverage table")
    print("Mode  TX    RX    Edges  Samples  Half-period range (clocks)  Halt PC")
    for r in rows[:4]:
        print(f"  {r['mode']}   0x{r['tx_hex']}  0x{r['rx_hex']}    {r['edges']}       {r['samples']}"
              f"             {r['min_half']}..{r['max_half']}                   {r['halt_pc']}")
print(f"Lab 4 PASS | {len(cases)} RTL tests | test/output/spi_modes.csv | test/output/spi_trace.csv")
PY
