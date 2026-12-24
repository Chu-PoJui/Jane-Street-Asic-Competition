# SPDX-License-Identifier: Apache-2.0
"""Run Exp 10B/C/D in fresh workspaces. See docs/exp10.md for scope."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import gzip
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from audit10 import FULL, REPLAY, GATES, need, summarize
from run_exp8 import FROZEN, BASE_DIGEST

ROOT = Path(__file__).resolve().parents[1]
SHARED = (*FROZEN, "test/Makefile", "test/tb.v", "test/i2c_bus.py", "test/test.py",
          "test/test_bridge.py", "programs/uart_spi_bridge.tasm", "tools/i2c24.py",
          "tools/run_exp8.py", "tools/imem128.py", "tools/fifo_host.py")
NEW = ("tools/exp10_view.py","tools/exp10_view.html","tools/run_exp10.py","tools/audit10.py","tools/vote10.py","tools/schedule10.py",
       "programs/uart_spi_auto10.tasm","test/test_lab10.py","test/autobaud_test.py","test/speed10.py")
PDK="ihp-sg13cmos5l"
NETLIST="test/gate_level_netlist.v"


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def frozen(base):
    return sha256(b"".join(f.encode()+b"\0"+(base/f).read_bytes().replace(b"\r\n",b"\n")+b"\0"
                           for f in FROZEN)).hexdigest()


def prerequisites(gates,root):
    for tool in ("make","vvp","iverilog","cocotb-config"):
        need(shutil.which(tool), "Missing "+tool+". Activate your test virtual environment.")
    meta={}
    for tool,opt in [("iverilog","-V"),("vvp","-V"),("cocotb-config","--version")]:
        v=subprocess.run([tool,opt],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
        meta[tool]=v.stdout.splitlines()[0]
    if gates:
        paths=[ROOT/NETLIST]
        lib=root/PDK/"libs.ref"
        for n in ("sg13cmos5l_io","sg13cmos5l_udp","sg13cmos5l_stdcell"):
            paths.append(lib/n.replace("_udp","_stdcell")/"verilog"/(n+".v"))
        for path in paths:
            need(path.is_file(), "Supply the functional netlist and IHP models. Missing "+str(path))
        meta["gate_inputs"]={f.name:digest(f) for f in paths}
        if any("version 12." in meta[t] for t in ("iverilog","vvp")):
            print("Warning: these IHP models showed X values with Icarus 12. The reference uses 13.",flush=True)
    return meta


def simulate(key,out,pdk,waves):
    label,kind=key.split("-")
    gates=kind=="gl"
    dest=out/key
    dest.mkdir()
    print("Running",key,flush=True)
    with tempfile.TemporaryDirectory(prefix="pinseq10_") as tmp:
        work=Path(tmp)
        for f in SHARED+NEW+((NETLIST,) if gates else ()):
            (work/f).parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(ROOT/f,work/f)
        cwd=work/"test"
        env=dict(os.environ,PWD=str(cwd),PINSEQ10=label,LAB10_SIZE="full" if kind=="full" else "replay",
                 PDK_ROOT=str(pdk),PDK=PDK)
        for k in ("COCOTB_TEST_FILTER","COCOTB_TESTCASE","COCOTB_RESULTS_FILE","TESTCASE","MODULE",
                  "COCOTB_TEST_MODULES","PYTHONOPTIMIZE","SIM_BUILD","VERILOG_SOURCES","MAKEFLAGS"):
            env.pop(k,None)
        cmd=["make","-B","SIM=icarus","GATES="+("yes" if gates else "no"),
             "COCOTB_TEST_MODULES="+("speed10" if label=="S" else "test_lab10"),
             "FST="+("-fst" if waves else "-none")]
        log=dest/"run.log"
        with log.open("w") as f:
            result=subprocess.run(cmd,cwd=cwd,env=env,stdout=f,stderr=subprocess.STDOUT)
        for name in ("results.xml","tb.fst"):
            if (cwd/name).exists():
                shutil.copyfile(cwd/name,dest/name)
        need(result.returncode==0 and (dest/"results.xml").is_file(),f"{key} failed. Inspect {log}")
        need(not waves or (dest/"tb.fst").is_file(),f"{key} waveform missing")
        for path in (cwd/"out10").iterdir():
            if path.name=="pins.bin":
                (dest/"pins.bin.gz").write_bytes(gzip.compress(path.read_bytes(),compresslevel=5,mtime=0))
            else:
                shutil.copyfile(path,dest/path.name)
    print("Simulated",key,flush=True)


def run(args,out):
    status=out/"status.txt"
    status.write_text("INCOMPLETE\n")
    need(frozen(ROOT)==BASE_DIGEST, "Hardware or base tools changed since the frozen Exp 7 baseline.")
    full=args.rtl or args.all
    replay=args.quick or args.replay or args.all
    gl=args.replay or args.all
    pdk=Path(os.environ.get("PDK_ROOT",".")).resolve()
    manifest=dict(python=sys.version.split()[0],clock_ps=16666,sdf=False,
                  sha256={n:digest(ROOT/n) for n in SHARED+NEW})
    if gl:
        need(os.environ.get("PDK_ROOT"),"Set PDK_ROOT to the parent of ihp-sg13cmos5l or use the ZIP.")
    if full or replay:
        manifest.update(prerequisites(gl,pdk))
    (out/"manifest.json").write_text(json.dumps(manifest,indent=2)+"\n")
    tasks=(FULL if full else [])+(REPLAY if replay else [])+(GATES if gl else [])
    if tasks:
        with ThreadPoolExecutor(max_workers=args.jobs) as pool:
            list(pool.map(lambda k: simulate(k,out,pdk,args.waves),tasks))
    lines=summarize(out,full,replay,gl)
    if args.all:
        from exp10_view import render
        render(out,out/"report.html")
    need(all(digest(ROOT/n)==v for n,v in manifest["sha256"].items()),"Source changed during simulation")
    msg=("Exp 10 "+("FULL RTL + TARGETED GL" if args.all else "TARGETED RTL + GL" if gl
        else "FULL RTL" if full else "SHORT RTL" if replay else "STATIC")+" PASS")
    status.write_text("\n".join([msg,*lines])+"\n")
    print(*lines,msg,out,sep="\n")


def main():
    p=argparse.ArgumentParser(description=__doc__)
    mode=p.add_mutually_exclusive_group(required=True)
    for name,helptext in (("static","compile and audit cycle contracts"),
                          ("quick","short RTL simulation only"),
                          ("rtl","full RTL sweep, speed and drift probes"),
                          ("replay","short RTL and matched functional gates"),
                          ("all","full RTL plus the targeted RTL and gate replay")):
        mode.add_argument("--"+name,action="store_true",help=helptext)
    p.add_argument("--out",type=Path,help="new output directory")
    p.add_argument("--jobs",type=int,choices=range(1,10),default=3)
    p.add_argument("--waves",action="store_true",help="keep FSTs, may be large")
    args=p.parse_args()
    if args.static and args.waves:
        p.error("--waves requires simulation")
    if args.out:
        out=args.out.resolve()
        if out.exists():
            p.error("Use a new --out directory")
        out.mkdir(parents=True)
    else:
        base=ROOT/"test/sim_build"
        base.mkdir(exist_ok=True)
        out=Path(tempfile.mkdtemp(prefix="exp10_",dir=base))
    print("Results",out,flush=True)
    run(args,out)


if __name__=="__main__":
    try:
        main()
    except (ValueError,OSError) as exc:
        sys.exit("FAIL  "+str(exc))
