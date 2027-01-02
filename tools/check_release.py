#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Verify original PinSeq24 Actions ZIPs against a main commit. Read-only on GitHub."""
import argparse
import csv
import hashlib
import io
import json
import math
from pathlib import Path
import re
import urllib.request
import xml.etree.ElementTree as ET
import zipfile

REPO = "Chu-PoJui/Jane-Street-Asic-Competition"
WEB = "https://github.com/" + REPO
API = "https://api.github.com/repos/" + REPO + "/actions/runs/"
ASSETS = ("tt_submission", "gatelevel_test_results", "precheck_reports", "gds_render")
CORNERS = {"SS": "nom_slow_1p08V_125C", "TT": "nom_typ_1p20V_25C",
           "FF": "nom_fast_1p32V_m40C"}


def require(ok, detail):
    if not ok:
        raise ValueError(detail)


def api(path):
    with urllib.request.urlopen(API + path, timeout=40) as response:
        return json.load(response)


def run_jobs(run, sha, workflow, required):
    data = api(str(run))
    require(data["id"] == run and data["head_sha"] == sha and data["head_branch"] == "main"
            and data["path"] == ".github/workflows/" + workflow + ".yaml"
            and data["conclusion"] == "success", f"Wrong revision, workflow or result in {run}")
    jobs = api(f"{run}/jobs?per_page=100")["jobs"]
    for name in required:
        found = [j for j in jobs if j["name"] == name]
        require(len(found) == 1 and found[0]["head_sha"] == sha
                and found[0]["conclusion"] == "success", f"Missing or unsuccessful {run} / {name}")


def validate_assets(folder, run, sha):
    entries = api(f"{run}/artifacts?per_page=100")["artifacts"]
    sums = []
    for name in ASSETS:
        matches = [a for a in entries if a["name"] == name]
        require(len(matches) == 1, f"Expected exactly one artifact named {name}")
        a = matches[0]
        origin = a["workflow_run"]
        require(origin["id"] == run and origin["head_sha"] == sha, f"Wrong origin for {name}")
        path = folder / (name + ".zip")
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        require(a["digest"] == "sha256:" + digest, f"GitHub digest mismatch for {path.name}")
        sums.append(f"{digest}  {path.name}")
    return sums


def junit(path, count):
    with zipfile.ZipFile(path) as z:
        tree = ET.fromstring(z.read("results.xml"))
    require(len(list(tree.iter("testcase"))) == count, f"Unexpected test count in {path.name}")
    for tag in ("skipped", "error", "failure"):
        require(tree.find(".//" + tag) is None, f"{tag} in {path.name}")


def timing(blob):
    rows = csv.reader(io.StringIO(blob.decode()))
    require(next(rows, []) == ["Metric", "Value"], "Unexpected metrics header")
    metrics = {}
    for key, value in rows:
        require(key not in metrics, "Duplicate metric " + key)
        metrics[key] = value

    def number(key):
        value = float(metrics[key])
        require(math.isfinite(value), "Invalid " + key)
        return value

    def zero(key):
        require(number(key) == 0, f"{key} = {metrics[key]}")

    for key in ("route__drc_errors", "magic__drc_error__count", "design__lvs_error__count",
                "antenna__violating__nets", "antenna__violating__pins"):
        zero(key)
    for label, corner in CORNERS.items():
        suffix = "__corner:" + corner
        slack = []
        for kind in ("setup", "hold"):
            key = "timing__" + kind
            zero(key + "_vio__count" + suffix)
            zero(key + "__tns" + suffix)
            value = number(key + "__ws" + suffix)
            require(value > 0, f"{corner} {kind} slack {value}")
            slack.append(value)
        for kind in ("fanout", "slew", "cap"):
            zero("design__max_" + kind + "_violation__count" + suffix)
        print(f"{label} setup {slack[0]:+.6f} ns, hold {slack[1]:+.6f} ns, electrical counts 0/0/0")
    print("Standard-cell area (um^2)", number("design__instance__area__stdcell"))


def check_submission(path, run, sha):
    with zipfile.ZipFile(path) as z:
        def read(name):
            return z.read("tt_submission/" + name)
        identity = json.loads(read("commit_id.json"))
        require(identity["repo"] == WEB and identity["commit"] == sha
                and identity["workflow_url"] == f"{WEB}/actions/runs/{run}", "GDS provenance mismatch")
        cfg = json.loads(read("resolved.json"))
        require(cfg["DESIGN_NAME"] == "tt_um_pj_pinseq24" and cfg["PDK"] == "ihp-sg13cmos5l"
                and float(cfg["CLOCK_PERIOD"]) == 16.666, "Unexpected top, process or period")
        timing(read("stats/metrics.csv"))
        for name in ("tt_um_pj_pinseq24.gds", "tt_um_pj_pinseq24.v"):
            data = read(name)
            require(data, "Empty " + name)
            print(hashlib.sha256(data).hexdigest(), name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sha", required=True, help="full candidate commit")
    parser.add_argument("--run", type=int, required=True, help="main GDS workflow run ID")
    parser.add_argument("--assets", type=Path, required=True, help="folder with the four intact ZIPs")
    parser.add_argument("--power-run", type=int, help="also require both Exp 12 jobs at this SHA")
    args = parser.parse_args()
    sha, run, folder = args.sha, args.run, args.assets
    require(re.fullmatch("[0-9a-f]{40}", sha), "Supply the full lowercase SHA")
    run_jobs(run, sha, "gds", ("gds", "gl_test", "precheck"))
    if args.power_run is not None:
        run_jobs(args.power_run, sha, "exp12", ("rtl", "power"))
    sums = validate_assets(folder, run, sha)
    junit(folder / "gatelevel_test_results.zip", 50)
    junit(folder / "precheck_reports.zip", 10)
    check_submission(folder / "tt_submission.zip", run, sha)
    content = "\n".join(sums) + "\n"
    output = folder / "SHA256SUMS"
    if output.exists():
        require(output.read_text() == content, "Conflicting SHA256SUMS. Use a clean folder.")
    else:
        with output.open("x") as f:
            f.write(content)
    print(f"GDS ASSETS PASS | {sha} | {WEB}/actions/runs/{run}")
    print("GL 50/50 | precheck 10/10 |", output)
    print("Exp 12 jobs verified" if args.power_run is not None else "Exp 12 excluded")
    print("Check RTL, formal, docs and the four individual GDS report verdicts separately.")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, OSError, TypeError, zipfile.BadZipFile, ET.ParseError, csv.Error) as exc:
        raise SystemExit(f"Release check failed: {exc}") from exc
