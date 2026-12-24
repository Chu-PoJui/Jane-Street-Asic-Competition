#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Optional Yosys cell mapping and functional simulation. No routing or SDF.
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
: "${PDK_ROOT:?Set PDK_ROOT to the directory containing ihp-sg13cmos5l}"
export PDK_ROOT="$(cd "$PDK_ROOT" && pwd)"
export PDK=ihp-sg13cmos5l
lib="$PDK_ROOT/$PDK/libs.ref/sg13cmos5l_stdcell/lib/sg13cmos5l_stdcell_typ_1p20V_25C.lib"
if [[ ! -r "$lib" ]]; then
    echo "Missing Liberty file $lib" >&2
    exit 1
fi
solver="${YOSYS:-yowasp-yosys}"
command -v "$solver" >/dev/null
work="$(mktemp -d)"
trap 'rm -rf -- "$work"' EXIT
mkdir -p "$work/test"
cp -R "$root/src" "$root/tools" "$root/programs" "$work/"
cp "$root/test/"{Makefile,tb.v,test.py,i2c_bus.py,test_imem128.py,test_spi_modes.py,test_responder.py,check_timing24.py,test_timing24.py,test_ws2812.py,test_onewire.py,test_jtag.py,test_custom.py,test_bridge.py} "$work/test/"
cp "$lib" "$work/test_ihp.lib"
cd "$work"
cat > mapped.ys <<'YOSYS'
read_liberty -lib -ignore_miss_func test_ihp.lib
read_verilog -sv -Isrc src/tt_um_pj_pinseq24.v src/pinseq_host.sv src/pinseq_fifo8.sv src/pinseq24.sv
hierarchy -check -top tt_um_pj_pinseq24
synth -top tt_um_pj_pinseq24 -flatten -noabc
dfflibmap -liberty test_ihp.lib
abc -liberty test_ihp.lib
clean
check -assert
tee -o mapped-stats.json stat -json -liberty test_ihp.lib
write_verilog -noattr -noexpr -nodec test/gate_level_netlist.v
YOSYS
"$solver" -s mapped.ys
python3 - <<'PYTHON'
import json
from pathlib import Path
top = json.loads(Path("mapped-stats.json").read_text())["modules"][r"\tt_um_pj_pinseq24"]
cells = top["num_cells_by_type"]
count = sum(n for k, n in cells.items() if k.startswith("sg13cmos5l_"))
dffs = sum(n for k, n in cells.items() if k.startswith("sg13cmos5l_df"))
print(f"Pre-layout TT mapping: {count} standard cells, {dffs} DFFs, {top['area']:.3f} um^2")
PYTHON
cd test
make -B GATES=yes
python3 -m cocotb_tools.check_results results.xml
