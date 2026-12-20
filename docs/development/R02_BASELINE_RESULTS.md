# R02 — historical dashboard progress scale

> **Historical checkpoint — reviewed 27 October 2026.** Dates, versions, counts and acceptance results below describe the original recorded scope. They are preserved as history and do not certify the current package, provider availability or every platform. Where an execution date was not recorded, this review date does not supply one. Use current implementation files and release-specific evidence for present behavior.

2026-10-04, Windows 11/CPython 3.14.3. Extends [large-list acceptance](R02_SCALE_RESULTS.md), which covered new sources. Fresh synthetic directories/DBs; no 20133, private data, paid API, tunnel or production queue. Exact original retained in the maintainer's 2026-10-26 documentation archive.

## Change and contract

Historical progress previously opened three extra transactions per file and mixed snapshots; source hashing allocated 64 MiB even for small files. DashboardRepository.baselines now supplies authorized baseline data in the dashboard's account/project/recipe/job read transaction. Released evidence and documents with durable jobs are excluded. Only sources of completed units with non-NULL targets are read; targets/all dialogue text are not copied. Empty target remains a confirmed translation. Scanner no longer owns separate baseline catalog/per-file DB reads; dashboard/job creation share validation. Source/recipe changes, removed targets or invalid stored source still conflict. Hash chunks are at most 64 KiB; 64 MiB remains the exact bound with +1 byte rejected. No HTTP/SDK/evidence-format change or migration; SQLite remained V31. SQLite snapshots are not atomic with externally edited filesystem data.

## Measurements

Comparable 200-file fixture, two units/file, one confirmed empty target: connections/read 603→2; SELECTs 809→10; cold 4.06→0.18 s; median warm 3.95→0.15 s. Same synthetic content/recipes and real WSGI clients, fresh IDs/DBs. Final benchmark uses canonical initial adoption, real empty-target history/markers and migration capture, not full wizard/migration timing; every file must report pending/50%.

One cold+five warm reads and separate cProfile: 1 project×1000 files/local prepared 21.68 s, cold 0.84 s, warm median/p95 0.64/0.69 s, response 65,382 B. 500 projects×1 file/team prepared 47.92 s, cold 0.70 s, warm 0.57/0.63 s, response 155,134 B. Both use 2 connections/10 SELECT per read. Diagnostic measurements, not SLA; small texts/one confirmed unit, no large job history, multiclient/network load. Separate [8-client HTTPS trial](R02_TEAM_LOAD_RESULTS.md) passed without establishing hours-long sessions.

## Verification and incomplete attempts

Dashboard HTTP**30 PASS** local/team, including 10→60 historical files without query growth, ACL/revocation, concurrent target changes, snapshot consistency, source/recipe/invalid source, job precedence. Queue migration 18 cases: Windows 16 PASS/2 SKIP; both OS cases passed Linux/WSL. Jobs, queue starts, bootstrap, benchmark/source-digest**79 PASS**. Combined: **127 distinct PASS** after Linux completion. Final 6 generator/NULL checks overlap and must not be added again. Chromium**37 PASS**, 2.5 min across six dependent files. Ruff/architecture 323 modules 0 violations/HTTP 142 rules 164 operations 151v1/diff PASS. No full backend/Node/UI repeat after H04. Fixture 20135/20136 mutex/cleanup used; processes stopped.

Evidence: r02-baseline-before/after logs, accepted-files/accepted-projects receipts/profiles, initial/dashboard/dependent/linux/final-targeted logs, UI log/JSON/screenshots. First large r02-baseline-final-files stopped during preparation at 555 documents without measurements/receipt: **not accepted**; data retained. Generator now adopts initial units in one transaction per project rather than reviewing a growing catalog per file; this is QA tooling, not a new production import path. Invalid Playwright project-name invocation retained separately and ran no scenarios. Fresh-output requirement and hashes/measurements/pstats apply to reproduction; passwords/cookies excluded.

## Recorded command examples

```powershell
.venv\Scripts\python.exe tools\benchmark_dashboard.py .artifacts\new-historical-run --projects 1 --files 1000 --runs 6 --profile local --historical
```
