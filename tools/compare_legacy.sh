#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Compare legacy pin traces for the exact historical commit and both current builds.
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
cd "$root"
for command_name in git tar iverilog cocotb-config fst2vcd; do command -v "$command_name" >/dev/null; done
base=6194070f6879066c8e9aca7bf35360ade4eb3a60
out="$(mktemp -d)"
trap 'rm -rf -- "$out"' EXIT
mkdir -p "$out/ref"
git archive "$base" src programs tools test | tar -xf - -C "$out/ref"
for key in ref flat banked; do
    if [[ $key != ref ]]; then
        mkdir -p "$out/$key/test"
        cp -R src tools programs "$out/$key/"
        cp test/{Makefile,tb.v,*.py} "$out/$key/test/"
        python3 "$out/$key/tools/select_imem.py" "$key"
    fi
    (
        cd "$out/$key/test"
        make -B COCOTB_TEST_MODULES=test
        python3 -m cocotb_tools.check_results results.xml
        python3 - <<'PY'
from xml.etree import ElementTree as ET
cases = ET.parse('results.xml').findall('.//testcase')
assert len(cases) == 20 and all(t.find('skipped') is None for t in cases)
PY
    )
    if [[ $key != ref ]]; then
        python3 tools/compare_pads.py "$out/ref/test/tb.fst" "$out/$key/test/tb.fst"
    fi
done
