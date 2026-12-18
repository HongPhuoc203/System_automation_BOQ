# Accuracy changelog

## Phase 1 — Version control baseline

### Files changed

- `.gitignore` ignores local secrets, dependencies, caches, Docker volume data, database dumps, and generated quote workbooks.
- `.env.example` uses placeholders for PostgreSQL, MinIO, and model-provider credentials. Both database URLs use the PostgreSQL password placeholder.
- `docs/CHANGELOG_ACCURACY.md` records the baseline and verification results.

### Tests

No tests were added for version-control setup.

`backend> ..\.venv\Scripts\python.exe -m pytest`

```text
collected 21 items
====================== 21 passed, 13 warnings in 10.17s =======================
```

`frontend> node .\node_modules\typescript\bin\tsc --noEmit` emitted no diagnostics. The shell recorded `tsc --noEmit exit: 0`. The installed compiler was invoked directly because the workspace lacks a Windows `tsc.cmd` shim.

### Verification and assumptions

- Read audit sections B.2, B.5, G.3, and I.2 and checked the relevant code paths in the working tree. Several cited line numbers have shifted.
- Verified that `.env` is ignored. The credential scan covered the snapshot candidates and looked for configured provider keys and common credential formats. PostgreSQL and MinIO retain their existing local-development defaults in the application and Compose configuration.
- Treated the root quote workbooks and `exports/` as generated output. Retained the synthetic DXFs for reproducibility.
- The nine project CAD and Excel files under `docs/BG`, `docs/BN`, and `docs/Vin` remain available locally.
- This phase covers version control only. CAD guardrails and calculation fixes are pending their respective phases.

### Snapshot

no VCS, snapshot zip made by the user

Initialization left an empty repository with no commits. The `.git` directory was left for the user.

## Phase 2 — CAD guardrails

### Files changed

- `backend/app/services/cad_warnings.py` implements all seven deterministic detectors and holds their thresholds.
- `backend/app/services/cad_parser.py` collects warning evidence and returns warnings with the CAD results.
- `backend/app/services/cad_input.py` defines the shared CAD input failure handling.
- `backend/app/services/cad_confirmation.py` remeasures existing BOQ lengths with the confirmed unit and retains manual totals and unit prices.
- `backend/app/api/v1/endpoints/drawings.py` validates uploads, previews DWG/DXF, exposes warnings, and accepts unit confirmation.
- `backend/app/api/v1/endpoints/boq.py` applies existing BOQ review and approval rules and guards final Excel downloads.
- `backend/app/workers/tasks.py` persists warnings, uses confirmed units, and reuses the validated DWG conversion.
- `backend/app/db/models.py` stores drawing warnings, the selected unit, and export override events.
- `backend/app/schemas/boq.py` exposes drawing warnings, unit confirmation, and the BOQ review flag.
- `backend/alembic/versions/20261213_0004_cad_guardrails.py` adds the schema with a downgrade.
- `frontend/src/components/CadWarningsPanel.tsx` groups warnings by code and provides the unit selector.
- `frontend/src/components/DrawingSidebar.tsx` shows CAD preview warnings and input errors.
- `frontend/src/components/CadCanvasViewer.tsx` highlights the layer or block named by a warning when present in the preview geometry.
- `frontend/src/components/BoqTable.tsx` marks quantities that need review and requires unit confirmation for approval.
- `frontend/src/app/page.tsx` connects the warning panel, canvas focus, and BOQ refresh.
- `frontend/src/lib/api.ts` sends unit confirmations and prompts for a named final-export override.
- `frontend/src/lib/types.ts` defines the warning and confirmation response types.
- `backend/tests/test_cad_guardrails.py` adds 16 regression cases covering all audit scenarios, negatives, and the API and worker paths.
- `backend/tests/fixtures/bad_drawings/generate.py` generates the synthetic DXFs with ezdxf.
- `backend/tests/fixtures/bad_drawings/mixed_layers.dxf` reproduces counted wall geometry and skipped lights.
- `backend/tests/fixtures/bad_drawings/nested_blocks.dxf` reproduces omitted apartment block contents.
- `backend/tests/fixtures/bad_drawings/exploded_dashes.dxf` reproduces a route measured without its gaps.
- `backend/tests/fixtures/bad_drawings/duplicate_geometry.dxf` reproduces coincident devices and lines.
- `backend/tests/fixtures/bad_drawings/metres_declared_mm.dxf` reproduces metres declared as millimetres.
- `backend/tests/fixtures/bad_drawings/mm_declared_inches.dxf` reproduces millimetres declared as inches.
- `backend/tests/fixtures/bad_drawings/corrupted.dxf` reproduces unreadable CAD input.
- `backend/tests/fixtures/bad_drawings/architecture_only.dxf` reproduces an architectural drawing with zero BOQ output.
- `backend/tests/fixtures/bad_drawings/clean.dxf` verifies zero warnings for a clean M&E drawing.
- `docs/CHANGELOG_ACCURACY.md` records the checks, migration, and project drawing results.

### Tests and verification

The focused suite ran before the implementation and again after it. The clean fixture returned an empty warning list. The corruption tests asserted HTTP 422 in preview and upload. Actual pytest summaries:

```text
======================= 16 failed, 29 warnings in 9.91s =======================
======================= 16 passed, 31 warnings in 7.59s =======================
```

Full suite `backend> ..\.venv\Scripts\python.exe -m pytest` and TypeScript `frontend> node .\node_modules\typescript\bin\tsc --noEmit --incremental false`:

```text
====================== 37 passed, 35 warnings in 13.83s =======================
tsc --noEmit exit: 0
```

Alembic generated both directions as SQL. The migration also ran against PostgreSQL in an isolated schema inside a rolled-back transaction. Actual output:

```text
PostgreSQL upgrade: legacy defaults, warning storage and audit insert verified.
PostgreSQL downgrade: original drawing row retained and guardrail schema removed.
Verification schema rolled back.
```

### Project drawing results

All six DWGs under `docs/` were converted and checked through the local parse-preview endpoint. Each response was HTTP 200. The preview wrote no project data. Counts are warning entries per code and file.

| Drawing | Declared extent (m) | `UNITS_SUSPECT` | `EXPLODED_DASHED` | `DUPLICATE_GEOMETRY` | `UNEXPANDED_BLOCKS` | `LAYER_ZERO_OR_SUSPECT` | `DOMAIN_MISMATCH` | `EMPTY_RESULT` |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| BG · `CN1-2F New layout - A1 - Rev 12026.11.21.dwg` | 4300.1237 | 1 | 0 | 7 | 145 | 3 | 0 | 0 |
| BN · `DIEN  16.07.26.dwg` | 4109.4583 | 1 | 2 | 10 | 53 | 2 | 0 | 0 |
| BN · `NUOC 16.07.26.dwg` | 4228.0869 | 1 | 0 | 7 | 23 | 3 | 0 | 0 |
| Vin · `DCHY.TT.DD-VTK-SH1.BL14-KT-1101_MB.dwg` | 2448.1501 | 1 | 0 | 0 | 8 | 1 | 0 | 0 |
| Vin · `DCHY.TT.DD-VTK-SH1.BL14-KT-2001_MD.dwg` | 4707.9405 | 1 | 0 | 0 | 47 | 1 | 1 | 0 |
| Vin · `DCHY.TT.DD-VTK-SH1.BL14-KT-3001_MC.dwg` | 2393.3601 | 1 | 0 | 0 | 8 | 0 | 0 | 0 |

All six converted files declared millimetres (`$INSUNITS=4`) and exceeded 2,000 m across their recognised geometry. No alternative among mm, cm and m produced a plausible extent, so the warnings ask the user to check a known dimension without naming a suggested unit.

```text
Conversion and detector failures: 0
corrupted.dxf | HTTP 422 | Không đọc được tệp CAD. Kiểm tra định dạng DWG/DXF hoặc xuất lại bản vẽ rồi thử lại.
```

### Assumptions and limits

- The inch ambiguity rule flags a 100-drawing-unit grid when the declared inch extent is at least 200 m and the millimetre interpretation is 3–100 m. The standard plausible extent is 3–2,000 m. The declared scale stays in use until explicit confirmation.
- The dashed fixture has 19 visible internal gaps, for an estimated shortfall of 3.8 m. End gaps require a reference dimension. Duplicate geometry remains in the quantities. Layer-name heuristics cannot reliably identify a wall drawn as a line on an M&E layer.
- `DOMAIN_MISMATCH` detected one of the three Vin architectural drawings. The other two are misses against the audit's classification. `UNEXPANDED_BLOCKS` can flag ordinary symbols built from lines or polylines. The initial thresholds were used for the real drawings.
- All drawings require explicit unit confirmation before CAD quantities can be approved, including drawings with a plausible header. A later manual BOQ approval can clear layer or block review for that row.
- Confirmation waits for completed BOQ processing and remeasures from the stored DXF. If the layer and block aggregates no longer match, the API asks for review and re-extraction. Existing drawings receive warnings when they are parsed again or their units are confirmed.
- An export override records the supplied name, time, export type, and the outstanding drawing errors. The app has no authenticated identity to attach to the confirmation. Draft work-list downloads stay available.
- The shared database was left on its existing schema. The verified downgrade target is `20261210_0003`. Downgrading removes warning, unit confirmation, and override records. Quantities recalculated before downgrade retain the values saved at confirmation.
- Frontend verification was the TypeScript check. Phase 3 calculation changes are pending.

### Snapshot

no VCS, snapshot zip made by the user

## Phase 2.5 — Drawing extents and separate views

### Read-only diagnosis

The six user-supplied conversions in `docs/dxf` all declared millimetres (`$INSUNITS=4`). The full box uses the same recognized entity types and layer rules as Phase 2. An INSERT contributes its insertion point. The diagnostic cluster grid uses the larger 5th–95th percentile centre span divided by 48, with eight-neighbour connectivity. Candidate groups need eight entities and at least 3% of the recognized geometry. Cluster bounds use the 5th percentiles of lower edges and 95th percentiles of upper edges. This is evidence of spatial groups, and their contents still need visual review.

| Drawing | Entities | Full bounding box (mm) | Densest bounding box (mm) | Dense candidate groups |
| --- | ---: | --- | --- | ---: |
| BG CN1-2F | 15,129 | (-1,433,115.271, -386,264.347, 2,867,008.474, 363,313.443) | (388,817.131, 35,698.138, 432,529.793, 51,437.638) | 4 |
| Vin KT-1101 | 71 | (-16,000.055, -465,459.314, 2,432,150.000, 66.833) | (2,312,345.005, -414,338.960, 2,354,021.001, -257,376.001) | 1 |
| Vin KT-2001 | 707 | (-2,327,940.522, -495,128.622, 2,380,000.000, 76,428.053) | (2,315,191.950, -468,145.029, 2,330,541.950, -449,905.887) | 2 |
| Vin KT-3001 | 39 | (-13,360.115, -378,592.600, 2,380,000.000, 0.000) | (2,302,836.273, -297,713.580, 2,352,463.431, -243,261.212) | 1 |
| BN DIEN | 5,374 | (-860,421.015, -4,094,012.156, 767,927.850, 15,446.172) | (509,620.972, -1,459,001.097, 563,222.297, -1,455,656.402) | 2 |
| BN NUOC | 1,223 | (-766,899.468, -4,358,159.230, 1,003,263.900, -130,072.292) | (944,880.369, -1,654,101.043, 997,389.741, -1,634,146.357) | 5 |

Each cluster box uses the coordinate order `(min X, min Y, max X, max Y)`. Each farthest entity is ranked by the distance between its box centre and the median centre of the densest group. Added span is the extra width and height when that one entity is unioned with the dense box. These marginal spans overlap. The four full-box boundary handles identify the extrema directly.

<details><summary>BG CN1-2F · CN1-2F New layout - A1 - Rev 12026.11.21.dxf</summary>

Cluster centre (401,875.444, 45,163.116) mm. Diagnostic cell width 4,826.048 mm.

| Cluster | Entities | Bounding box (mm) | Width × height (mm) |
| ---: | ---: | --- | --- |
| 1 | 10,285 | (388,817.131, 35,698.138, 432,529.793, 51,437.638) | (43,712.661, 15,739.500) |
| 2 | 2,896 | (536,700.671, 11,878.976, 606,222.695, 39,066.412) | (69,522.024, 27,187.436) |
| 3 | 618 | (544,092.475, 241,167.913, 569,193.942, 271,539.057) | (25,101.466, 30,371.144) |
| 4 | 609 | (381,326.503, 241,669.496, 405,842.621, 268,180.360) | (24,516.118, 26,510.864) |

| Rank | Handle | Type | Layer | Block | Entity bounds (mm) | Distance (mm) | Added span (mm) |
| ---: | --- | --- | --- | --- | --- | ---: | --- |
| 1 | `3183BC` | INSERT | `A-PARTITION` | `B C 22 3o` | (2,867,008.474, -386,011.044, 2,867,008.474, -386,011.044) | 2,502,557.094 | (2,434,478.681, 421,709.183) |
| 2 | `3183FB` | INSERT | `A-PARTITION` | `B C 22 3o` | (2,867,008.474, -383,191.044, 2,867,008.474, -383,191.044) | 2,502,072.769 | (2,434,478.681, 418,889.183) |
| 3 | `3183BB` | INSERT | `A-PARTITION` | `B C 22 3o` | (2,864,188.474, -386,011.044, 2,864,188.474, -386,011.044) | 2,499,779.313 | (2,431,658.681, 421,709.183) |
| 4 | `3183FA` | INSERT | `A-PARTITION` | `B C 22 3o` | (2,864,188.474, -383,191.044, 2,864,188.474, -383,191.044) | 2,499,294.449 | (2,431,658.681, 418,889.183) |
| 5 | `318552` | INSERT | `A-PARTITION` | `B C 22 3o` | (-1,433,115.271, -386,011.044, -1,433,115.271, -386,011.044) | 1,884,967.395 | (1,821,932.402, 421,709.183) |
| 6 | `31844A` | INSERT | `qh-dat cay xanh cach ly_h` | `b tim truc cn5` | (1,293,200.821, 273,371.678, 1,293,200.821, 273,371.678) | 920,076.124 | (860,671.028, 221,934.039) |
| 7 | `31851A` | LWPOLYLINE | `A-TEXT` | — | (1,271,660.098, 11,862.161, 1,273,900.096, 12,419.280) | 871,530.489 | (841,370.303, 23,835.978) |
| 8 | `31850C` | HATCH | `A-HATCH` | — | (1,271,440.098, 7,454.161, 1,271,660.098, 8,454.161) | 870,470.281 | (839,130.305, 28,243.978) |
| 9 | `31850D` | LWPOLYLINE | `A-Tuong` | — | (1,271,440.098, 7,454.161, 1,271,660.098, 8,454.161) | 870,470.281 | (839,130.305, 28,243.978) |
| 10 | `318510` | LWPOLYLINE | `A-HATCH` | — | (1,271,440.098, 8,454.161, 1,271,660.098, 9,454.161) | 870,428.108 | (839,130.305, 27,243.978) |

| Full-box edge | Handle | Type | Layer | Block | Added span (mm) |
| --- | --- | --- | --- | --- | --- |
| min-x | `318552` | INSERT | `A-PARTITION` | `B C 22 3o` | (1,821,932.402, 421,709.183) |
| min-y | `31831E` | INSERT | `A-TRUC` | `CS2` | (89,793.212, 421,962.485) |
| max-x | `3183FB` | INSERT | `A-PARTITION` | `B C 22 3o` | (2,434,478.681, 418,889.183) |
| max-y | `30AC28` | INSERT | `qh-dat cay xanh cach ly_h` | `b tim truc cn5` | (590,913.717, 311,875.805) |

</details>

<details><summary>Vin KT-1101 · DCHY.TT.DD-VTK-SH1.BL14-KT-1101_MB.dxf</summary>

Cluster centre (2,351,150.000, -354,500.000) mm. Diagnostic cell width 49,068.087 mm.

| Cluster | Entities | Bounding box (mm) | Width × height (mm) |
| ---: | ---: | --- | --- |
| 1 | 39 | (2,312,345.005, -414,338.960, 2,354,021.001, -257,376.001) | (41,675.996, 156,962.960) |

| Rank | Handle | Type | Layer | Block | Entity bounds (mm) | Distance (mm) | Added span (mm) |
| ---: | --- | --- | --- | --- | --- | ---: | --- |
| 1 | `F7B3B` | INSERT | `@CHỈ GIỚI XÂY DỰNG` | `DGDFGDFG` | (-16,000.055, 66.833, -16,000.055, 66.833) | 2,393,557.399 | (2,328,345.060, 257,442.833) |
| 2 | `FC7DA` | INSERT | `0` | `tudien` | (-15,544.048, -895.648, -15,544.048, -895.648) | 2,392,964.010 | (2,327,889.053, 256,480.352) |
| 3 | `FBCA6` | INSERT | `@CHỈ GIỚI XÂY DỰNG` | `DGDFGDFG` | (-4,000.055, 66.833, -4,000.055, 66.833) | 2,381,690.454 | (2,316,345.060, 257,442.833) |
| 4 | `FC7D9` | INSERT | `0` | `tudien` | (-3,544.048, -895.648, -3,544.048, -895.648) | 2,381,096.407 | (2,315,889.053, 256,480.352) |
| 5 | `FF1F8` | INSERT | `0` | `0.cot bl14` | (0.000, 0.000, 0.000, 0.000) | 2,377,725.083 | (2,312,345.005, 257,376.001) |
| 6 | `FC9E6` | INSERT | `0` | `wip` | (1,554.043, -0.001, 1,554.043, -0.001) | 2,376,188.421 | (2,310,790.962, 257,375.999) |
| 7 | `E7AEF` | INSERT | `DD_SH1-MB nguon$0$@block mau nha` | `SH1.3` | (962,454.879, -396,460.000, 962,454.879, -396,460.000) | 1,389,328.895 | (1,349,890.126, 0.000) |
| 8 | `E6D99` | INSERT | `DD_SH1-MB nguon$0$@block mau nha` | `DD_SH1-MB nguon$0$SH1.2` | (1,004,454.879, -411,740.000, 1,004,454.879, -411,740.000) | 1,347,911.038 | (1,307,890.126, 0.000) |
| 9 | `E7B2C` | INSERT | `DD_SH1-MB nguon$0$@block mau nha` | `DD_SH1-MB nguon$0$SH1.2` | (1,109,905.052, -411,740.000, 1,109,905.052, -411,740.000) | 1,242,564.058 | (1,202,439.954, 0.000) |
| 10 | `E7B6E` | INSERT | `DD_SH1-MB nguon$0$@block mau nha` | `SH1.3` | (1,171,795.921, -396,460.000, 1,171,795.921, -396,460.000) | 1,180,100.287 | (1,140,549.085, 0.000) |

| Full-box edge | Handle | Type | Layer | Block | Added span (mm) |
| --- | --- | --- | --- | --- | --- |
| min-x | `F7B3B` | INSERT | `@CHỈ GIỚI XÂY DỰNG` | `DGDFGDFG` | (2,328,345.060, 257,442.833) |
| min-y | `DBEBA` | LWPOLYLINE | `KT-NetThay` | — | (77,461.982, 89,235.213) |
| max-x | `E70AA` | INSERT | `DD_SH1-MB nguon$0$@block mau nha` | `SH1.3` | (78,128.999, 0.000) |
| max-y | `FBCA6` | INSERT | `@CHỈ GIỚI XÂY DỰNG` | `DGDFGDFG` | (2,316,345.060, 257,442.833) |

</details>

<details><summary>Vin KT-2001 · DCHY.TT.DD-VTK-SH1.BL14-KT-2001_MD.dxf</summary>

Cluster centre (2,324,847.557, -460,877.029) mm. Diagnostic cell width 3,809.981 mm.

| Cluster | Entities | Bounding box (mm) | Width × height (mm) |
| ---: | ---: | --- | --- |
| 1 | 438 | (2,315,191.950, -468,145.029, 2,330,541.950, -449,905.887) | (15,350.000, 18,239.143) |
| 2 | 179 | (2,339,389.915, -404,078.570, 2,355,674.915, -382,677.823) | (16,285.000, 21,400.747) |

| Rank | Handle | Type | Layer | Block | Entity bounds (mm) | Distance (mm) | Added span (mm) |
| ---: | --- | --- | --- | --- | --- | ---: | --- |
| 1 | `F94A9` | INSERT | `2.md can goc shg3$0$DD_SH1-MD nguon$0$KT-Betong` | `2.md can goc shg3$0$DD_SH1-MD nguon$0$A$C776D57EE` | (-2,327,940.522, -467,456.769, -2,327,940.522, -467,456.769) | 4,652,792.731 | (4,643,132.472, 0.000) |
| 2 | `FFD3E` | INSERT | `DD_SH23-MC nguon$0$KT-NetKhuat` | `fghfghfg` | (-140,654.784, 76,428.053, -140,654.784, 76,428.053) | 2,523,370.472 | (2,455,846.734, 526,333.940) |
| 3 | `FFD3F` | INSERT | `DD_SH23-MC nguon$0$KT-NetKhuat` | `fghfghfg` | (-128,654.784, 76,428.053, -128,654.784, 76,428.053) | 2,511,646.967 | (2,443,846.734, 526,333.940) |
| 4 | `FFDC7` | INSERT | `@tuong` | `tudiennnnnn` | (0.000, 0.000, 0.000, 0.000) | 2,370,089.407 | (2,315,191.950, 449,905.887) |
| 5 | `E965A` | INSERT | `DD_SH1-MD nguon$0$@block mau nha` | `sh1.1` | (2,337,150.000, -251,745.951, 2,337,150.000, -251,745.951) | 209,492.621 | (6,608.050, 198,159.936) |
| 6 | `E9623` | INSERT | `DD_SH1-MD nguon$0$@block mau nha` | `sh1.1` | (2,337,150.000, -251,745.951, 2,337,150.000, -251,745.951) | 209,492.621 | (6,608.050, 198,159.936) |
| 7 | `E9624` | INSERT | `DD_SH1-MD nguon$0$@block mau nha` | `sh1.1` | (2,325,150.000, -251,745.951, 2,325,150.000, -251,745.951) | 209,131.297 | (0.000, 198,159.936) |
| 8 | `E8E5E` | LWPOLYLINE | `DD_SH1-MD nguon$0$KT-NetTruc` | — | (2,349,150.000, -269,599.146, 2,349,150.000, -244,669.399) | 205,187.036 | (18,608.050, 205,236.488) |
| 9 | `E8E5F` | LWPOLYLINE | `DD_SH1-MD nguon$0$KT-NetTruc` | — | (2,343,150.000, -269,599.146, 2,343,150.000, -244,669.399) | 204,563.170 | (12,608.050, 205,236.488) |
| 10 | `E8E60` | LWPOLYLINE | `DD_SH1-MD nguon$0$KT-NetTruc` | — | (2,337,150.000, -269,599.146, 2,337,150.000, -244,669.399) | 204,113.844 | (6,608.050, 205,236.488) |

| Full-box edge | Handle | Type | Layer | Block | Added span (mm) |
| --- | --- | --- | --- | --- | --- |
| min-x | `F94A9` | INSERT | `2.md can goc shg3$0$DD_SH1-MD nguon$0$KT-Betong` | `2.md can goc shg3$0$DD_SH1-MD nguon$0$A$C776D57EE` | (4,643,132.472, 0.000) |
| min-y | `DC203` | LWPOLYLINE | `KT-NetThay` | — | (84,830.509, 256,945.799) |
| max-x | `DC203` | LWPOLYLINE | `KT-NetThay` | — | (84,830.509, 256,945.799) |
| max-y | `FFD3E` | INSERT | `DD_SH23-MC nguon$0$KT-NetKhuat` | `fghfghfg` | (2,455,846.734, 526,333.940) |

</details>

<details><summary>Vin KT-3001 · DCHY.TT.DD-VTK-SH1.BL14-KT-3001_MC.dxf</summary>

Cluster centre (2,325,896.394, -265,784.201) mm. Diagnostic cell width 48,999.629 mm.

| Cluster | Entities | Bounding box (mm) | Width × height (mm) |
| ---: | ---: | --- | --- |
| 1 | 33 | (2,302,836.273, -297,713.580, 2,352,463.431, -243,261.212) | (49,627.158, 54,452.368) |

| Rank | Handle | Type | Layer | Block | Entity bounds (mm) | Distance (mm) | Added span (mm) |
| ---: | --- | --- | --- | --- | --- | ---: | --- |
| 1 | `E9742` | INSERT | `DD_LK1A-MC nguon$0$KT-Betong` | `VSVSVSV` | (-13,360.115, -122.366, -13,360.115, -122.366) | 2,354,293.360 | (2,316,196.388, 243,138.847) |
| 2 | `E973E` | INSERT | `DD_LK1A-MC nguon$0$KT-Betong` | `VSVSVSV` | (-1,119.734, -103.179, -1,119.734, -103.179) | 2,342,133.742 | (2,303,956.007, 243,158.034) |
| 3 | `E8B95` | INSERT | `DD_SH1-MC nguon$0$KT-Dim` | `4.mat cat qua cua cuon a1 a.d` | (0.000, 0.000, 0.000, 0.000) | 2,341,032.950 | (2,302,836.273, 243,261.212) |
| 4 | `E93F2` | INSERT | `DD_SH1-MC nguon$0$KT-Dim` | `4.mat cat qua cua cuon a2 d.a` | (0.000, 0.000, 0.000, 0.000) | 2,341,032.950 | (2,302,836.273, 243,261.212) |
| 5 | `E980F` | INSERT | `DD_SH1-MC nguon$0$KT-Dim` | `dfgg` | (0.000, 0.000, 0.000, 0.000) | 2,341,032.950 | (2,302,836.273, 243,261.212) |
| 6 | `E2595` | INSERT | `DD_LK1A-MC nguon$0$KT-Betong` | `VSVSVSV` | (4,628.178, -122.366, 4,628.178, -122.366) | 2,336,420.839 | (2,298,208.094, 243,138.847) |
| 7 | `E4C51` | INSERT | `0` | `DD_SH1-MC$0$Text Tenbanve` | (2,352,072.600, -297,728.504, 2,352,072.600, -297,728.504) | 41,299.302 | (0.000, 14.924) |
| 8 | `DFC61` | INSERT | `DD_SH1-MC nguon$0$KT-NetTruc` | `DD_SH1-MC nguon$0$CAO DO sh5M2` | (2,302,836.273, -293,280.461, 2,302,836.273, -293,280.461) | 35,886.118 | (0.000, 0.000) |
| 9 | `DC203` | LWPOLYLINE | `KT-NetThay` | — | (2,278,616.409, -378,592.600, 2,380,000.000, -219,929.659) | 33,650.337 | (51,756.433, 104,210.574) |
| 10 | `E44BC` | INSERT | `0` | `DD_SH1-MC$0$Text Tenbanve` | (2,318,399.395, -297,703.630, 2,318,399.395, -297,703.630) | 32,788.031 | (0.000, 0.000) |

| Full-box edge | Handle | Type | Layer | Block | Added span (mm) |
| --- | --- | --- | --- | --- | --- |
| min-x | `E9742` | INSERT | `DD_LK1A-MC nguon$0$KT-Betong` | `VSVSVSV` | (2,316,196.388, 243,138.847) |
| min-y | `DC203` | LWPOLYLINE | `KT-NetThay` | — | (51,756.433, 104,210.574) |
| max-x | `DC203` | LWPOLYLINE | `KT-NetThay` | — | (51,756.433, 104,210.574) |
| max-y | `E8B95` | INSERT | `DD_SH1-MC nguon$0$KT-Dim` | `4.mat cat qua cua cuon a1 a.d` | (2,302,836.273, 243,261.212) |

</details>

<details><summary>BN DIEN · DIEN  16.07.26.dxf</summary>

Cluster centre (528,289.316, -1,457,368.772) mm. Diagnostic cell width 8,636.441 mm.

| Cluster | Entities | Bounding box (mm) | Width × height (mm) |
| ---: | ---: | --- | --- |
| 1 | 4,144 | (509,620.972, -1,459,001.097, 563,222.297, -1,455,656.402) | (53,601.325, 3,344.695) |
| 2 | 228 | (698,079.967, -1,387,943.502, 753,879.286, -1,375,553.244) | (55,799.319, 12,390.258) |

| Rank | Handle | Type | Layer | Block | Entity bounds (mm) | Distance (mm) | Added span (mm) |
| ---: | --- | --- | --- | --- | --- | ---: | --- |
| 1 | `1B781D` | INSERT | `0` | `mbbepccc` | (403,706.309, -4,093,801.735, 403,706.309, -4,093,801.735) | 2,639,374.868 | (105,914.663, 2,634,800.638) |
| 2 | `1B7823` | INSERT | `0` | `mbbepccc` | (588,298.554, -4,094,012.156, 588,298.554, -4,094,012.156) | 2,637,326.192 | (25,076.256, 2,635,011.058) |
| 3 | `1406DA` | INSERT | `cat1` | `dien 1` | (-194,560.189, 0.000, -194,560.189, 0.000) | 1,626,786.754 | (704,181.161, 1,455,656.402) |
| 4 | `142994` | INSERT | `DAY DIEN` | `mang t1` | (44,718.361, 15,446.172, 44,718.361, 15,446.172) | 1,550,169.257 | (464,902.612, 1,471,102.574) |
| 5 | `13E35C` | INSERT | `cat1` | `dien 1` | (10,900.484, 0.000, 10,900.484, 0.000) | 1,546,484.705 | (498,720.489, 1,455,656.402) |
| 6 | `146DB7` | INSERT | `cat1` | `dien 1` | (103,962.024, 0.000, 103,962.024, 0.000) | 1,517,885.828 | (405,658.948, 1,455,656.402) |
| 7 | `14676B` | INSERT | `DAY DIEN` | `mang t1` | (246,352.539, 15,446.172, 246,352.539, 15,446.172) | 1,499,557.336 | (263,268.433, 1,471,102.574) |
| 8 | `14676C` | INSERT | `DAY DIEN` | `dent1` | (175,309.003, -0.000, 175,309.003, -0.000) | 1,499,506.198 | (334,311.970, 1,455,656.402) |
| 9 | `14202D` | INSERT | `cat1` | `dien 1` | (204,238.351, 0.000, 204,238.351, 0.000) | 1,492,961.073 | (305,382.621, 1,455,656.402) |
| 10 | `147246` | INSERT | `DAY DIEN` | `mang t1` | (340,315.877, 15,446.172, 340,315.877, 15,446.172) | 1,484,761.891 | (169,305.096, 1,471,102.574) |

| Full-box edge | Handle | Type | Layer | Block | Added span (mm) |
| --- | --- | --- | --- | --- | --- |
| min-x | `139BAC` | INSERT | `i_Thay` | `MBTANG222` | (1,370,041.987, 323,332.357) |
| min-y | `1B7823` | INSERT | `0` | `mbbepccc` | (25,076.256, 2,635,011.058) |
| max-x | `14D783` | LWPOLYLINE | `A-Light` | — | (204,705.553, 71,424.777) |
| max-y | `147246` | INSERT | `DAY DIEN` | `mang t1` | (169,305.096, 1,471,102.574) |

</details>

<details><summary>BN NUOC · NUOC 16.07.26.dxf</summary>

Cluster centre (953,378.554, -1,644,914.011) mm. Diagnostic cell width 20,070.068 mm.

| Cluster | Entities | Bounding box (mm) | Width × height (mm) |
| ---: | ---: | --- | --- |
| 1 | 492 | (944,880.369, -1,654,101.043, 997,389.741, -1,634,146.357) | (52,509.372, 19,954.686) |
| 2 | 249 | (837,445.936, -1,640,787.504, 865,306.142, -1,632,005.051) | (27,860.206, 8,782.453) |
| 3 | 149 | (306,989.793, -1,719,859.060, 327,469.646, -1,714,342.800) | (20,479.853, 5,516.260) |
| 4 | 71 | (180,561.291, -1,791,698.573, 244,138.161, -1,744,048.340) | (63,576.870, 47,650.233) |
| 5 | 58 | (27,244.773, -1,681,279.083, 115,597.144, -1,632,412.493) | (88,352.371, 48,866.590) |

| Rank | Handle | Type | Layer | Block | Entity bounds (mm) | Distance (mm) | Added span (mm) |
| ---: | --- | --- | --- | --- | --- | ---: | --- |
| 1 | `1B77BF` | INSERT | `0` | `mbbepccc` | (392,063.388, -4,358,159.230, 392,063.388, -4,358,159.230) | 2,770,699.251 | (552,816.981, 2,704,058.187) |
| 2 | `14FDF8` | INSERT | `DAY DIEN` | `CAPNUOCLANH` | (104,353.933, -130,123.236, 104,353.933, -130,123.236) | 1,736,500.475 | (840,526.436, 1,504,023.121) |
| 3 | `14A1D6` | INSERT | `i_Thay` | `MBTANGHAM` | (-754,076.460, -1,391,251.811, -754,076.460, -1,391,251.811) | 1,726,194.409 | (1,698,956.829, 242,894.546) |
| 4 | `159C63` | INSERT | `i_ThietBi` | `MB DH 4T TC 220 co dien$0$XI` | (-766,899.468, -1,654,066.927, -766,899.468, -1,654,066.927) | 1,720,302.372 | (1,711,779.837, 0.000) |
| 5 | `15D0AD` | INSERT | `DAY DIEN` | `thoatbc1` | (194,800.497, -130,072.292, 194,800.497, -130,072.292) | 1,694,162.360 | (750,079.872, 1,504,074.064) |
| 6 | `1578B2` | INSERT | `DAY DIEN` | `thoat san` | (173,484.947, -162,772.694, 173,484.947, -162,772.694) | 1,674,806.532 | (771,395.422, 1,471,373.662) |
| 7 | `14BDC6` | INSERT | `i_Thay` | `MBTANGHAM` | (-658,059.045, -1,391,251.811, -658,059.045, -1,391,251.811) | 1,631,280.371 | (1,602,939.414, 242,894.546) |
| 8 | `156489` | INSERT | `i_ThietBi` | `MB DH 4T TC 220 co dien$0$XI` | (-660,507.776, -1,654,066.927, -660,507.776, -1,654,066.927) | 1,613,912.285 | (1,605,388.145, 0.000) |
| 9 | `177470` | INSERT | `i_Thay` | `MBTANGHAM` | (-556,444.906, -1,391,251.811, -556,444.906, -1,391,251.811) | 1,530,983.799 | (1,501,325.275, 242,894.546) |
| 10 | `14F8BB` | INSERT | `i_Thay` | `MBTANG222` | (-542,646.120, -1,391,251.811, -542,646.120, -1,391,251.811) | 1,517,377.454 | (1,487,526.489, 242,894.546) |

| Full-box edge | Handle | Type | Layer | Block | Added span (mm) |
| --- | --- | --- | --- | --- | --- |
| min-x | `159C63` | INSERT | `i_ThietBi` | `MB DH 4T TC 220 co dien$0$XI` | (1,711,779.837, 0.000) |
| min-y | `1B77BF` | INSERT | `0` | `mbbepccc` | (552,816.981, 2,704,058.187) |
| max-x | `174173` | INSERT | `0` | `A$C246F4AFD` | (5,874.159, 0.000) |
| max-y | `15D0AD` | INSERT | `DAY DIEN` | `thoatbc1` | (750,079.872, 1,504,074.064) |

</details>

Distant INSERTs set at least one full-box edge in every file. The BN drawings both have a remote `mbbepccc` insertion on layer `0` at the minimum Y edge, adding about 2.64 km in DIEN and 2.70 km in NUOC relative to their dense boxes. BG has wide-ranging partition inserts, and the Vin files include remote boundary or reference inserts. Dense groups are present in BG, BN DIEN, BN NUOC and Vin KT-2001. The recognized content in Vin KT-1101 and KT-3001 formed one significant group each. No fixture or project drawing changed during diagnosis.

### Files changed

- `backend/app/services/cad_plan_extents.py` computes trimmed bounds, spatial clusters, and gaps in drawing units.
- `backend/app/services/cad_warnings.py` uses the representative extent to check the declared unit and emits `MULTIPLE_PLAN_VIEWS` with bounds and counts for separated groups that contribute quantities.
- `backend/tests/test_cad_guardrails.py` reproduces the stray-geometry unit error and verifies that separate views warn while their quantities are still summed.
- `docs/CHANGELOG_ACCURACY.md` records the pre-change diagnosis and detector verification.

### Thresholds

| New setting | Value | Reason |
| --- | ---: | --- |
| Trim per end | 5% | Reduce the influence of isolated extreme centres and bounding edges. |
| Grid subdivisions | 48 | Use the larger trimmed centre span to set a cell width in drawing units. This keeps clustering independent of the declared unit. |
| Minimum unit cluster size | 3 entities | Use a supported cluster as the representative extent. Fall back to the trimmed overall extent when no cluster qualifies. A single entity retains its own extent. |
| Minimum cluster share | 3% | Require a cluster to represent a measurable share of the recognized geometry. |
| Minimum view cluster size | 8 entities | Suppress tiny groups of stray entities and symbols. A qualifying view also needs a nonzero span and at least one counted entity. |
| Minimum gap in cell widths | 2 | Allow space between recognizable clusters before treating them as separate views. |
| Minimum gap relative to the smaller cluster's longest side | 25% | Require separation to be meaningful relative to the view sizes. The larger of the two gap requirements is used. |

The clustering uses the diagnostic grid and support thresholds shown before code changes. The 3–2,000 m plausibility range and the inch ambiguity thresholds are the same as in Phase 2. The unit read from the file still controls scaling until the user explicitly confirms a unit.

### Test results

The focused pytest run selected the two new tests and the two existing bad-unit fixtures. The old detector failed both new tests and passed both bad-unit fixtures. After the change all four passed. The full suite followed.

```text
========== 2 failed, 2 passed, 14 deselected, 17 warnings in 18.49s ===========
================ 4 passed, 14 deselected, 17 warnings in 8.46s ================
====================== 39 passed, 39 warnings in 20.68s =======================
tsc --noEmit exit: 0
```

Commands were `python -m pytest tests/test_cad_guardrails.py -k 'unrelated_far_entities or dense_views or suspect_units_do_not_change' --tb=short --disable-warnings`, `python -m pytest`, and `node .\node_modules\typescript\bin\tsc --noEmit --incremental false`.

### Real drawing verification

The baseline run on the supplied DXFs reproduced the Phase 2 counts, including six unit warnings. The rerun used the same six files with the new detector. Every parse used the declared millimetre scale of `0.001`. The representative extents below are the longest sides of the diagnostic dense boxes, rounded to two decimals.

| Drawing | Representative extent (m) | `UNITS_SUSPECT` | `MULTIPLE_PLAN_VIEWS` | `EXPLODED_DASHED` | `DUPLICATE_GEOMETRY` | `UNEXPANDED_BLOCKS` | `LAYER_ZERO_OR_SUSPECT` | `DOMAIN_MISMATCH` | `EMPTY_RESULT` |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| BG CN1-2F | 43.71 | 0 | 1 | 0 | 7 | 145 | 3 | 0 | 0 |
| BN DIEN | 53.60 | 0 | 1 | 2 | 10 | 53 | 2 | 0 | 0 |
| BN NUOC | 52.51 | 0 | 1 | 0 | 7 | 23 | 3 | 0 | 0 |
| Vin KT-1101 | 156.96 | 0 | 0 | 0 | 0 | 8 | 1 | 0 | 0 |
| Vin KT-2001 | 18.24 | 0 | 1 | 0 | 0 | 47 | 1 | 1 | 0 |
| Vin KT-3001 | 54.45 | 0 | 0 | 0 | 0 | 8 | 0 | 0 | 0 |

| Drawing with `MULTIPLE_PLAN_VIEWS` | Reported cluster width × height in m, with counted entities in parentheses |
| --- | --- |
| BG CN1-2F | 43.7127 × 15.7395 (10,258), 69.5220 × 27.1874 (154), 25.1015 × 30.3711 (90), 24.5161 × 26.5109 (90) |
| BN DIEN | 53.6013 × 3.3447 (3,157), 55.7993 × 12.3903 (99) |
| BN NUOC | 52.5094 × 19.9547 (289), 20.4799 × 5.5163 (38), 63.5769 × 47.6502 (5), 88.3524 × 48.8666 (9) |
| Vin KT-2001 | 15.3500 × 18.2391 (22), 16.2850 × 21.4007 (5) |

### Limits and scope

- Spatial clusters can be plan views, details, schedules, or other dense geometry. The detector cannot identify their drafting purpose. I verified which clusters contribute measured entities and did not independently reproduce the audit's 36-versus-10 toilet count.
- The benchmark used the user-supplied DXFs directly. It checked the parser and did not perform a new DWG conversion or update stored drawing records. No region cropping, quantity changes, or database migrations were needed for this phase.
- Phase 3 remains pending.

### Snapshot

no VCS, snapshot zip made by the user

## Phase 3 — Vertical drops and repeatable BOQ calculation

### Files changed

- `backend/tests/test_boq_accuracy.py` reproduces multiplied vertical drops, loss of protected rows on concurrent reruns, and duplicate CAD upload.
- `backend/app/core/config.py` defines the proximity tolerance, `CAD_VERTICAL_ASSOCIATION_TOLERANCE_M`, with a default of 0.15 m.
- `backend/app/services/cad_parser.py` collects measured geometry across the full drawing before the preview caps and records the nearest-layer associations.
- `backend/app/services/cad_vertical.py` finds the nearest measured layer and reports unresolved devices.
- `backend/app/workers/tasks.py` persists associations, locks the drawing during calculation, and updates existing BOQ rows by drawing, layer, and block.
- `backend/app/services/calculator.py` reuses the existing vertical formulas and recalculates machine fields while retaining manual quantities and prices. The TODO references the unused elevation fields in audit B.2.
- `backend/app/services/cad_confirmation.py` recomputes associations and vertical quantities when the user changes the confirmed unit.
- `backend/app/db/models.py` adds the uniqueness constraints, raw file hash, and manual edit markers.
- `backend/app/api/v1/endpoints/boq.py` records explicit quantity and price edits, including a price set to zero.
- `backend/app/api/v1/endpoints/drawings.py` rejects duplicate raw SHA-256 uploads in the same project and records the recalculation status before enqueueing.
- `backend/alembic/versions/20261215_0005_boq_accuracy.py` ranks, archives and merges legacy duplicates, with an upgrade and downgrade.
- `docs/CHANGELOG_ACCURACY.md` records the implementation, verification, and checkpoints.

### Behavior and assumptions

- The nearest route is selected by physical distance from each insertion point across the full measured geometry. Coincident segments on one layer count once per device. A tie across different layers, no route within tolerance, or a nearest layer outside the supported lighting and socket categories leaves that device's vertical contribution at zero and emits `VERTICAL_UNDETERMINED`. Cluster membership plays no role.
- Old drawings without cached associations are reparsed from their stored DXF when available. If the DXF or matching geometry is unavailable, the affected devices get the same review warning. Recalculating a drawing retains its existing BOQ IDs, manual values, links, and approval. An existing BOQ key that is missing from the extraction requires review before recalculation.
- Duplicate uploads return HTTP 409 with the previously used filename. Legacy drawings without a stored digest are compared using their saved raw files. If a legacy source cannot be read, the upload returns HTTP 503 so the duplicate check cannot silently pass.
- The parser aggregates one row per drawing, layer, and block. `NULLS NOT DISTINCT` ensures that a polyline layer with a null block name is also unique. Existing drawing uploads are kept, including any duplicates that predate file hashing.

### Tests and PostgreSQL rehearsal

`python -m pytest tests/test_boq_accuracy.py --tb=short --disable-warnings` ran before and after the fixes. In the synthetic drawing the old task added 1.6 m to each of `DAY_DEN`, `KT_GHI_CHU`, and `i_Dut`. The new task measures 1.2 m on `DAY_DEN` and zero on the other two layers, and reports one unmatched device. The current baseline worker's existing project lock serialized the synthetic task calls and the row count held at nine. The reproduced failure was the replacement of an approved row and its ID. The upgrade was also exercised against seeded duplicates.

```text
======================= 3 failed, 11 warnings in 8.52s =======================
======================= 3 passed, 11 warnings in 6.97s ========================
====================== 42 passed, 41 warnings in 14.35s =======================
tsc --noEmit exit: 0
```

The full pytest suite grew from 39 to 42 tests. The same Python line-trace method over `backend/app` measured a gain of 2.64 percentage points. The TypeScript command was `node .\node_modules\typescript\bin\tsc --noEmit --incremental false`.

```text
Backend app line trace coverage: 3983/6215 (64.09%)
Backend app line trace coverage: 4222/6327 (66.73%)
```

Both SQL directions were generated offline. After presenting the merge plan, I rehearsed the SQL and ran two concurrent task calls against a temporary PostgreSQL 16.16 database containing synthetic data.

```text
Preflight aborted for conflicting edits and a linked duplicate.
Upgrade kept the approved edited ID, archived 2 duplicates, and rejected duplicate NULL-block keys and file hashes.
Two concurrent PostgreSQL-backed task runs left 9 rows with the edited quantity, price, approval and ID intact.
Downgrade restored both archived IDs and removed Phase 3 schema additions.
Isolated PostgreSQL instance stopped.
```

### Migration and rollback

Upgrade `20261215_0005` prefers rows with manual quantity or price, approval, or other protected edits. It then prefers a linked row and uses timestamps and the row ID to break remaining ties. It aborts on conflicting protected values or a linked candidate that would be deleted. It archives the complete losing rows in `boq_removed_duplicates_0005` before adding the constraints. The shared database has not been migrated.

The downgrade target is `20261213_0004`. The downgrade drops both constraints, restores archived rows and their IDs, and removes the new columns and archive. Recalculation or upload actions taken after the upgrade keep their database effects. A downgrade may fail if referenced drawings were deleted after the upgrade.

### Unverified comparison

The per-layer before/after totals for `PRJ-BN-2026` remain unverified. The configured local PostgreSQL port refused a connection. The `projects` data in the December 8 backup contains two rows and no match for `PRJ-BN-2026`. The requested production comparison needs a reachable read-only database or a snapshot that contains the project. The amended scope skips the outlier-quantity measurement. [PostgreSQL custom archive reader](https://github.com/postgres/postgres/blob/REL_16_STABLE/src/bin/pg_dump/pg_backup_custom.c)

### Local checkpoints

- `dc16d7e98f157ceca3bc0050ec2273bff0a4922d` — `test: reproduce BOQ accuracy regressions`
- `ec05481750b531c774d3e6157a9124551e2aae64` — `fix: associate vertical drops and preserve BOQ recalculations`

## Phase 4B — CAD sheet regions

### Files changed

- `backend/app/services/cad_sheets.py` adapts the sheet experiment's title, frame and caption detection and measures each included region.
- `backend/app/services/cad_parser.py` clips routes, counts devices, applies block rules and records sheet breakdowns.
- `backend/app/services/cad_warnings.py` replaces cluster-based unit and plan-view checks with the sheet checks.
- `backend/app/services/cad_sheet_store.py` loads sheet edits and block rules and writes BOQ sheet references.
- `backend/app/services/cad_confirmation.py` refreshes both route lengths and device counts after a unit change.
- `backend/app/core/config.py` sets the configurable 20 mm deduplication tolerance.
- `backend/app/db/models.py` defines sheets and extends BOQ and mapping memory.
- `backend/app/schemas/boq.py` validates sheet edits and block rules and exposes BOQ breakdowns.
- `backend/app/services/ai_mapper.py` and `backend/app/api/v1/endpoints/boq.py` keep CAD block rules separate from norm memory. The BOQ API also filters excluded rows and blocks export during a pending recount.
- `backend/app/api/v1/endpoints/drawings.py` exposes sheet editing, recounting and scoped block rules.
- `backend/app/api/v1/endpoints/work_lists.py` excludes out-of-scope rows from the drawing takeoff used in work lists.
- `backend/app/workers/tasks.py` persists detected sheets and preserves existing BOQ rows and manual edits through recounts.
- `backend/alembic/versions/20261216_0006_sheet_regions.py` supplies upgrade and downgrade.
- `frontend/src/components/CadSheetsPanel.tsx` adds sheet editing and block rules. `frontend/src/components/CadCanvasViewer.tsx` adds sheet zoom.
- `frontend/src/components/BoqTable.tsx` lists contributing sheets and their counts or lengths.
- `frontend/src/app/page.tsx` connects the panel to the drawing and BOQ view.
- `frontend/src/lib/api.ts` and `frontend/src/lib/types.ts` add the sheet and rule endpoints and types.
- `backend/tests/sheet_fixture.py` generates the synthetic drawing. `backend/tests/test_sheet_regions.py` covers the synthetic and BN NUOC cases. `backend/pytest.ini` registers `real_data`.
- `backend/tests/test_cad_guardrails.py` switches the old cluster expectations to frame and unit confirmation behavior and covers a device-count change after unit confirmation.
- `docs/CHANGELOG_ACCURACY.md` records this phase.

### Tests and real drawings

The test-first run reproduced the missing sheets and the whole-DXF count of 40 WC symbols. The separate unit-confirmation test reproduced a saved quantity of 9 when the sheet breakdown already showed 18. The final pytest run includes the local BN NUOC file.

```text
======================= 2 failed, 11 warnings in 5.25s =======================
1 failed, 19 warnings in 8.70s
1 passed, 19 warnings in 10.74s
46 passed, 109 warnings in 20.58s
1 passed, 45 deselected, 13 warnings in 16.64s
tsc --noEmit exit: 0
```

The synthetic drawing counts 9 of 36 repeated WCs over four plan sheets, records 27 suppressed placements, excludes the detail sheet and clips the included pipe runs to 28 m. The marked regression uses the BN NUOC expectations from the Phase 4A report. Two paired rail shapes come from one top-level `LONG - PVT` block and one shape comes from `TAY VIN INOX KTKTKT`. These checks represent one project.

```text
BN NUOC: WC=10, basins=7, grab rails=3.
BN DIEN scooter: review warning raw_count=990, counted=0.
```

### Migration plan

Revision `20261216_0006` follows `20261215_0005`. The upgrade creates `cad_sheets`, extends BOQ rows with a nullable sheet link and breakdown, and adds a scoped uniqueness check for block rules in `MappingMemory`. Existing drawings and BOQ rows start with empty sheet data. Recount existing drawings individually from the Sheets panel.

Generate the SQL for review from `backend` using the following offline commands. The shared database was left untouched.

```powershell
..\.venv\Scripts\python.exe -m alembic upgrade 20261215_0005:20261216_0006 --sql
..\.venv\Scripts\python.exe -m alembic downgrade 20261216_0006:20261215_0005 --sql
```

The downgrade removes sheets, breakdowns and CAD block rules and restores BOQ descriptions overridden by those rules. Take a snapshot before upgrade if a later rollback must recover pre-Phase 4B quantities. Downgrading the schema keeps the recalculated quantities and makes previously hidden BOQ rows visible to older code.

```text
postgres (PostgreSQL) 16.16
Phase 4B upgrade applied to the isolated database.
Worker and API stored five sheets, nine WCs, 28 m of pipe, and the project rule beat the global rule.
Editing sheet inclusion recounted 28 m to 7 m, blocked stale export, and retained BOQ IDs through exclusion and reinclusion.
Unit confirmation retained the sheet breakdown. Changing the project rule restored the original BOQ description.
Phase 4B downgrade removed sheet schema and block rules and retained the BOQ rows.
Isolated PostgreSQL instance stopped.
```

### Assumptions and limits

- Detection supports axis-aligned model-space frames. When frames are present, the smallest covering frame owns overlapping geometry and only included sheets contribute quantities. Drawings with no detected frames retain the previous whole-drawing takeoff and unit-confirmation workflow.
- Deduplication runs within one drawing and compares the same block name and frame-relative position on the same floor and workshop. A unique repeated pattern can supply an unconfirmed floor guess when it matches at least three and at least half the placements in an anchored sheet. Check the floor guesses before signing off. A per-block rule can disable deduplication.
- An explicit block mapping supplies the BOQ item description. Norm and price still use the existing pricing workflow. Scoped rule changes take effect when the drawing is recounted. Blocks with more than 100 eligible placements need an explicit mapping before they contribute a quantity.
- A numeric caption scale compares the implied paper frame size against A0–A5 with 15% tolerance. Without a numeric scale, the existing unit-confirmation gate applies. Unit selection stays explicit.
- Browser interaction was not exercised. The worker and API rehearsal used an isolated database with the queue and object storage stubbed. The shared database and the remaining project drawings were not tested. The BN NUOC comparison verifies the documented symbol families, with the grab-rail interpretation still provisional.

### Local checkpoints

- `c090aac64047d4c0187742c0d18ae864801ea856` — `test: reproduce repeated CAD fixture counts across sheets`
- `0b0d87966df39031fdfd13cfe0bf79542a555038` — `fix: calculate CAD takeoff by editable sheet region`

## Phase 4C — Closed review gates and corrected sheet takeoff

### Files changed

- `backend/app/api/v1/endpoints/boq.py` checks included CAD rows before final drawing, project, and commercial exports, reuses the named audit override, and blocks approval while deduplicated sheets await confirmation.
- `backend/app/api/v1/endpoints/drawings.py`, `backend/app/schemas/boq.py`, and `backend/app/services/cad_sheet_store.py` expose sheet provenance, confirmation, and Vietnamese BOQ review reasons.
- `backend/app/services/cad_sheets.py`, `backend/app/services/cad_parser.py`, and `backend/app/services/cad_warnings.py` support rotated polygon frames, distinguish detail scales, flag whole-drawing fallback, and exclude circular outlines from measured route lengths.
- `backend/app/workers/tasks.py` refreshes saved sheet metadata and clears a stale approval if a deduplicated machine-counted quantity changes. Confirmation alone preserves saved quantities.
- `backend/app/db/models.py` and `backend/alembic/versions/20261216_0007_sheet_review.py` store frame corners, inferred floor provenance, and numeric sheet and detail scales.
- `frontend/src/app/page.tsx`, `frontend/src/components/{ProjectBar,WorkListPanel,CadSheetsPanel,BoqTable}.tsx`, and `frontend/src/lib/{api,types}.ts` show the review reason and named prompt, expose sheet confirmation, and gate final exports during saves and recounts.
- `backend/tests/{test_cad_guardrails,test_sheet_regions}.py` and `frontend/tests/export-race.mjs` cover the regressions. The clean drawing test now supplies a frame so it still detects false positives. Other unframed tests expect the new fallback warning.
- `docs/E2E_PHASE4B_REPORT.md` records the local live addendum. `docs/CHANGELOG_ACCURACY.md` records the checkpoints and migration.

### Tests and live verification

The red tests reproduced final export returning HTTP 200 in both modes, approval returning HTTP 200 in S4c, absent no-sheet warnings, zero rotated frames, missing slash scales, and a circular outline increasing a 28 m run to 34.2740 m. The corrected S4c red test used a valid norm. Chrome sent one export while the sheet save was held open.

```text
7 failed, 46 deselected, 32 warnings in 9.63s
1 failed, 52 deselected, 15 warnings in 7.17s
{ disabledWhileSaving: false, requestsDuringSave: 1 }
53 passed, 131 warnings in 22.23s
tsc --noEmit exit: 0
{ disabledWhileSaving: true, requestsDuringSave: 0 }
PASS: browser export waits for the sheet save and recount.
PASS: browser export waits for the block rule save.
```

Only `mande_e2e` ran revision `20261216_0007`. BN DIEN returned HTTP 409 `CAD_REVIEW_PENDING` for PRIVATE and STATE, listing 35 rows with 5 examples, and HTTP 200 with a named override. A linked work-list draft still returned HTTP 200 while its final export returned HTTP 409.

S4a marked both BOQ rows for review even after confirming mm. S4c blocked approval until both sheets were confirmed, kept quantity 9 through confirmation, and cleared approval when an actual floor correction changed the computed quantity to 18. S4d detected both originally rotated frames. The mixed-angle fixture returned five frames, nine WCs and 28 m of pipe.

The stored and freshly uploaded BG DXF both reported `1:300`, A3 and 1.0273% frame-size deviation on plans S05, S06, S07, S10, and S12. The route rows measured 1,838.8453 m copper and 586.6462 m condensate. The parser reported 10 copper circles and 4 condensate circles ignored.

### Migration and assumptions

Upgrade `20261216_0007` adds four columns to `cad_sheets`. The downgrade to `20261216_0006` drops those columns. Both SQL directions were generated offline. In an isolated transaction, the downgrade returned revision `20261216_0006` with zero `frame_corners` columns. Rolling back returned revision `20261216_0007` with the column restored. A schema downgrade cannot independently reverse a recount, sheet confirmation, or export audit event. Existing drawings acquire current measurements and warnings on recount.

The existing 15% A-format tolerance and 20 mm fixture deduplication tolerance were retained. Standalone scale labels are associated with the nearest title within 12 text heights, with explicit title layers supplying a fallback. Rotated closed polylines are checked for rectangularity and use the authored corner order. Copies with unrelated corner order may require sheet review. The plan comparison represents one drawing, and the run used local fallback mapping without production AI credentials.

### Local checkpoints

- `e1793737c1dc2e703c12fb42ecd94d088522504e` — `test: reproduce Phase 4B live verification defects`
- `9c3f5b65e33aaba665bf91b74f1231875d6e1e65` — `fix: guard CAD quote export and sheet takeoff`

## Phase 5 — Live accuracy benchmark

### Files and commands

- `benchmarks/run.py` coordinates case selection, workbook verification, held-out commit checks, and report writing. `benchmarks/live.py` verifies the isolated database and application snapshot before running upload, calculation, unit confirmation, and BOQ retrieval.
- `benchmarks/quote.py` reads legacy XLS and XLSX reference rows and applies the documented not-derivable rules. `benchmarks/report.py` scores quantities, coverage by lines and quote value, unmatched BOQ rows, warnings, and review counts.
- `benchmarks/cases/{bn_nuoc,bn_dien,bg_cn1_2f,synthetic,heldout_template}/case.yaml` contain the committed cases and empty held-out template. `benchmarks/synthetic.py` generates a known drawing and quote, and `benchmarks/test_benchmark.py` checks quote verification, layer identity, and held-out integrity.
- `benchmarks/README.md`, `benchmarks/requirements.txt`, `benchmarks/__init__.py`, and `benchmarks/.gitignore` document and package the benchmark. Detailed workbook-derived reports and the held-out attempt ledger are local ignored artifacts.

Ran `python -m benchmarks.run --all` twice on `mande_e2e` at application commit `9c3f5b65e33aaba665bf91b74f1231875d6e1e65`. Both runs agreed on quantities, statuses, line and value coverage, sheet attributions, warnings, review counts, and quantities of unmatched BOQ rows. The order of some unmatched rows varied. The single-case `--case bn_nuoc` run repeated the BN NUOC result. `--split heldout` skipped the empty template. The isolated services were stopped after verification and their test data was retained. [Run summary](../benchmarks/reports/summary_20261216T071407586084Z.md), [repeatability output](../benchmarks/reports/phase5-repeatability.log)

```text
Ran 3 tests in 0.048s

OK
53 passed, 131 warnings in 19.30s
tsc --noEmit exit: 0
bg_cn1_2f repeatability PASS {'under': 1, 'over': 1, 'within_tolerance': 1, 'missing': 1} 52.887 s review 20
bn_dien repeatability PASS {'missing': 2, 'exact': 1, 'under': 2} 15.909 s review 36
bn_nuoc repeatability PASS {'exact': 3, 'missing': 1} 9.914 s review 28
synthetic repeatability PASS {'exact': 1, 'under': 1, 'missing': 1} 1.093 s review 3
```

### Dev coverage

| Case | Matched lines and value | Guessed not derivable lines and value | Unmatched lines and value |
| --- | --- | --- | --- |
| BN NUOC, scope-uncertain | 4/75 (5.33%) · 30.91% | 3/75 (4.00%) · 4.76% | 68/75 (90.67%) · 64.33% |
| BN DIEN | 8/82 (9.76%) · 0.96% | 9/82 (10.98%) · 3.27% | 65/82 (79.27%) · 95.77% |
| BG CN1-2F | 23/104 (22.12%) · 28.58% | 16/104 (15.38%) · 9.97% | 65/104 (62.50%) · 61.45% |

A matched quote line has a BOQ row or sheet contribution even if its quantity is outside tolerance. The BN NUOC anchors matched 10 WC symbols, 7 basins, and 3 grab-rail shapes. The floor-drain candidate was missing. On BN DIEN the downlight proxy returned 28, the socket candidate 11 versus 41, and the selected switch sheets had zero counted in-scope switches after pipeline deduplication. The basement light proxy and nested tray length were missing. On BG the workshop plan assignments remain provisional, and the quote has two billable lines without a readable unit price. Value shares use the known pre-tax subtotal.

The synthetic live case returned two exact WCs, 18 m on the 20 m pipe anchor, and a missing socket. Its three coverage buckets contained 2/5, 1/5, and 2/5 lines and 70.59%, 5.88%, and 23.53% of known quote value. It is reported separately from dev project results.

### Limits and checkpoints

The real cases use the Phase 4A DXF conversions and PRIVATE reference quotes. The benchmark did not exercise a real held-out project, live STATE pricing, or DWG conversion. The held-out manifest and cross-commit refusal were tested with a temporary ledger. The BN NUOC workbook says Villa Vườn Đào while the drawing says Toàn Cầu Plaza. Classification rules are guesses, and pooled rates for grouped quote rows estimate the value of quantity error without asserting a diameter or product price mix.

- `fd8fe3fbaba9758094a8e10510bdf8699dc80a01` — `feat: add isolated CAD accuracy benchmarks`
- `9390f0d9fa035f23e39adc344e0ed487c801d76b` — `fix: preserve exact CAD layer identity in benchmark`

## Phase 6 — Read-only drawing quantity analysis

`benchmarks/analysis/` verifies the saved BOQ against the isolated database, inspects CAD entities and schedules, and reports value-weighted accuracy and estimated quantity error. Detailed quote rows, entity handles, confidence levels and the ranked fix list are in the local ignored report. [Root-cause report](../benchmarks/reports/phase6_root_causes_20261216T075722Z.md), [source evidence](../benchmarks/reports/phase6-evidence.json), [switch trace](../benchmarks/reports/phase6-switch-placements.csv), [schedule quantities](../benchmarks/reports/phase6-table-quantities.csv)

| Dev case | Known pre-tax VND | Accurate | Misquantified | Estimated quantity error | No CAD match | Not derivable in scope |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| BN NUOC, scope-uncertain | 169,309,219 | 52,327,552 (30.91%) | 0 (0.00%) | 0 (0.00%) | 95,241,932 (56.25%) | 21,739,735 (12.84%) |
| BN DIEN | 1,745,399,585 | 5,972,340 (0.34%) | 10,786,464 (0.62%) | 8,935,311 (0.51%) | 1,528,783,283 (87.59%) | 199,857,498 (11.45%) |
| BG CN1-2F | 2,624,060,514 | 58,319,515 (2.22%) | 691,690,295 (26.36%) | 170,554,111 (6.50%) | 1,442,673,284 (54.98%) | 431,377,421 (16.44%) |

BN DIEN S05 and S16 each lost all 14 switch candidates during deduplication. S03 and S14 retained them. The basement tray contours are nested in `dien 1` and `mang t1`. A high-count rule withheld the fluorescent basement light candidate, whose identity as the quoted LED remains unverified. The 1.5 m proximity probe linked 16 of 17 BN DIEN tray labels to at least one route and found no compatible route for the 30 BN NUOC pipe-size labels inside included plan frames.

BG workshop 5 had no named condensate route in S06, S10 or S12. Its copper measured 1,175.5477 m against 763 m in the VRF schedules. Dissolving exact in-frame overlaps left 742.5976 m of distinct traces. These overlaps explain the scale of the difference. Separate pipes may legitimately share a trace. Four aligned VRF schedules and eight verified irregular schedules yielded 141 quantity records in total.

The largest exposure in the reviewed population remains insufficiently attributed (R7). Schedule and label interpretation (R4), followed by nested tray geometry (R1), lead the findings with evidence for a general mechanism. Estimates use known workbook prices. Grouped anchors use a pooled quote rate, while the source report leaves individual system quantities blank. The analysis did not establish contractual allowances, unnamed workshop-5 condensate routes, exact equipment aliases, or a complete inventory of image-only or unresolved tables. BN NUOC still has a drawing/quote title mismatch.

The read-only session matched 20 BG, 36 BN DIEN and 28 BN NUOC BOQ rows at revision `20261216_0007`. The application stayed at `9c3f5b65e33aaba665bf91b74f1231875d6e1e65`, and no recount, application test upload, migration or primary database access was needed. The isolated PostgreSQL service was stopped after extraction. [Extraction output](../benchmarks/reports/phase6-extract.log), [report validation output](../benchmarks/reports/phase6-report-checks.log)

```text
Ran 3 tests in 0.051s
OK
Report checks passed: quote buckets, evidence, ranking, 74 switch decisions, and 141 quantity records.
```

## Phase 7 — Explainable CAD quantity rules

### Files and migrations

- `backend/app/services/cad_sheets.py`, `cad_parser.py`, `cad_sheet_store.py`, and `backend/app/schemas/boq.py` choose and explain the retained fixture placement. Project or global block rules can specify a device class. Recognizable mapped item descriptions and sheet captions refine generic electrical tags. Ambiguous devices or groups without a matching sheet keep a fallback placement and require review. Group membership and the 20 mm fixture tolerance are unchanged.
- `backend/app/services/cad_route_overlap.py` measures collinear overlap per exact CAD layer and frame. `cad_parser.py` records raw, merged and overlapping metres with source handles. `backend/app/api/v1/endpoints/drawings.py`, `backend/app/workers/tasks.py`, and `backend/app/services/cad_confirmation.py` save the engineer’s choice, queue the recount and retain the project rule through unit confirmation. The default is raw length. The `CAD_ROUTE_OVERLAP_TOLERANCE_M` default is 0.001 m.
- `backend/app/services/cad_schedules.py` reads aligned text cells and retains uncertain cells as raw evidence. `cad_schedule_reference.py`, `cad_warnings.py`, `calculator.py`, and `backend/app/api/v1/endpoints/boq.py` preserve the measured plan value, validate explicit links, check for stale sources and report deviations. `backend/app/core/config.py` defaults `CAD_SCHEDULE_DIFFERENCE_PCT` to 10. `backend/app/db/models.py` persists the choices, schedules and audit trail. A link is scoped to a BOQ row and a table from its drawing in the project. A schedule override requires compatible units and an unmodified machine quantity.
- `frontend/src/components/CadSheetsPanel.tsx`, `BoqTable.tsx`, `CadSchedulesPanel.tsx`, `frontend/src/app/page.tsx`, `frontend/src/lib/api.ts`, and `types.ts` show the dedup decisions, raw and merged route quantities, schedule cells and explicit choices.
- `backend/tests/test_cad_quantity_rules.py` covers discipline match and fallback, full and partial overlap, separated parallel routes, jittered and irregular tables, notes and a stale schedule choice. `backend/tests/test_cad_guardrails.py` models the persisted project and sheet records used by the worker and unit-confirmation path.

Alembic `20261216_0008_route_overlap.py` adds `projects.cad_merged_route_layers` with an empty JSONB default and creates `cad_quantity_audits` with a project index. Downgrade removes the index, audit table and project column. `20261216_0009_cad_schedules.py` adds `cad_sheets.schedules` with an empty JSONB default and nullable `boq_items.cad_schedule_reference`. Downgrade removes both. Existing records need a recount to populate the new breakdowns. Before downgrading, unlink any applied schedule quantities, restore raw route choices and recount, then retain the audit records if needed. Schema downgrade alone leaves calculated BOQ totals in place.

### Test-first results and benchmark runs

```text
Discipline fixtures before   3 failed, 19 warnings in 1.08s
Discipline fixtures after    3 passed, 19 warnings in 1.40s
Mechanism 1 full suite       56 passed, 143 warnings in 16.23s
Overlap fixtures before      3 failed, 3 deselected, 19 warnings in 1.15s
Mechanism 2 focused suite    6 passed, 43 warnings in 1.19s
Mechanism 2 full suite       59 passed, 167 warnings in 25.97s
Schedule fixtures before     4 failed, 6 deselected, 19 warnings in 1.25s
Schedule fixtures after      4 passed, 6 deselected, 19 warnings in 1.13s
Mechanism 3 full suite       63 passed, 179 warnings in 14.90s
tsc --noEmit exit: 0
All 16 anchor values/statuses and coverage buckets agree across the baseline and three checkpoints.
```

The pre-fix assertions reproduced the wrong retaining sheet and absent fallback evidence, missing route breakdown values, and missing schedule parse and selection fields. During Mechanism 2, the full suite exposed worker fixture mismatches, and TypeScript rejected spreading a `Set` at the repository’s compiler target. Both were corrected. The first overlap benchmark interrupted when the checkout changed, and the final committed snapshot completed all cases. The default application snapshots were `477198c`, `1d7e42d` with test checkpoint `9de4bfb`, and `7c42afe`. Every successful checkpoint ran `python -m benchmarks.run --all` against the isolated stack with the same real input file hashes. The synthetic generator embeds changing file metadata, and its quote values and benchmark results matched. [Baseline](../benchmarks/reports/summary_20261216T071407586084Z.md), [Mechanism 1](../benchmarks/reports/summary_20261216T143548416434Z.md), [Mechanism 2](../benchmarks/reports/summary_20261216T144421641647Z.md), [Mechanism 3](../benchmarks/reports/summary_20261216T145626389001Z.md), [automated comparison](../benchmarks/reports/phase7_benchmark_compare.log)

| Dev case | Accurate quote value | Misquantified quote value | Known quote value matched, baseline → M1 → M2 → M3 |
| --- | ---: | ---: | --- |
| BN NUOC, scope-uncertain | 30.91% | 0.00% | 30.91% → 30.91% → 30.91% → 30.91% |
| BN DIEN | 0.34% | 0.62% | 0.96% → 0.96% → 0.96% → 0.96% |
| BG CN1-2F | 2.22% | 26.36% | 28.58% → 28.58% → 28.58% → 28.58% |
| Synthetic self-test | 23.53% | 47.06% | 70.59% → 70.59% → 70.59% → 70.59% |

| Case | Anchor | Reference | Baseline | M1 | M2 | M3 | Status in every default run |
| --- | --- | ---: | ---: | ---: | ---: | ---: | --- |
| BN NUOC | WC symbols | 10 | 10 | 10 | 10 | 10 | exact |
| BN NUOC | Basins | 7 | 7 | 7 | 7 | 7 | exact |
| BN NUOC | Grab rails | 3 | 3 | 3 | 3 | 3 | exact |
| BN NUOC | Floor drain | 3 | — | — | — | — | missing |
| BN DIEN | Basement lights | 60 | — | — | — | — | missing |
| BN DIEN | Round downlights | 28 | 28 | 28 | 28 | 28 | exact |
| BN DIEN | Switches | 36 | 0 | 0 | 0 | 0 | under |
| BN DIEN | Sockets | 41 | 11 | 11 | 11 | 11 | under |
| BN DIEN | 50 mm tray, m | 1,190.14 | — | — | — | — | missing |
| BG | Workshop 3 copper, m | 794 | 663.2976 | 663.2976 | 663.2976 | 663.2976 | under |
| BG | Workshop 5 copper, m | 889 | 1,175.5477 | 1,175.5477 | 1,175.5477 | 1,175.5477 | over |
| BG | Workshop 3 condensate, m | 576 | 586.6461 | 586.6461 | 586.6461 | 586.6461 | within tolerance |
| BG | Workshop 5 condensate, m | 591 | — | — | — | — | missing |
| Synthetic | WC | 2 | 2 | 2 | 2 | 2 | exact |
| Synthetic | Pipe, m | 20 | 18 | 18 | 18 | 18 | under |
| Synthetic | Socket | 4 | — | — | — | — | missing |

### Isolated opt-in checks and limits

The benchmark cases received no new mappings or choices. In a separate verification after the Mechanism 1 run, project-only switch classes read from the documented anchor selectors moved the 28 retained copies to the switch sheets. Six switch BOQ rows required review. [Switch recount](../benchmarks/reports/phase7_mechanism1_switch_recount.log)

| BN DIEN sheet | Candidates | Default retained | Retained with project switch class |
| --- | ---: | ---: | ---: |
| S03 | 14 | 14 | 0 |
| S05 | 14 | 0 | 14 |
| S14 | 14 | 14 | 0 |
| S15 | 18 | 6 | 6 |
| S16 | 14 | 0 | 14 |

The in-scope switch count moved from 0 to 28 against the provisional quote reference of 36. The unclassified default flagged the fallback for review and kept the original winner. The test used project scope. A global block rule or production equipment assignment was not exercised live.

| BG workshop | Copper raw m | Copper merged m | Overlapped m | Drawing schedule m |
| --- | ---: | ---: | ---: | ---: |
| 3 | 663.2976 | 463.0679 | 200.2298 | 661 |
| 5 | 1,175.5477 | 742.5975 | 432.9500 | 763 |

Workshop 3 does have overlap, concentrated on S07. The opt-in worsens its agreement with the schedule from 2.30 m to 197.93 m absolute error. Workshop 5 moves from 412.55 m to 20.40 m absolute error. One project-layer choice applied to both workshops. The row ID survived, total horizontal copper changed from 1,838.8453 m to 1,205.6655 m, and the read-only audit query returned `route_length_rule|false|true|Phase 7 isolated verification`. The warning retained three sheet-level copper overlap records. Coincident traces may represent separate pipes. The app leaves whole-drawing measurements raw if no sheets were detected. [BG route recount](../benchmarks/reports/phase7_mechanism2_bg_recount.log)

The persisted reader recovered **109/141** Phase 6 reference cells by exact handle and numeric value. All four BG grids passed, with **28/28, 26/26, 27/27 and 28/28**. The 21 BN DIEN and 11 BN NUOC reference quantity cells were all present as raw text. The irregular headers, merged columns and composite values remain review evidence. Raster tables, unframed text and numeric data without sufficient header or row evidence were outside the reader’s usable scope. The schedule panel supports explicit links within the active drawing. [Recovery by sheet and table](../benchmarks/reports/phase7_schedule_recovery.log)

Chrome read the four BG tables and selected a deliberately mismatched 107.5 m test cell. Linking it kept the plan quantity. Applying it showed the 94.15% difference and required review. Unlinking restored the measured quantity. The three browser requests and their audit entries verified reference, application and unlink. A live stale-source edit and cross-drawing table matching were not exercised. [Browser output](../benchmarks/reports/phase7_browser.log)

```text
BOQ 1838.8453 → reference 1838.8453 → applied 107.5000 → restored 1838.8453 m.
Measured horizontal 1838.8453; difference 94.15%; review true.
Browser PUT statuses 200, 200, 200; uncaught exceptions 0.
inside downgrade rollback test|20261216_0007|t
mande_e2e|on|20261216_0009|t
route_length_rule|1
schedule_reference|3
```

Both downgrades ran in a transaction that rolled back after verifying revision `20261216_0007`. A subsequent read-only query confirmed the isolated database returned to `20261216_0009` with its audit data. The primary PostgreSQL container was offline, and the isolated stack was stopped without deleting data. BG live benchmark elapsed times were 60.218 s, 80.029 s and 84.955 s across the three checkpoints. These single runs included upload and API collection, so they do not isolate the reader or overlap performance. No real held-out project or STATE quote was run. [Migration and audit output](../benchmarks/reports/phase7_migration_and_audit.log)

Local test checkpoints `9f91e86`, `0c0e3be` and `b6080e5` preceded implementation. The mechanism checkpoints are `477198c`, `6da435a` with worker/fixture follow-ups `1d7e42d` and `9de4bfb`, and `7c42afe`.

## Phase 8 — Assisted benchmark and read-only diagnosis

`benchmarks/run.py`, `live.py`, `report.py` and `assisted.py` support separate automatic and assisted runs, verify isolated service and source identity, and retain an explicit action list, before-action baseline and current review reasons. The three `benchmarks/cases/*/assisted.yaml` manifests contain project-specific engineer decisions with reasons. `benchmarks/analysis/phase8.py` reconciles the persisted schedules, exact workbook rows and prior CAD handles, and checks label and leader geometry. `benchmarks/perf/` measures the existing API and worker entry points with benchmark-only timing wrappers. The Phase 8 changes are confined to the benchmark and this changelog. Timed and scored uploads and rule choices were confined to fresh `mande_e2e` test projects. No migration was required.

### Separate benchmark runs

**Dev data, expert-assisted, not a generalisation estimate.** The independent automatic run reproduced the 16 Phase 7 anchor quantities. The three assisted projects' pre-action baselines matched that independent automatic run. Accurate value means an exact or within-tolerance anchor and uses the known pre-tax quote subtotal as its denominator. The secondary error estimate includes missing anchors and uses grouped quote rates where the CAD cannot allocate a product variant. Per-decision gains divide the total change by the number of declared actions.

| Case | Automatic accurate value | Assisted accurate value | Decisions | Accurate gain per decision | Estimated error reduction | Error reduction per decision | Assisted rows for review |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| BN NUOC, scope uncertain | 30.91% | 30.91% | 0 | — | 0 VND | — | 28 |
| BN DIEN | 0.34% | 0.34% | 7 | 0.00 pp | 3,022,997 VND | 431,857 VND | 36 |
| BG CN1-2F | 2.22% | 2.22% | 1 | 0.00 pp | 0 VND | 0 VND | 20 |

BN DIEN switches moved from 0 to 28 against 36 quoted. Sockets stayed at 11 against 41. BG’s decision explicitly kept the raw route value because one layer spans both workshops. BN NUOC’s plan abstained given the scope mismatch. An individual schedule cell cannot represent BG’s combined copper BOQ row, so the real assisted manifests made no schedule link. The exact persisted-cell selector is covered by the benchmark tests. [Automatic summary](../benchmarks/reports/summary_20261216T152119642061Z.md), [assisted summary](../benchmarks/reports/summary_20261216T152309478178Z.md), [per-anchor comparison and full diagnosis](../benchmarks/reports/phase8_diagnosis.md)

### Quantity findings

| BG workshop | Quote m | Persisted schedule m | Raw plan m | Merged plan m | Quote/schedule | Quote/raw | Quote/merged |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 3 | 794.00 | 661.00 | 663.30 | 463.07 | 1.201 | 1.197 | 1.715 |
| 5 | 889.00 | 763.00 | 1,175.55 | 742.60 | 1.165 | 0.756 | 1.197 |

All 20 copper quote rows are tabulated by diameter in the diagnosis. Comparable quote/schedule ratios span 1.000–1.463 in workshop 3 and 1.000–1.284 in workshop 5. Raw plan has the smallest workshop 3 total error, 2.30 m less than the schedule. The schedule has the smallest workshop 5 total error, 20.40 m less than merged plan. The aggregate plan layer does not establish per-diameter lengths or quote/plan ratios. Ø9.5 versus Ø9.52 is a provisional nominal comparison. The workbook Ø19.5 and schedule Ø19.1 remain separate. The quote describes insulation and has separate gas-divider rows. The inspected copper rows do not state a numeric waste factor.

| Missing or low anchor | Verified mechanism or limit | VND at stake |
| --- | --- | ---: |
| BN NUOC floor drain | Six provisional INSERTs on an excluded layer form three same-floor pairs. The symbol and quote scope still need verification. | 1,151,667 |
| BN NUOC pipe-size labels | 30 labels had zero eligible pipe routes within the existing radius. 23 had a nearby leader candidate, including an exact leader-tip coincidence with a nested MLINE. Three quote lines share material and size text. | 7,873,969 candidate quote value |
| BN DIEN basement lights | A high-count rule withheld 120 eligible fluorescent INSERTs. The quoted LED equivalence is unverified. | 15,750,750 |
| BN DIEN 50 mm tray | Nested closed outlines supply straight-run proxies. The parser does not convert them to centreline quantities. | 187,280,430 |
| BN DIEN sockets | Eight candidate INSERTs on the basement socket plan and three on floor one. No extra copies of that family were suppressed on included plans. | 5,048,600 estimated shortfall |
| BG workshop-5 condensate | No named condensate curve intersects the workshop-5 plan frames. The workshop assignment and any unnamed route remain provisional. | 60,204,704 |

The counterfactual counted named unclassified candidates on all included plans using the existing floor deduplication. Switches moved from 0 in the selected disciplines to 34 across plans, against 36 quoted. Sockets remained 11, against 41 quoted. Generalizing to arbitrary blocks would count backgrounds and unrelated equipment. [Handle-level tables and confidence limits](../benchmarks/reports/phase8_diagnosis.md)

### BG performance and verification

All nine timing uploads reached `CALCULATED`. The three current DWGs used the isolated stack's `dwg2dxf` fallback. Three current DXFs and three historical DXFs used identical source bytes. Timing stopped at the first `CALCULATED` poll before unit confirmation. Parse core excludes the three separately timed parser stages. Conversion is part of upload validation on DWG uploads.

| Mean seconds (min–max) | Historical DXF `477198c` | Current DXF `7c42afe` | Current DWG `7c42afe` |
| --- | ---: | ---: | ---: |
| Upload to calculated | 40.102 (39.734–40.531) | 51.607 (47.463–55.796) | 50.866 (48.159–53.031) |
| Conversion | — | — | 2.208 (2.025–2.326) |
| Parse total | 21.495 (20.572–22.220) | 31.993 (28.754–34.063) | 31.025 (29.831–31.837) |
| Parse core | 20.468 (19.959–20.969) | 21.544 (19.596–23.409) | 20.436 (19.847–20.894) |
| Sheet detection | 1.026 (0.614–1.251) | 1.139 (0.600–1.518) | 1.202 (1.190–1.222) |
| Overlap measurement | — | 8.944 (8.274–9.669) | 9.017 (8.357–9.472) |
| Schedule reading | — | 0.366 (0.245–0.570) | 0.371 (0.278–0.431) |
| Calculation and persistence | 0.275 (0.208–0.341) | 0.288 (0.257–0.346) | 0.342 (0.213–0.482) |

The first-pass DXF increase was **11.505 s** on the same stack and input, with disjoint observed ranges. Overlap measurement explains most of the added worker parse time. Phase 7's 60-to-85-second benchmark comparison also timed unit confirmation and readback, so the experiment does not isolate the full historical gap. Automatic approval review rejected a separate confirmation replay on the persisted timing trials because it required changing their confirmed units and recalculating those rows. No confirmation-only timings were collected. The service configuration was restored and the isolated stack was stopped with its data retained. The primary PostgreSQL container stayed offline. [All trials, phase means and standard deviations](../benchmarks/reports/phase8_performance.md)

```text
Ran 6 tests in 0.076s
OK
63 passed, 179 warnings in 32.50s
tsc --noEmit exit: 0
Copper quote rows: 20. BN NUOC label handles: 30.
{'switch_family': Decimal('34'), 'socket_family': Decimal('11')}
```

Confidence remains limited by the dev-only inputs, the BN NUOC title mismatch, provisional BG workshop ownership, and the absence of verified plan diameter attribution or a contractual waste rule. The isolated DWG trials exercised LibreDWG. ODA, held-out data, and production workloads were outside the measurement.

## Phase 9 — Outline takeoff, fixture fallback and mapping gaps

### Item 1 — Opt-in block outline measurement

- `backend/app/services/cad_outlines.py` walks selected root INSERTs through depth three, applies the authored transforms, and measures closed narrow outlines. Width comes from the equivalent area/perimeter rectangle. Each sheet receives its clipped area divided by that width. Duplicate outlines are compared within each sheet and layer, even when carried by different selected block names.
- `cad_parser.py`, `cad_confirmation.py`, `cad_vertical.py`, `cad_sheet_store.py`, `cad_schedule_reference.py` and `backend/app/workers/tasks.py` carry the new length through parse, persistence, review and recount. The outline estimate has a separate BOQ identity so the original INSERT counts and manual edits remain available. The estimate has no vertical drops.
- `backend/app/db/models.py`, `backend/app/schemas/boq.py`, `backend/app/api/v1/endpoints/drawings.py` and `backend/app/core/config.py` store and audit the named choice. A project rule overrides the global rule for the same target. A block rule is more specific than a layer rule. Defaults are 1 mm duplicate tolerance, 20–3,000 mm width limits, and minimum aspect ratio 4.
- The Sheets panel and BOQ breakdown show the choice, width bands, raw counts, retained counts and source handles. The benchmark assisted manifest enables two inspected BN DIEN definitions. Its existing 50 mm quote anchor selects that width on the established tray sheets. The application has no case-specific identifiers.
- `backend/tests/outline_fixture.py` generates the fixture. `test_cad_outline_measure.py` covers the straight and rotated copies, duplicate outlines, the L-bend, excluded square, depth limit and a frame intersecting an outline with an outside INSERT origin.

The two pre-fix tests failed with `TypeError` because `outline_rules` was absent. The added origin test reproduced the false `EMPTY_RESULT` warning. The final suite returned `66 passed, 201 warnings in 20.98s`. TypeScript returned `tsc --noEmit exit: 0`. The straight and rotated fixtures measured 4.00 m each, with zero error to the reported precision. The L-bend measured 5.00 m against its 5.00 m fixture reference. Four raw straight outlines reduced to two kept outlines. [First live comparison](../benchmarks/reports/phase9-item1-first-comparison.md)

The two project rule saves produced `block_outline_rule` audit entries. Both estimate rows required review. The assisted 50 mm tray anchor moved from missing to **351.6724 m** of **1,190.14 m** quoted. **838.4676 m** remains unexplained. The broader frame census contains repeated views, so only the selected tray frames contribute to this anchor.

| Width | Raw outlines | Retained | All included frames m | Tray-anchor frames m |
| ---: | ---: | ---: | ---: | ---: |
| 50 mm | 64 | 64 | 1,406.6896 | 351.6724 |
| 180 mm | 20 | 20 | 18.4708 | 4.6177 |
| 200 mm | 28 | 28 | 358.4396 | 89.6099 |

The other default and assisted anchors matched Phase 8. Assisted BN DIEN moved from 0.96% to 11.69% known quote value matched, with 38 review rows instead of 36. The tray remains below tolerance. The outline rule uses measured cross-sections and retains fitting and bend estimates for review. Size labels were not used to set width or attribution. [Project audit](../benchmarks/reports/phase9-outline-audit.log)

Alembic `20261216_0010` adds `cad_outline_rules` with a nullable project scope and scoped unique constraint. Upgrade SQL was generated and applied only to `mande_e2e` after verifying `20261216_0009` and the database name. The downgrade drops the rule table. Disable any applied rules and recount before downgrading to remove persisted estimates. The quantity audit history lives in the existing audit table. Local checkpoints are `2651994`, `c87b2da` and `88aeddf`.

Both final Item 1 benchmark runs repeated the same anchor values after the outside-origin warning correction. [Automatic](../benchmarks/reports/summary_20261216T160138051568Z.md), [assisted](../benchmarks/reports/summary_20261216T160136395637Z.md), [all anchors before and after](../benchmarks/reports/phase9-item1-comparison.md)

### Item 2 — Unclassified fixtures across plan sheets

`backend/app/services/cad_parser.py` records eligible unknown-class devices per included plan in multi-plan drawings. It applies the existing floor/workshop deduplication rule and preserves the source handles from the retained placements. Explicit class mappings, block deduplication overrides, excluded layers and high-count withholding retain their existing behavior. `cad_sheet_store.py` resets approval on machine-calculated rows when the fallback breakdown changes. The BOQ table displays `chưa phân loại` and the retained count and handles per sheet. `benchmarks/report.py` uses the persisted fallback count without the sheet role filter while preserving explicit labels and floor constraints. No migration was needed.

The pre-fix parser test failed because the fallback key was missing. The scorer test returned zero where one retained placement existed on another plan. The classified cases and the 101-INSERT withholding regression passed before the fix. The full suite after the change returned `67 passed, 205 warnings in 24.28s`, eight benchmark unit tests passed, and TypeScript returned `tsc --noEmit exit: 0`. Local checkpoints are `500a3b7` and `2386df0`.

The automatic BN DIEN switch anchor retained 14 placements on S03, 14 on S14 and six on S15, giving **34 against 36 quoted**, up from zero in the role-filtered benchmark. S05 and S16 retain the suppressed placement evidence. Sockets stayed at **11 against 41**, with eight on S06 and three on S17. All switch and socket BOQ rows retained review status. The automatic switch error fell by **3,670,782 VND** at pooled quote prices. The other 15 automatic anchor quantities were unchanged. [Item 2 automatic benchmark](../benchmarks/reports/summary_20261216T160808910263Z.md)

All 13 assisted quantities stayed the same as Item 1. Explicit project classes still put 28 placements on the switch sheets and 11 on the socket sheets. In this dev case the scoped assisted switch total is six below the broader automatic count. The phase-fallback review makes the possibility of background symbols visible, and the quantity difference itself does not validate either scope against individual quoted switch variants. [Item 2 assisted benchmark](../benchmarks/reports/summary_20261216T161015525551Z.md), [all anchors before and after](../benchmarks/reports/phase9-item2-comparison.md)

### Item 3 — Read-only mapping-gap census

`benchmarks/analysis/mapping_gap.py` reconciles quote lines to the automatic benchmark and lists assisted quantities as supplementary evidence. It records row ID, layer, block, measured quantity, relevant sheet and evidence strength. Equipment candidates and persisted schedule cells are presented separately. `benchmarks/test_mapping_gap.py` covers the five-state decision contract and socket inventory. The tests initially failed with `ModuleNotFoundError`, then both passed. The combined benchmark tests returned `Ran 10 tests in 0.762s` and `OK`. The full suite returned `67 passed, 205 warnings in 16.37s`. TypeScript returned `tsc --noEmit exit: 0`. The implementation reads existing benchmark artifacts and the unchanged reference workbooks. It does not update links, BOQs, or CAD thresholds. Local checkpoints are `99cf4c5` and `ca562d1`.

Linkage here means a unique exact BOQ description and compatible unit, or a documented high-confidence single-line benchmark association. Grouped quantities and provisional symbol aliases alone leave a mapping gap or uncertainty. A takeoff gap has a documented scoped selector with no measured contribution. The known VND values below are reference line values, not the quantity error or a claim of recoverable savings. Candidate families are evidence for review. Exact product variants, ownership of shared geometry, and BN NUOC quote scope remain unverified.

| Case | A linked, accurate | B linked, wrong | C measured family, unlinked | D scoped takeoff gap | E cannot tell |
| --- | ---: | ---: | ---: | ---: | ---: |
| BN NUOC, scope uncertain | 2 / 48,934,589 VND | 0 / 0 VND | 2 / 3,392,963 VND | 1 / 1,151,667 VND | 61 / 92,643,365 VND |
| BN DIEN | 0 / 0 VND | 0 / 0 VND | 19 / 702,892,719 VND | 2 / 203,031,180 VND | 44 / 639,618,188 VND |
| BG CN1-2F | 0 / 0 VND | 0 / 0 VND | 39 / 1,411,357,341 VND | 3 / 60,204,704 VND | 26 / 698,321,049 VND |

The BN DIEN census lists all 16 raw block-and-layer groups on the two socket plans. `O8` retained eight and three positions. Two large basement families had 165 and 19 top-level INSERTs on S06 and were withheld by the high-count rule. Other S06/S17 families were suppressed by cross-sheet deduplication, filtered by layer, or excluded as a title. None of those alternatives was established as the missing 30 quoted sockets. The BG evidence identifies candidate outdoor families, 60 branch-joint positions and three panel positions. It lists the indoor schedule separately from the anonymous 14 kW candidate because the model identity is unresolved. [All quote lines, evidence and socket inventory](../benchmarks/reports/phase9_mapping_gaps.md)

Both final Item 3 runs reproduced all Item 2 anchor quantities and statuses. The automatic BG run took 203.391 s and the assisted BG run took 69.910 s at the same application commit. These single-run times are elapsed observations. No timing regression was attributed to the offline diagnostic. [Item 3 automatic](../benchmarks/reports/summary_20261216T161746962568Z.md), [Item 3 assisted](../benchmarks/reports/summary_20261216T162147991712Z.md), [Item 3 before and after](../benchmarks/reports/phase9-item3-comparison.md)

### Per-anchor checkpoints

Each sequence is Phase 8 baseline → Item 1 → Item 2 → Item 3. The two modes use separate projects and reports. A dash is a missing measured contribution. The synthetic case runs only in automatic mode.

| Case | Anchor | Quote | Automatic sequence | Assisted sequence |
| --- | --- | ---: | --- | --- |
| BN NUOC | WC symbols | 10 | 10 → 10 → 10 → 10 | 10 → 10 → 10 → 10 |
| BN NUOC | Basins | 7 | 7 → 7 → 7 → 7 | 7 → 7 → 7 → 7 |
| BN NUOC | Grab rails | 3 | 3 → 3 → 3 → 3 | 3 → 3 → 3 → 3 |
| BN NUOC | Floor drain | 3 | — → — → — → — | — → — → — → — |
| BN DIEN | Basement lights | 60 | — → — → — → — | — → — → — → — |
| BN DIEN | Round downlights | 28 | 28 → 28 → 28 → 28 | 28 → 28 → 28 → 28 |
| BN DIEN | Switches | 36 | 0 → 0 → 34 → 34 | 28 → 28 → 28 → 28 |
| BN DIEN | Sockets | 41 | 11 → 11 → 11 → 11 | 11 → 11 → 11 → 11 |
| BN DIEN | 50 mm tray, m | 1,190.14 | — → — → — → — | — → 351.6724 → 351.6724 → 351.6724 |
| BG | Workshop 3 copper, m | 794 | 663.2976 → 663.2976 → 663.2976 → 663.2976 | 663.2976 → 663.2976 → 663.2976 → 663.2976 |
| BG | Workshop 5 copper, m | 889 | 1,175.5477 → 1,175.5477 → 1,175.5477 → 1,175.5477 | 1,175.5477 → 1,175.5477 → 1,175.5477 → 1,175.5477 |
| BG | Workshop 3 condensate, m | 576 | 586.6461 → 586.6461 → 586.6461 → 586.6461 | 586.6461 → 586.6461 → 586.6461 → 586.6461 |
| BG | Workshop 5 condensate, m | 591 | — → — → — → — | — → — → — → — |
| Synthetic | WC | 2 | 2 → 2 → 2 → 2 | Skipped |
| Synthetic | Pipe, m | 20 | 18 → 18 → 18 → 18 | Skipped |
| Synthetic | Socket | 4 | — → — → — → — | Skipped |

The isolated downgrade rehearsal reached `20261216_0009` with the outline rule table absent inside the transaction. A read-only check after rollback reported `mande_e2e|on|20261216_0010|t`. The live outline decisions used the project/block API. Layer selection passed the fixture tests, and global scope and the new controls were not exercised in a live browser. The test stack was stopped with volumes and evidence intact. The primary database stayed offline. [Downgrade and rollback output](../benchmarks/reports/phase9-migration-rollback.log)

## Phase 9.1 — CAD review and cross-drawing fixture quantities

Phase 9 baseline checkout `d120c77c20dbdfe11ca257684195d1534735482d` ran application commit `2386df009a8e6972291775ef526ae0ba834f9921`. Phase 9.1 was verified at application commit `551f94726c83a1b98d554b937ab5c8ff0f92dafe` on `accuracy/phase-9-1`. The isolated Compose project was `mande_phase4b_e2e_20261216` with database `mande_e2e`. The application sources were mounted into the API and workers. The frontend served a verified copy of the committed source.

| Running service | Tag | Image ID |
| --- | --- | --- |
| API and both Celery workers | `mande-backend:latest` | `sha256:9ee1abfb68ead4726e4131b5d78601423ebcbf6321cfbc9775793f1e483e5f3c` |
| Frontend | `node:20-alpine` | `sha256:fb4cd12c85ee03686f6af5362a0b0d56d50c58a04632e6c0fb8363f609372293` |
| PostgreSQL | `pgvector/pgvector:pg16` | `sha256:484e838076e04939d27d3e176e91c86eea96236126023be8d3059761122e579f` |
| MinIO | `cgr.dev/chainguard/minio:latest` | `sha256:b76ffa2ab2e8ce1e2616995370c6c512c8acca40643f3c4240be6b1a67ae504c` |
| Redis | `redis:7-alpine` | `sha256:7f7d30b7fdd09467bac58198a1f166dd69789d348d4fe859cccb20e0cf287fbe` |

### CAD review and legacy text

The Phase 9 Chrome regression observed two sheet panels and two schedule panels on project open, four sheet panels on the second BN and Vin selections, repeated React key warnings, and four requests to each CAD endpoint per selection. Phase 9.1 puts the two panels under one drawing-specific review block with distinct keys. Chrome verified one sheet panel, one schedule panel, one GET each to `/sheets`, `/cad-schedules` and `/cad-block-rules` per selection, and zero duplicate-key warnings. Intake and quote navigation reused the mounted review. [Chrome assertions](../benchmarks/reports/phase91-chrome-final.txt)

The BN electrical DXF declares `ANSI_1252`, but `_TEL_DIM` uses the `SIMPLEX` and `HZTXT` style. The original bytes of handles `13E6E2` and `13E9CC` round-tripped through Windows-1252 and decoded as GBK to `防爆泛光灯` and `照明配电箱`. The current parser passes those strings through its Vietnamese decoder, and the browser renders that result. Some legacy styles also reference Vietnamese SHX (`vntimeh.shx`, `vns.shx`, `hoatbif.shx`). The existing heuristics only recognize selected TCVN3 and VNI font hints. A targeted fix would retain code-page and STYLE/font/bigfont provenance with raw label text, apply a verified decoder for identified styles, and preserve already-valid Unicode. Text handling was investigation-only.

### Cross-drawing quantities

Drawings expose an editable discipline and a confirmation state. Filename tokens take precedence when they identify a single discipline, followed by included plan captions and content evidence. Project and global block rules can restrict the disciplines allowed to contribute counts. Project BOQ, CAD-backed Work List quantities and workbook exports use the same adjusted quantities. The BOQ retains the original drawing and sheet attribution and displays suppressed quantities.

For repeated family counts on the same floor and workshop, the comparison requires a one-to-one match of retained placements within the existing 20 mm tolerance. While review is pending, the BOQ shows one provisional contribution and export returns 409. The engineer can retain a specific drawing or explicitly retain all. The action is audited. Older drawings without position evidence withhold affected project counts and require recount. An isolated legacy BN project showed 18 withheld rows pending recount. Its export remained gated even with the general override.

The targeted pytest run before implementation had five failures, including absent retained coordinates and unavailable project accounting and domain checks. The final full suite passed 75 tests, the benchmark unit suite passed 10 tests, and `tsc --noEmit --incremental false` passed. Two translated synthetic DXFs with the same WC placements within tolerance contributed nine fixtures after classification and triggered review when unclassified. A separate placement set displaced by 200 mm stayed independent. Live synthetic export returned 409 during review even with the generic override, and the explicit keep-all action exported both WC rows and wrote an audit record. [Live application evidence](../benchmarks/reports/phase91-final-live.json)

| BN combined project family | Phase 9 BOQ quantity | Phase 9.1 BOQ quantity | Workbook rows before → after |
| --- | ---: | ---: | ---: |
| `xb` | 18 (9 DIEN + 9 NUOC) | 9 NUOC, 9 suppressed | 2 → 1 |
| `CHAU333` | 12 (6 DIEN + 6 NUOC) | 6 NUOC, 6 suppressed | 2 → 1 |

The same isolated BN project was recounted on Phase 9.1. The unclassified pair produced eight review groups, including both sanitary families, and export returned 409. The replay applied project-only plumbing classes to the two named families. The remaining six groups were reviewed with one source retained before export. [BN Phase 9 workbook evidence](../benchmarks/reports/phase91-bn-baseline.json), [BN recount, classification and review evidence](../benchmarks/reports/phase91-bn-same-project-final.json)

### Project domain gate and migration

The project gate aggregates recognized M&E entities over all drawings when evidence is available for the complete multi-drawing project. It uses the existing 5% M&E threshold. Drawing-level architecture-share checks still apply independently. The three Vin DXFs had 0 M&E entities out of 78 (1101 MB), 875 (2001 MD), and 52 (3001 MC). Only 2001 MD crossed the individual architecture threshold. Together they yielded 0 of 1,005 and triggered the project `DOMAIN_MISMATCH`. Export returned 409, and the explicit audited override returned 200. [Vin project evidence](../benchmarks/reports/phase91-final-live.json)

Alembic `20261217_0011` adds the optional drawing override and the project review decisions. Upgrade ran only on `mande_e2e`. The downgrade statements removed both additions inside a rolled-back savepoint, and the database remained on `20261217_0011`. The isolated stack retained its data and volumes.

### Benchmark quantities by anchor

Both `python -m benchmarks.run --all` modes completed. All 16 automatic and 13 assisted anchors kept their quantities and statuses from the fresh Phase 9 baseline. Real-case input hashes matched. The synthetic inputs were regenerated with the same manifest and reference quantities. The held-out template had no inputs. The combined BN project above exercises a different scope from these single-drawing dev cases. [Per-anchor statuses and runtime metadata](../benchmarks/reports/phase91-anchor-comparison.md), [Phase 9 automatic](../benchmarks/reports/summary_20261217T163311999518Z.md), [Phase 9 assisted](../benchmarks/reports/summary_20261217T163312000641Z.md), [Phase 9.1 automatic](../benchmarks/reports/summary_20261217T165315526275Z.md), [Phase 9.1 assisted](../benchmarks/reports/summary_20261217T165314209975Z.md)

| Case | Anchor | Quoted | Automatic before → after | Assisted before → after |
| --- | --- | ---: | --- | --- |
| BG | Workshop 3 copper, m | 794 | 663.2976 → 663.2976 | 663.2976 → 663.2976 |
| BG | Workshop 5 copper, m | 889 | 1,175.5477 → 1,175.5477 | 1,175.5477 → 1,175.5477 |
| BG | Workshop 3 condensate, m | 576 | 586.6461 → 586.6461 | 586.6461 → 586.6461 |
| BG | Workshop 5 condensate, m | 591 | Missing → missing | Missing → missing |
| BN DIEN | Basement lights | 60 | Missing → missing | Missing → missing |
| BN DIEN | Round downlights | 28 | 28 → 28 | 28 → 28 |
| BN DIEN | Switches | 36 | 34 → 34 | 28 → 28 |
| BN DIEN | Sockets | 41 | 11 → 11 | 11 → 11 |
| BN DIEN | 50 mm tray, m | 1,190.14 | Missing → missing | 351.6724 → 351.6724 |
| BN NUOC | WC symbols | 10 | 10 → 10 | 10 → 10 |
| BN NUOC | Basins | 7 | 7 → 7 | 7 → 7 |
| BN NUOC | Grab rails | 3 | 3 → 3 | 3 → 3 |
| BN NUOC | Floor drain | 3 | Missing → missing | Missing → missing |
| Synthetic | WC | 2 | 2 → 2 | Skipped |
| Synthetic | Pipe, m | 20 | 18 → 18 | Skipped |
| Synthetic | Socket | 4 | Missing → missing | Skipped |

## Phase 10 — Confirmed CAD links to the Work List

Phase 10 application commit `bfc722a62277a1e7ad766a9d0e8acc26406aff46` was verified on `accuracy/phase-10` from Phase 9.1 `b4c7b42071b2ae80c9d591b73a157b15250deba7`. The isolated Compose project was `mande_phase4b_e2e_20261216` with database `mande_e2e`. The initial BN Chrome and memory confirmations ran at `14fbeb60569984a22e996d499814112a6dfb6c3f`. The BG sheet allocations and final export checks ran at `bfc722a`.

| Running service | Tag | Image ID |
| --- | --- | --- |
| API and both Celery workers | `mande-backend:latest` | `sha256:9ee1abfb68ead4726e4131b5d78601423ebcbf6321cfbc9775793f1e483e5f3c` |
| Frontend | `node:20-alpine` | `sha256:fb4cd12c85ee03686f6af5362a0b0d56d50c58a04632e6c0fb8363f609372293` |
| PostgreSQL | `pgvector/pgvector:pg16` | `sha256:484e838076e04939d27d3e176e91c86eea96236126023be8d3059761122e579f` |

### Work List linking

The Link panel ranks up to three suggestions from either side of the Work List. The deterministic score exposes unit compatibility, normalized Vietnamese terms and sizes, discipline, order-of-magnitude quantity evidence, and mapping memory. The panel shows the unlinked counts and known source value in VND. Engineers can pick another source, reject a pair, sum sources, or review a batch above a chosen threshold before submitting it. Replacing confirmed List or manual quantities requires explicit acknowledgement. The draft shows unconfirmed CAD matches as suggestions and leaves those CAD quantities empty.

Each confirmation stores the project line, drawing, available sheet or schedule evidence, the entered reviewer, quantities, and the CAD review flag. Explicit splits allocate within the measured total. Where the takeoff reconciles by sheet, selected sheets supply the allocation and each selected sheet can contribute once. Numeric splits retain their CAD reference evidence and the engineer's explanation. Changing the underlying measured quantity or source attribution invalidates the confirmation. Final export quantities sum the named CAD source rows through live Excel formulas.

The new Work List mapping memory stores normalized CAD and line signatures with distinct project confirmations. A second synthetic project showed the first project's name and confidence `0.50`, and a confirmed repeat raised it to `0.67`. The initial synthetic bulk previews started with zero links. A threshold of 100 rejected both batches, and the reviewed batches above 20 filled two lines each. On the final commit, a third project showed the two learned suggestions above 50. Its Chrome preview issued zero confirmation POSTs. The named confirmation filled quantities 2 and 18 in 0.790 s from scripted review to readback. [Synthetic bulk and mapping-memory evidence](../benchmarks/reports/phase10-memory-bulk.json), [Final Chrome bulk test](../benchmarks/reports/phase10-chrome-bulk.json)

Alembic `20261218_0012` adds the Work List mapping memory table. Its downgrade dropped the table inside a rolled-back savepoint. The isolated database stayed on `20261218_0012`. The five red tests before the relevant changes reproduced unit alias rejection, absent ranking and confirmation support, and missing sheet allocation attribution. The final verification passed 82 backend tests, 12 benchmark unit tests and `tsc --noEmit --incremental false`.

### Live reference-quote verification

BN DIEN imported 126 rows and BG imported 132 rows from the original reference files. The initial Link panel after resolving package roles showed 82 unlinked BN lines worth 1,745,399,584.68 VND and 104 unlinked BG lines worth 2,624,060,514.19 VND. Preview left the projects without CAD links. Manual overwrite and duplicate-sheet attempts returned 422. The stale-preview attempt returned 409, and a rejected pair stayed out of suggestions. [Initial Work List and negative checks](../benchmarks/reports/phase10-e2e-ready.json)

| Case | Confirmed links | Linked quote value | Linked and quantity-exact quote value | Outcome |
| --- | --- | ---: | ---: | --- |
| BN DIEN | Round downlight 28 and switch candidate 16 | 7,222,826.30 VND | 7,222,826.30 VND | PASS |
| BG | Branch joints 28 on S07 and 32 on S10/S12 | 11,074,560.00 VND | 5,537,280.00 VND | PASS |

BN Chrome took 1.798 s from scripted review to readback, including 1.684 s after submission. The second BN action took 60.6 ms through the API. The BG Chrome allocation saved two lines in 0.697 s from scripted review to readback, including 0.353 s after submission. These are automated timings. [BN Chrome evidence](../benchmarks/reports/phase10-chrome.json), [BG Chrome evidence](../benchmarks/reports/phase10-chrome-bg.json)

LibreOffice Calc `26.8.3.1` ran inside the isolated backend container and cached all four expected quantities with zero formula errors. Editing the BN downlight source from 28 to 29 in a generated workbook updated the quote quantity and changed its line amount from 5,972,340.37 to 6,185,638.24 VND. The accurate-value column tests quantity equality against the imported reference. The isolated database recorded two link audit entries in each project. The human confirmation time, exact product specifications and held-out project performance remain unverified. BG's workshop attribution follows the existing dev sheet evidence. [Exports, cached quantities and edit replay](../benchmarks/reports/phase10-final-live.json)

### Evidence-limited suggestion benchmark

The Phase 9 mapping-gap report documents two high-confidence quote-line links, both from scope-uncertain BN NUOC. They cover four CAD families and 48,934,588.89 VND of documented reference value. BG and BN DIEN have candidate families and proxies with no positive links for scoring. Automatic and assisted suggestion runs used their respective CAD outputs and empty Work List memory. A line hit finds at least one documented contributor. Accurate linked value requires every documented contributor to be present within the tested rank and the resulting quantity to meet the reference tolerance.

| Mode | List top 1 | List top 3 | CAD family top 1 / top 3 | Correctly suggested linked VND, top 1 / top 3 | Linked and accurate VND, top 1 / top 3 |
| --- | ---: | ---: | --- | ---: | ---: |
| Automatic | 1/2 | 1/2 | 0/4 / 0/4 | 33,949,740.74 / 33,949,740.74 | 0 / 0 |
| Assisted | 1/2 | 1/2 | 0/4 / 0/4 | 33,949,740.74 / 33,949,740.74 | 0 / 0 |

The held-out template now accepts verified quote-line references and each contributing drawing, layer and block. Both full CAD benchmark modes completed on `bfc722a`. All 16 automatic and 13 assisted takeoff anchor quantities and statuses matched Phase 9.1. The isolated stack was stopped with its PostgreSQL and MinIO volumes retained. The primary database was untouched. [Automatic suggestions](../benchmarks/reports/phase10-suggestions-auto.json), [Assisted suggestions](../benchmarks/reports/phase10-suggestions-assisted.json), [Automatic takeoff](../benchmarks/reports/summary_20261218T130805423671Z.md), [Assisted takeoff](../benchmarks/reports/summary_20261218T130805421631Z.md)
