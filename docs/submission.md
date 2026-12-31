# Release and submission preparation

This checklist prepares a traceable competition release. The competition form is completed separately after the release is verified. See the [Jane Street announcement](https://blog.janestreet.com/protocol-emulator-asic-competition/) and the current submission form for official requirements.

## Reviewing an existing candidate

The steps below document the original preparation from b497bc56. If the documentation is already present, skip the patch and branch creation instructions. Start with the [reviewed build](reviewed-build.md) and check the Actions runs against the exact revision under consideration. Review any further changes against ac902572. A commit SHA is sufficient for identifying the version. Branch promotion and tagging are optional.

## 1. Freeze the demonstrated hardware

The established passing commit before documentation preparation is `b497bc56e10a69623372e6d60099db2ba86f58f8` on experiment/12-power. Use that snapshot as the starting point. The documentation update adds a host utility and its independent simulation test, and extends the Exp 12 push trigger to README/docs changes. The RTL, programs, ISA tools, physical constraints, Tiny Tapeout metadata and gds.yaml must remain unchanged.

From a clean clone/checkout, inspect the branch and commit:

```bash
git status --short
git switch experiment/12-power
git pull --ff-only
git rev-parse HEAD
git switch -c submission/pinseq24
```

If applying the documentation patch externally, first confirm that the base SHA is the established commit. Run git apply --check, then git apply --index with the downloaded patch. Inspect the staged diff before committing. Avoid staging old patch files, private logs or virtual environments. If the repository has already incorporated the update, do not apply it twice.

Before pushing the documentation candidate, run:

```bash
git diff --cached --check
git diff --cached --stat
git diff --cached --exit-code b497bc56 -- src info.yaml programs tools formal test/Makefile .github/workflows/gds.yaml
source test/.venv/bin/activate
python3 test/check_host_loader.py
python3 test/check_imem128.py
python3 test/check_i2c_images.py
python3 test/exp12_checks.py
(cd test && make -B && python3 -m cocotb_tools.check_results results.xml)
```

The commit token below requests the fresh Exp 12 power job in addition to its RTL job; the GDS workflow runs independently on push.

```bash
git commit -m "Prepare PinSeq24 competition documentation and release [power12]"
git push -u origin submission/pinseq24
git rev-parse HEAD
```

Record that full SHA. If any subsequent edit changes it, record the new SHA and run the final checks for that commit again.

## 2. Verify the exact candidate

| Required record | Acceptance |
| --- | --- |
| RTL regression | Matching candidate, all tests pass; host-loader job also passes |
| GDS build | Successful, artifact generated; no hidden overall failure in a skipped dependent job |
| Electrical and timing report | SS/TT/FF setup and hold violation counts and TNS zero; fanout/slew/cap zero; positive worst slacks at 16.666 ns |
| Functional gate regression | Successful on that GDS netlist; no SDF claim |
| Hosted ttihp27a precheck | All checks pass on the matching submission artifact |
| Exp 12 RTL and power | Both jobs succeed; fresh replay uses pinned original physical inputs, not automatically today's GDS; use the separate Exp 12 run as the lab evidence |
| Other experiment evidence | Historical exact runs, proof logs and reference results linked; reproduce selected tests if needed |
| License | Repository license and documentation coverage checked; third-party license notices retained |

The experimental summary in GDS is important even when the GitHub workflow is green: its checker is configured continue-on-error. Confirm the summary explicitly says Timing PASS, Slew PASS, Capacitance PASS, Fanout PASS. Compare reported metrics against [the baseline](physical-design.md); if implementation changes from tool drift, investigate before tagging.

## 3. Archive artifacts before expiry

Download from the selected run's Actions page, or use GitHub CLI after authentication. Replace the example variable with the fresh candidate's run ID, not a historical ID. Keep artifacts outside the source tree.

```bash
RUN_ID=REPLACE_WITH_PASSING_GDS_RUN_ID
EXP12_RUN_ID=REPLACE_WITH_PASSING_EXP12_RUN_ID
SHA=$(git rev-parse HEAD)
ARCHIVE="$HOME/pinseq24-release-$SHA"
mkdir -p "$ARCHIVE"
gh run view "$RUN_ID" --json headSha,conclusion,url,jobs > "$ARCHIVE/gds-run.json"
gh run view "$EXP12_RUN_ID" --json headSha,conclusion,url,jobs > "$ARCHIVE/exp12-run.json"
gh run download "$RUN_ID" -D "$ARCHIVE/gds-artifacts"
gh run download "$EXP12_RUN_ID" -D "$ARCHIVE/exp12-artifacts"
git archive --format=tar.gz --output="$ARCHIVE/source.tar.gz" "$SHA"
(cd "$ARCHIVE" && find . -type f ! -name SHA256SUMS -print0 | sort -z | xargs -0 sha256sum > SHA256SUMS)
```

Retain the GDS/submission artifact (including routed views), GDS logs/metrics and resolved constraints, precheck and GL reports, fresh Exp 12 output, and source archive. The separately pinned Exp 11 artifacts used as power inputs must also remain available locally; see [Exp 12 reproduction](exp12.md). Do not put full PDK copies or simulator binaries in the project Git history. Preserve license notices for any separately archived tool/PDK materials.

## 4. Publish the verified snapshot

Only after CI passes, consider fast-forwarding the default branch to the verified release so repository visitors see the documentation. Review the branch graph first; if main has diverged, resolve explicitly and verify the resulting new commit. A fast-forward preserves the already tested commit.

```bash
# Optional, after reviewing the branch graph and confirming acceptance.
git switch main
git pull --ff-only
git merge --ff-only submission/pinseq24
git push origin main
```

Confirm the default-branch run if using its URL in the final form. A tag is attached to the exact verified commit, not merely the most recent branch tip. For example, after confirming the full SHA and final results, choose a new release tag that does not already exist.

```bash
git tag -a v1.0.0 -m "PinSeq24 competition release" VERIFIED_FULL_SHA
git push origin v1.0.0
git rev-list -n 1 v1.0.0
```

Replace VERIFIED_FULL_SHA with the actual passing SHA. Do not move a published release tag to a different commit. Keep the old 64-word and earlier experiments intact.

## 5. Form evidence map (for later)

The submission form has its own word limits; the repository documentation provides the underlying evidence. No form answers are finalized by this checklist.

| Form area | Source to cite |
| --- | --- |
| Project name, overview, uniqueness | [README](../README.md), [architecture](architecture.md) |
| Demonstrated protocols and chip versus host | [README protocol table](../README.md#protocol-demonstrations), [new protocol workflow](bringup.md), [Exp 8](exp8.md) |
| Two or three strongest capabilities | [Responder](responder.md), [timing-aware assembler](timing24.md), [integration stress](exp11.md), [formal verification](formal7.md) |
| Verification methodology, limitations, AI | [Verification](verification.md), [experiment index and results](experiments.md) |
| ISA and documentation | [ISA](isa.md), [host transactions](bringup.md) |
| Physical flow, licenses and constraints | [Physical design](physical-design.md), [LICENSE](../LICENSE), [Tiny Tapeout metadata](../info.yaml) |
| Exact submitted SHA and passing GDS run | Record only after the final candidate passes |

Personal details, team name, shipping country, permission to feature the work, and agreement to the current Tiny Tapeout terms are the entrant's decisions. Leave those to the actual submission. The hardware has not been fabricated yet, and the proposed board adapter is not a demonstrated physical-board result.
