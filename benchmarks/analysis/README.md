# Phase 6 drawing quantity analysis

Use the benchmark Python environment and the Phase 5 DXFs, quote workbooks and dev report JSON files. Start only the PostgreSQL service of the isolated `mande_e2e` Compose project containing the Phase 5 benchmark drawings. The active application commit must match the benchmark snapshot.

```powershell
python -m benchmarks.analysis.extract --summary benchmarks/reports/summary_20261216T071407586084Z.json
python -m benchmarks.analysis.run
```

The extractor defaults to Compose project `mande_phase4b_e2e_20261216`. Use `--compose-project` for another copy of the isolated stack. It checks the database identity, drawing hashes, sheet settings and saved BOQ rows. The transaction is read-only. The switch trace replays the production CAD parser locally. The other probes inspect the DXF with the saved sheet boundaries and do not write to the database.

The report command can run after PostgreSQL is stopped. It verifies each quote workbook against the Phase 5 hash and reads the evidence JSON. Reports are local and ignored by Git.

- `phase6_root_causes_<timestamp>.md` records the high-value quote review, source evidence, ranked follow-up and limitations. The JSON companion includes all reviewed rows and decoded schedules.
- `phase6-evidence.json` contains the sheet, route, block, label and table observations. `phase6-switch-placements.csv` links each repeated candidate to its retained handle. `phase6-table-quantities.csv` lists the decoded quantity cells.

The case-specific workshop assignment, symbol aliases and manually reviewed table-cell handles reproduce the Phase 5 evidence. The reported tolerances and overlap measurements do not alter the application or establish that coincident traces represent a single billable route.
