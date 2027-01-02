# Release procedure · PinSeq24

[Competition write-up](competition.md) · [Reviewed main build](reviewed-build.md) · [Jane Street FAQ](https://blog.janestreet.com/protocol-emulator-asic-competition/) · [Tiny Tapeout competition](https://tinytapeout.com/competitions/jane-street-tt-protocol-emulator/)

The proposed tag is **v1.1.0**. Keep [v1.0.0](https://github.com/Chu-PoJui/Jane-Street-Asic-Competition/releases/tag/v1.0.0) and its assets available. Experiments 13–19 fetch that exact submission for reproducible gate comparisons.

## 1. Freeze the candidate

The reference commit after merging Experiments 13–19 is `a8981388b9e4868ab37a9b47f161b09e50182f3c`. For this documentation update, the expected changes are README, docs and `tools/check_release.py`. The following commands check the staged candidate. Keep generated files, patches and downloaded ZIPs outside the index.

```bash
git status --short
git diff --cached --stat
git diff --cached --check
git diff --cached --exit-code a8981388b9e4868ab37a9b47f161b09e50182f3c -- src info.yaml programs host formal test .github
python3 test/check_host_loader.py
python3 test/exp17_checks.py
(cd test && make -B && python3 -m cocotb_tools.check_results results.xml)
```

Use the [test environment](../test/README.md). Include `[power12]` in the pushed head commit message for a fresh power campaign. Capture `git rev-parse HEAD` after committing. If another commit lands, identify the candidate by the recorded full SHA.

## 2. Review that SHA on GitHub Actions

| Check | Expected result for this project |
| --- | --- |
| test, formal, docs | 50/50 RTL tests, successful formal job and generated datasheet |
| gds | Successful hardening, 50/50 functional gate tests, 10/10 hosted ttihp27a prechecks |
| GDS job summary | Timing PASS, Slew PASS, Capacitance PASS, Fanout PASS. The comparison step allows errors, so inspect its verdicts. |
| PinSeq24 Exp 12 | Both `rtl` and `power` successful for a fresh energy rerun. A green workflow can contain a skipped job. |
| Additional lab evidence | See [main build](reviewed-build.md). Documentation changes alone can skip path-filtered workflows. Use Run workflow on the same revision for a new campaign if needed. |

A manual Exp 12 dispatch on main also enables power. Check that main still points to the chosen SHA. The energy experiment intentionally uses fixed [Exp 11 physical inputs](exp12.md). It does not estimate power on a replacement GDS. The lab runs and power rerun are project checks. The competition form separately asks for a passing Tiny Tapeout flow and hosted precheck on the exact submitted GDS.

## 3. Verify the four original ZIPs

From the successful **main GDS run**, download `tt_submission.zip`, `gatelevel_test_results.zip`, `precheck_reports.zip` and `gds_render.zip` into one new directory. Keep the original compressed files and names. Use the numeric run IDs following `/actions/runs/` in the two URLs. In Bash, from the candidate checkout, run

```bash
SHA=$(git rev-parse HEAD)
ASSETS="$HOME/pinseq24-$SHA"
mkdir -p "$ASSETS"
echo "$ASSETS"
read -rp "GDS run ID > " GDS
read -rp "Exp 12 run ID > " POWER
```

Place the four ZIPs in the printed directory. Alternatively, with authenticated GitHub CLI, download the original bytes directly into an empty directory.

```bash
(
  set -euo pipefail
  set -C
  repo=Chu-PoJui/Jane-Street-Asic-Competition
  for name in tt_submission gatelevel_test_results precheck_reports gds_render; do
    id=$(gh api "repos/$repo/actions/runs/$GDS/artifacts" --jq ".artifacts[] | select(.name==\"$name\") | .id")
    [[ "$id" =~ ^[0-9]+$ ]]
    gh api "repos/$repo/actions/artifacts/$id/zip" > "$ASSETS/$name.zip"
  done
)
```

Verify the downloads with Python 3.10+ and public GitHub API access.

```bash
python3 tools/check_release.py --sha "$SHA" --run "$GDS" --assets "$ASSETS" --power-run "$POWER"
(cd "$ASSETS" && sha256sum -c SHA256SUMS)
```

The [checker](../tools/check_release.py) reads public workflow metadata, checks job conclusions, matches all four archive digests, inspects commit_id.json, validates both test XML files and checks the three-corner metrics, top, period and PDK. Its only write is a local `SHA256SUMS` after success. Record the printed GDS and netlist hashes. Omitting `--power-run` checks only GDS assets and explicitly excludes Exp 12. A failure, missing result or unexpected test count requires review. Keep the exact archive intact.

Retain GDS_logs, the candidate source, full run links, Exp 12 output and any pinned inputs separately before artifact expiry. With GDS_logs extracted, `python3 tools/imem_report.py /path/to/runs/wokwi` reruns the detailed comparison. Inspect the [flow settings](physical-design.md) if the results differ from the reference.

## 4. Tag and release only after review

Confirm the candidate SHA against both links, preserve the same revision for the form, and make sure the proposed tag is unused. These commands are a separate publication step. Run them only after deciding to publish.

```bash
git show -s --format='%H %s' "$SHA"
git ls-remote --tags origin refs/tags/v1.1.0
```

If the remote tag listing is empty and the revision is approved, create an annotated tag on that explicit SHA.

```bash
git tag -a v1.1.0 "$SHA" -m "PinSeq24 v1.1.0 — programmable capture, response and recovery"
git push origin refs/tags/v1.1.0
git rev-list -n 1 v1.1.0
```

Select the existing tag in GitHub Releases. Attach the four verified ZIPs and `SHA256SUMS`. Include the full SHA, main GDS URL, precheck and gate counts, actual timing margins and any fresh power link in the release body. A tag push can start additional workflows. Keep the selected run and attached bytes together. Avoid a new commit just to embed the candidate's own SHA.

## Evidence for the form

| Question | Reference |
| --- | --- |
| What changes after fabrication? | [Competition write-up](competition.md) and [editable demo](../README.md#add-a-new-protocol-without-touching-rtl) |
| Demonstrated protocols and host responsibilities | [Roles](../README.md#protocol-demonstrations), [host transactions](bringup.md) |
| Capabilities, evidence and untested cases | [Stress](exp11.md), [learned response](exp15.md), [retry and visible effects](exp17.md) |
| Reproduction and AI assistance | [Verification](verification.md), [formal assumptions](formal7.md), [test guide](../test/README.md) |
| Architecture, instructions and bitstream | [Architecture](architecture.md), [ISA](isa.md), [assembler](../tools/asm24.py) |
| Timing, flow changes and licenses | [Physical design](physical-design.md), [configuration](../src/config.json), [Apache 2.0](../LICENSE) |
| Actual SHA, asset identity and hosted run | Use the final release record and its matching Actions URL |

Complete the competition form separately. The entrant supplies contact information, permissions and acceptance of the applicable terms.
