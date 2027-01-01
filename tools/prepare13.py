#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Extract exact v1.0.0 gate inputs and verify pinned PDK model hashes."""
import argparse
import json
import shutil
import subprocess
import zipfile
from pathlib import Path
from run_exp13 import BASE_SHA, PDK_SHA, GATE_FILES, sha, check

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--submission",required=True,type=Path,help="v1.0.0 tt_submission.zip")
    p.add_argument("--out",required=True,type=Path)
    p.add_argument("--models",type=Path,help="directory containing the three pinned PDK Verilog models")
    a=p.parse_args()
    a.out.mkdir(parents=True,exist_ok=False)
    with zipfile.ZipFile(a.submission) as z:
        metadata=json.loads(z.read("tt_submission/commit_id.json"))
        check(metadata["commit"]==BASE_SHA,"submission SHA is not v1.0.0")
        (a.out/"commit_id.json").write_text(json.dumps(metadata,indent=2)+"\n")
        (a.out/"gate_level_netlist.v").write_bytes(z.read("tt_submission/tt_um_pj_pinseq24.v"))
    check(sha(a.out/"gate_level_netlist.v")==GATE_FILES["gate_level_netlist.v"],"gate netlist mismatch")
    for name in GATE_FILES:
        if name=="gate_level_netlist.v": continue
        dst=a.out/name
        if a.models:
            shutil.copyfile(a.models/name,dst)
        else:
            kind="io" if name.endswith("_io.v") else "stdcell"
            url=(f"https://raw.githubusercontent.com/IHP-GmbH/IHP-Open-PDK/{PDK_SHA}/"
                 f"ihp-sg13cmos5l/libs.ref/sg13cmos5l_{kind}/verilog/{name}")
            subprocess.run(["curl","-fsSL","--retry","3","--connect-timeout","20","--max-time","180",
                            url,"-o",str(dst)],check=True)
        check(sha(dst)==GATE_FILES[name],"PDK model mismatch: "+name)
    print("Pinned v1.0.0 netlist and PDK models verified.")
if __name__=="__main__":
    main()
