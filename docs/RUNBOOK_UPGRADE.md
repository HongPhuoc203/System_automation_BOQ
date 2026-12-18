# MandE release candidate and upgrade runbook

The release candidate is `accuracy/rc`, tagged locally as `accuracy-rc1`. The merged checkout tested for this runbook is `3a73324ba70ab44d2bf4f39782e82946ffff5d68` and its application commit is `bfc722a62277a1e7ad766a9d0e8acc26406aff46`. The production containers stayed stopped during verification. Rehearsals used new volumes and private Docker networks, and benchmark uploads used `mande_e2e`.

## Quick start for an operator

- Open Docker Desktop and wait for it to show that the engine is running. Open PowerShell in `C:\Users\admin\Documents\MandE`.
- **Start.** On the approved checkout that matches the database revision, run `docker compose -p mande start` for existing containers. Open `http://localhost:3000` once the app is ready. Use `docker compose -p mande ps -a` to check the status. Use `up -d` for initial provisioning or a planned deployment.
- **Stop.** Run `docker compose -p mande stop`. The next start reuses the Docker volumes. Keep `down -v`, volume pruning and backup deletion out of this procedure.
- **Back up.** Use a new dated directory and `scripts/backup_db.ps1` with `-PreserveBackups`. A complete recovery set also contains the MinIO archive, checksums, settings held securely, and the matching app revision. Follow the backup steps below.
- **Find the data.** Compose project `mande` uses `mande_postgres_data` for projects, BOQs, the quote library and mapping memory. `mande_minio_data` holds uploaded and generated CAD objects. `mande_redis_data` holds queue state. The working tree's `docs` and `exports` directories contain local files. The separately named benchmark stack holds development and test data.

## Identify the source before scheduling a cutover

Use Docker metadata to check the expected container and mount. This step works while the services are stopped.

```powershell
docker compose ls -a
docker volume ls
docker compose -p mande ps -a
docker inspect --format '{{.Name}}{{range .Mounts}} {{.Name}} -> {{.Destination}}{{end}}' me_postgres me_minio
```

The expected production data pair on this machine is `mande_postgres_data` → `me_postgres` and `mande_minio_data` → `me_minio`. The PostgreSQL copy contains the quote library and mapping memory, but the projects, drawings, BOQs and work list are empty. If live projects are expected, locate their database or recovery set before scheduling an upgrade. The older local archive and benchmark objects are separate evidence.

## Back up the database and object storage as a set

During a separately approved maintenance window, stop uploads and background jobs, wait for queued work to finish, and stop the frontend, API and both workers. Keep PostgreSQL online for `pg_dump`. Stop MinIO for the cold volume archive. Free enough space for the database dump, a complete MinIO archive, and restored copies. Keep `.env` and credential backups in approved private storage. A PostgreSQL custom dump covers one database. Record required roles, grants, extensions and settings separately for a deployment on a fresh server. [PostgreSQL 16 pg_dump documentation](https://www.postgresql.org/docs/16/app-pgdump.html)

```powershell
$backupSet = Join-Path $PWD.Path ('backups\upgrade-' + (Get-Date -Format yyyyMMdd-HHmmss))
New-Item -ItemType Directory -Path $backupSet -ErrorAction Stop | Out-Null
.\scripts\backup_db.ps1 -ContainerName me_postgres -BackupDir $backupSet -PreserveBackups

$archiveHelper = 'mande-minio-backup-' + (Get-Date -Format yyyyMMdd-HHmmss)
docker run --name $archiveHelper --network none --read-only --entrypoint sh `
  --mount 'type=volume,source=mande_minio_data,target=/source,readonly,volume-nocopy' `
  --mount "type=bind,source=$backupSet,target=/backup" `
  node:20-alpine -ec 'test ! -e /backup/minio-data.tar; tar -cpf /backup/minio-data.tar -C /source .'
if ($LASTEXITCODE) { throw 'MinIO archive failed' }
Get-ChildItem -LiteralPath $backupSet -File | Get-FileHash -Algorithm SHA256
```

Save the digest output with this recovery set. Confirm which container supplied the dump and record the MinIO source volume before restoring. Keep existing backup sets. The archive preserves the MinIO data directory and its internal metadata. Restore it with the verified MinIO image and matching credentials. [Docker volume mounts and backup](https://docs.docker.com/engine/storage/volumes/)

## Verify a scratch restore

Provision a fresh, private PostgreSQL 16 instance using the recorded `pgvector/pgvector:pg16` image. Use its own volume, role and empty database. The commands below assume `$ScratchContainer`, `$ScratchRole`, `$ScratchDb` and `$DumpPath` identify that instance and the new dump. Check the container's mount and `current_database()` before restoring.

```powershell
docker inspect --format '{{.Name}}{{range .Mounts}} {{.Name}}{{end}}' $ScratchContainer
docker exec $ScratchContainer psql -XAt -U $ScratchRole -d $ScratchDb -c 'select current_database()'
docker cp $DumpPath "${ScratchContainer}:/tmp/rc-backup.dump"
docker exec $ScratchContainer pg_restore --single-transaction --exit-on-error `
  --no-owner --no-privileges -U $ScratchRole -d $ScratchDb /tmp/rc-backup.dump
if ($LASTEXITCODE) { throw 'Scratch restore failed' }
```

Restore the MinIO archive into a separate, empty volume with a helper. Mount the archive directory read-only and the new volume at `/restore`, then run `tar -xpf /backup/minio-data.tar -C /restore`. Compare per-file SHA-256 sums to the source copy. Start a private MinIO instance on the restored volume, list the bucket totals, and verify the source object of any planned recount sample. Check the database revision and compare the six business counts shown in the verification table. Use a fresh instance for retry after a failed restore. [PostgreSQL 16 pg_restore documentation](https://www.postgresql.org/docs/16/app-pgrestore.html)

## Review and run the schema upgrade

The confirmed starting revision is `20261210_0003`. The release head is `20261218_0012`. Check the actual revision immediately before any future cutover. If it differs, generate a new preview and rehearse that range on a new restore.

| Order | Revision | What it changes |
| ---: | --- | --- |
| 1 | `20261213_0004` | Drawing units, CAD warnings and export override audit |
| 2 | `20261215_0005` | BOQ manual-edit flags, duplicate protection and archive, drawing content hashes |
| 3 | `20261216_0006` | Sheet regions, BOQ sheet breakdowns and block rules |
| 4 | `20261216_0007` | Sheet confirmation geometry, scale and inferred floors |
| 5 | `20261216_0008` | Route choices and CAD quantity audit |
| 6 | `20261216_0009` | CAD schedules and BOQ schedule links |
| 7 | `20261216_0010` | Outline measurement rules |
| 8 | `20261217_0011` | Drawing discipline and cross-drawing review decisions |
| 9 | `20261218_0012` | Work List mapping memory |

From `backend`, generate the preview without connecting to a database. [Alembic offline SQL documentation](https://alembic.sqlalchemy.org/en/latest/offline.html)

```powershell
..\.venv\Scripts\python.exe -m alembic upgrade 20261210_0003:20261218_0012 --sql
```

The reviewed preview includes the duplicate preflight in `0005`. Conflicting protected BOQ rows or a linked duplicate halt that migration. Resolve such cases on a scratch restore, with the relevant engineer, before rescheduling. The checked-in SQL uses the generated statements with trailing whitespace trimmed. Its SHA-256 with LF line endings is `72bab220b155f83bc47ef3a0b7684a42ed58d722b9562e17b722121479e640ff`. [Exact SQL preview](upgrade/upgrade-20261210_0003-to-20261218_0012.sql)

For a future approved cutover, first pin the release checkout and images, verify the fresh paired restore, and keep the API, workers and uploads paused. Confirm that `DATABASE_URL_SYNC` targets the intended PostgreSQL service and database. The tested backend uses the `postgresql+psycopg` SQLAlchemy driver for migrations. From the pinned release checkout, the Compose migration commands are:

```powershell
docker compose -p mande run -T --no-deps backend alembic current
docker compose -p mande run -T --no-deps backend alembic upgrade 20261218_0012
docker compose -p mande run -T --no-deps backend alembic current
```

Run each step individually and inspect its exit status. Verify revision, counts, and MinIO access. Start the approved API and workers, then verify project and Work List reads before opening the frontend to users. Keep the pre-upgrade recovery set available until the engineer approves the release.

For the observed database and 239 MB MinIO archive, budget **5–10 minutes of downtime** once the release images are staged and the queues are drained. The scratch dump took 1.14 s, restore 0.73 s, migration 1.84 s, and the MinIO archive, restore and checksum comparison 10.83 s. The estimate includes service restarts and operator checks. Recount and engineering review take additional time. Re-estimate for a live database with drawings or a larger object store, and include the queue drain if users must stop work before it starts.

## Recount and review after upgrade

Older drawings may lack retained per-position geometry. When a family appears across drawings and the comparison lacks evidence, the project BOQ withholds affected counts and blocks final export. Recount the impacted drawings before quoting from them. In the UI, open **Tờ bản vẽ** and choose **Tính lại**. The equivalent API action is `PATCH /api/v1/drawings/{id}/sheets` with `[]` to keep the existing sheet selections. Wait for `CALCULATED` with the recount flag cleared.

Pilot one project first. Before and after each batch, compare stored and effective BOQ quantities, suppressed counts, reviewed sheet scope, manual quantities, schedule links and Work List decisions. Resolve cross-drawing review groups, then reconfirm Work List links whose source quantity or sheet evidence changed. Re-export approved quotes from the new results. Drawings with missing source objects need recovery or an engineer's verified replacement before recount.

## Rollback

Stop writes and preserve the upgraded database and MinIO volumes for investigation. A schema downgrade runs migration downgrade operations. It leaves quantities already recalculated by the app in place, and it can drop newer review and mapping metadata. Recover the pre-upgrade quantities by restoring the frozen PostgreSQL dump and matching MinIO archive into fresh volumes.

Bring up the previous schema-compatible checkout and image versions with those restored volumes. On a separate private instance first, verify revision, business counts, and access to the drawings and quote library. When approved, point the production Compose volume keys `postgres_data` and `minio_data` to the verified restored volumes using an explicit override, then smoke-test before reopening writes. The fixed `me_*` container names and ports require the old and replacement production stacks to run at separate times. Preserve both sets of volumes. Record any writes accepted after cutover and reconcile them separately before reopening.

## Release checks

All requested accuracy branches were already ancestors of `accuracy/phase-10`. The ancestry and fast-forward-only checks covered Phase 3 `86895db`, 4B `6d0d1ee`, 4C `23f3fe7`, 5 `178745c`, 6 `f7bf24d`, 7 `ef0d9f6`, 8 `ee5a00f`, 9 `d120c77`, 9.1 `b4c7b42` and 10 `3a73324`. There were zero conflicts and no resolutions to apply.

- Backend pytest passed 82 tests with 253 warnings. Benchmark unit tests passed 12 tests. Frontend `tsc --noEmit` exited 0.
- Automatic benchmarks completed BG, BN DIEN, BN NUOC and the synthetic case. All 16 anchor quantities and statuses matched the Phase 10 baseline. [Automatic benchmark results](../benchmarks/reports/summary_20261218T140537390184Z.md)
- Assisted benchmarks completed BG, BN DIEN and BN NUOC. All 13 anchor quantities and statuses matched the Phase 10 baseline. The coverage below measures matched known quote value. The dev cases are evidence-limited, and the held-out template still needs inputs. [Assisted benchmark results](../benchmarks/reports/summary_20261218T140615348154Z.md)

| Case | Auto matched lines | Auto matched value | Assisted matched lines | Assisted matched value |
| --- | ---: | ---: | ---: | ---: |
| BG CN1 2F | 23/104 | 28.58% | 23/104 | 28.58% |
| BN DIEN | 8/82 | 0.96% | 9/82 | 11.69% |
| BN NUOC | 4/75 | 30.91% | 4/75 | 30.91% |
| Synthetic self-test | 2/5 | 70.59% | — | — |

The image IDs below identify the containers used for verification. The API and both workers ran the same backend image with the tested application sources mounted. The frontend check ran locally.

| Service or helper | Image tag | Image ID |
| --- | --- | --- |
| API, CAD worker, AI worker | `mande-backend:latest` | `sha256:9ee1abfb68ead4726e4131b5d78601423ebcbf6321cfbc9775793f1e483e5f3c` |
| PostgreSQL | `pgvector/pgvector:pg16` | `sha256:484e838076e04939d27d3e176e91c86eea96236126023be8d3059761122e579f` |
| MinIO | `cgr.dev/chainguard/minio:latest` | `sha256:b76ffa2ab2e8ce1e2616995370c6c512c8acca40643f3c4240be6b1a67ae504c` |
| Redis | `redis:7-alpine` | `sha256:7f7d30b7fdd09467bac58198a1f166dd69789d348d4fe859cccb20e0cf287fbe` |
| Read-only copy and archive helper | `node:20-alpine` | `sha256:fb4cd12c85ee03686f6af5362a0b0d56d50c58a04632e6c0fb8363f609372293` |

## Volume census and restore proof

Docker listed Compose projects `mande` and `mande_phase4b_e2e_20261216`. Candidate source volumes were mounted read-only with `volume-nocopy` in an isolated copy helper. PostgreSQL and MinIO started on the resulting copies. The `postgres` maintenance databases had no MandE schema. A dash in the table means the relevant column or table was absent at that revision. [Local Docker and volume inventory](../benchmarks/reports/rc/inventory.json)

| PostgreSQL volume or restore | Database | Alembic revision | Projects | Drawings | BOQ rows | Work List lines | Historical quote items | MappingMemory | Work List memory |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `mande_postgres_data` copy | `me_boq_db` | `20261210_0003` | 0 | 0 | 0 | 0 | 451 | 1 | — |
| `mande_phase4b_e2e_20261216_source_pg` copy | `mande_e2e` | `20261218_0012` | 120 | 134 | 2,851 | 274 | 451 | 75 | 5 |
| Same test volume, inherited database | `me_boq_db` | `20261210_0003` | 0 | 0 | 0 | 0 | 451 | 1 | — |
| Scratch dump restore | `mande_rc_restore` | `20261210_0003` | 0 | 0 | 0 | 0 | 451 | 1 | — |
| Scratch restore after upgrade | `mande_rc_restore` | `20261218_0012` | 0 | 0 | 0 | 0 | 451 | 1 | 0 |
| December 8 local archive restore | `mande_rc_historical` | `20261207_0001` | 2 | 2 | 20 | — | 0 | 0 | — |

| Other original volume | Role and evidence |
| --- | --- |
| `mande_minio_data` | Production-labelled. `me-cad-assets` had 32 objects and 238,485,769 bytes. The drawing prefix held 29 objects, and the KB prefix held three. |
| `mande_phase4b_e2e_20261216_e2e_minio` | Isolated. `mande-phase4b-e2e` had 394 objects and 4,699,910,968 bytes before the test recount. |
| `mande_redis_data` | Production queue and cache. |
| `93e6f1d13957a582f212a9be2065b6991318d1de67c1a8d41d7285e101841704` | Anonymous volume attached to the isolated Redis. |
| `f78e073f89c04c02e463144354dcb305c70757b1fc883e58589793c684649108` | Anonymous PostgreSQL mount attached to the earlier LibreOffice check. The copy had no `PG_VERSION` or initialized database. |

The new recovery set is local under `backups/mande-rc-8d1dd49e/`. The dump `me_boq_db_20261218_210456_972.dump` is 3,565,326 bytes and has SHA-256 `8842e5e553d7eca21669e925479f227586cfe7b470c754aa71f5b839c7b1c3ca`. The `minio-data.tar` is 238,787,584 bytes and has SHA-256 `cb7e8b4dfe56513933855a4ab174503286ee42284883aafb24ba09668be24d4f`. Transactional PostgreSQL restore matched the business counts and row hashes for populated quote and memory tables. Those hashes also matched after migration when compared on the original columns. The MinIO restore matched the file checksum inventory and listed the restored bucket successfully. The RC API returned HTTP 200 for `/health`, `/api/v1/projects` (0 projects) and `/api/v1/kb/quotes` (3 quote headers) against the upgraded restore. [Local restore evidence](../benchmarks/reports/rc/rehearsal.json) · [Local API evidence](../benchmarks/reports/rc/primary-copy-api-smoke.json)

## Recount rehearsal results

The production-labelled database had zero drawings. The December 8 database archive and the BN test database supplied the following separate sample results.

The December 8 archive upgraded from `20261207_0001` to `20261218_0012` on scratch. Both `test_me_complex.dxf` sources opened from restored MinIO. The two recounts each took about 2.5 s. The 20 stored BOQ quantities stayed the same. The two `KT_TUONG` rows kept stored quantity 68 and changed from visible to hidden. The affected drawing IDs start with `b0984f4b` and `07ad1101`. [Archive row changes](../benchmarks/reports/rc/archive-sample.csv)

The isolated BN project retained 64 stored BOQ rows and their quantities. Retained positions increased from 0 to 40. Nine `CAD_RECOUNT_REQUIRED` groups cleared, and eight `REPEATED_ACROSS_DRAWINGS` groups were flagged. DIEN finished in 9.05 s and NUOC in 12.12 s. All ten effective quantity changes below still had a review flag. [BN row changes](../benchmarks/reports/rc/sample-recount.csv)

| Drawing | Block | Stored before and after | Effective before → after |
| --- | --- | ---: | ---: |
| DIEN | `$0$A$C5D037A5A` | 2 | 0 → 2 |
| DIEN | `CHAU333` | 6 | 0 → 6 |
| DIEN | `LONG - PVT` | 1 | 0 → 1 |
| DIEN | `MB DH 4T TC 220 co dien$0$4.ve sinh$0$Handicapped - symbol` | 1 | 0 → 1 |
| DIEN | `MB DH 4T TC 220 co dien$0$A$C744832C0` | 1 | 0 → 1 |
| DIEN | `MB DH 4T TC 220 co dien$0$XI` | 1 | 0 → 1 |
| DIEN | `TAY VIN INOX KTKTKT` | 1 | 0 → 1 |
| DIEN | `TNNN` | 4 | 0 → 4 |
| DIEN | `xb` | 9 | 0 → 9 |
| NUOC | `$0$A$C5D037A5A` | 1 | 0 → 1 |

The rehearsal did not establish where any missing active project records live, what a live production recount would change, or how long a production cutover would take. The rehearsal instances and benchmark services were stopped with their volumes, backups and logs preserved. Local evidence links point to files retained in the workspace.
