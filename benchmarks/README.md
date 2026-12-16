# MandE accuracy benchmark

Run from the repository root in the project Python environment. Dependencies are in [requirements.txt](requirements.txt).

```powershell
python -m benchmarks.run --case bn_nuoc
python -m benchmarks.run --all
python -m benchmarks.run --all --mode assisted
python -m benchmarks.run --split heldout
python -m benchmarks.run --case synthetic
python -m unittest benchmarks.test_benchmark
```

Start the isolated `mande_e2e` Compose stack from the Phase 4B/4C rehearsal before a live run. The default Compose project is `mande_phase4b_e2e_20261216` and its backend port is `18000` on loopback. Use `--compose-project` and `--port` for another isolated setup. Restart the isolated API and workers after changing application code. The runner checks the Compose service labels, loopback port, database name on each service, and mounted backend Python sources against the Git checkout before it uploads drawings. The primary database cannot be the benchmark destination.

On the current Windows workspace, start the already-created containers with their two isolated Compose files.

```powershell
$isolated = Join-Path $env:TEMP 'mande_phase4b_e2e_20261216'
docker compose -p mande_phase4b_e2e_20261216 --env-file (Join-Path $isolated 'runtime.env') -f (Join-Path $isolated 'copy.yml') -f (Join-Path $isolated 'stack.yml') start postgres redis minio backend celery_cad_worker celery_ai_worker
```

Each run creates fresh named test projects, uploads the original case inputs through HTTP, waits for `CALCULATED`, applies the case's explicit CAD unit when set, and fetches sheets, BOQ and warnings. It keeps the test projects for inspection. The report captures runtime timings, drawing IDs, input SHA-256 hashes, the application commit and the checkout HEAD. Runtime images, external mapping credentials, and workbook versions can affect results. Keep those fixed for a comparison.

## Cases

- `bn_nuoc`, `bn_dien`, and `bg_cn1_2f` are **dev** cases because Phase 4A already examined their drawings and references. They use the same local DXF conversions as that experiment. The original quote workbooks and CAD files remain outside version control.
- BN NUOC is **scope-uncertain**. The quote header names Villa Vườn Đào and the drawing names Toàn Cầu Plaza.
- The Vin set is excluded. The held-out template has no inputs or anchors. When the new project arrives, populate it, remove `template: true`, and commit the manifest before running it.
- The synthetic case is reported separately. It generates a tiny DXF and XLSX, runs the actual pipeline, and checks counts, length, a missing anchor, a BOQ extra, and coverage by lines and value.

A manifest declares drawing IDs and paths, mode and pricing date, CAD unit confirmation, quote sheet names, and one-based Excel mappings for description, unit, quantity, pre-tax unit price, extended amount, and line number. STATE cases also provide the province code. `scope_header` optionally records a workbook heading. Quote text is compared after Unicode normalization and whitespace cleanup. Quantities are read from the workbook. The manifest deliberately has no typed `expected_quantity` field.

An anchor can refer to additional quote rows with the same unit family. The result compares one grouped quantity and counts each referenced quote line at most once. CAD selectors accept exact block names and multipliers, an exact layer, the CAD quantity unit, drawing IDs, and sheet label, floor, discipline, or caption filters. Caption expressions run against lowercased, accent-folded text. Count aliases such as `cái` and `bộ` share the count dimension. Metres remain separate. Grouped BG anchors compare horizontal routes by the workshop assignments proposed in Phase 4A. They make no diameter claim.

Sheet-filtered anchors use the pipeline's per-sheet measured quantities and its existing deduplication attribution. They do not reassign suppressed fixtures to another sheet. Unfiltered rows use the BOQ total unless `measure: horizontal` is set. The scorer rejects overlapping system contributions across anchors. Count anchors use zero tolerance. The configured 2% length tolerance is a reporting convention, and it never changes the pipeline.

## Coverage and money

The selected quote ranges contribute a line when they have a description, a unit, a readable quantity, and either a numeric line number or a readable pre-tax price or line amount. Unpriced detail components with no billable line number or amount stay outside the denominator to avoid counting them again under their parent assembly. Price blanks are flagged and omitted from the value denominator. A billable row with no readable quantity is listed separately. Excel formulas use the workbook's stored values.

Coverage has three disjoint buckets.

- **Matched** means an anchor produced a matching system row or measured sheet contribution. The quantity can still be outside tolerance.
- **Not derivable** means an unanchored line matched a text rule. This is a guess.
- **Unmatched** includes missing anchors and other billable lines without matched evidence.

Quote value uses the reference quantity times its pre-tax unit price. A grouped anchor uses its pooled quote rate to value quantity error, so it cannot establish differences in diameter, model, or supplier price. A missing anchor has a blank system quantity and its error is computed against zero. VAT, market-price estimates, and prices of unmatched system rows are outside the comparison.

The rules are ordered and deliberately narrow. They look for explicit labour, testing and commissioning, transport and lifting, broadly described accessories or consumables, and documentation or service costs. A specific pipe fitting or equipment line is not excluded simply because it is a fitting or assembly. The report lists the exact expressions and every guessed exclusion. [Rule definitions](quote.py)

## Held-out integrity and artifacts

The runner requires the live application checkout to be clean and checks a held-out manifest against its committed bytes. It stores the first application commit in `benchmarks/.state/heldout.sqlite3` before the first upload. Keep this ledger with the benchmark workspace when moving or archiving it. The first commit stays fixed across retries. A different application commit requires `--allow-rerun`, and that report is headed **RERUN AFTER CODE CHANGE**. A docs-only or benchmark-only commit does not change the application hash.

Artifacts are written to the ignored `benchmarks/reports/` directory. Each case has a timestamped JSON and Markdown report with anchors, coverage, extras, sheet contributions, warnings and review counts. The summary keeps **Dev**, **HELD-OUT**, and **Self-test** separate. Detailed reports include local quote information, so share them through the same channels as the source workbooks.

## Assisted mode and diagnostics

Run `--mode auto` and `--mode assisted` separately. Assisted mode takes a fresh isolated copy of each eligible dev case and executes its declared `assisted.yaml` actions through the project and BOQ APIs. An action needs a reason. Block classifications run first and share one recount, route choices follow, and schedule links run last. Route actions specify the exact layer and `use_merged`. Schedule actions specify the case drawing ID, exact BOQ layer, optional block, sheet label, numeric cell handle and `use_schedule`. All selectors must resolve unambiguously. The case may record a reason for taking no action. Assisted mode skips held-out and synthetic cases.

Assisted reports identify the input manifest hash, each decision and the rows still flagged for review. The immediate pre-action snapshot provides the denominator for each project's gain. Compare it with the standalone automatic run for reproducibility. Prices are used only for scoring. An accurate anchor is exact or within its existing tolerance. The estimated absolute anchor error can improve while the accurate-value share stays flat. Per-decision results divide the total deltas by the declared decision count. [Phase 8 diagnosis](analysis/phase8.py)

The timing harness in `benchmarks/perf/` launches benchmark-only timing wrappers around the existing API and worker entry points. Generate a Compose override with `python -m benchmarks.perf.compose`, apply it only to the isolated API and workers, and run `python -m benchmarks.perf.run` with the case inputs and explicit backend source directory. The harness verifies the mounted code and `mande_e2e` before uploading. Report client wall time separately from nested server phases. A historical application can be archived locally for the comparison. Restore the default application services after the timing runs.
