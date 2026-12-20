# R02/F01.1 and F06.1 — dashboard and translator scale

> **Historical checkpoint — reviewed 27 October 2026.** Dates, versions, counts and acceptance results below describe the original recorded scope. They are preserved as history and do not certify the current package, provider availability or every platform. Where an execution date was not recorded, this review date does not supply one. Use current implementation files and release-specific evidence for present behavior.

2026-10-03, Windows 11, CPython 3.14.3, Playwright 1.63.0. New synthetic DBs/directories/loopback fixtures, no 20133/private project/paid provider/public tunnel. R02 subset, not whole phone/team/release acceptance. [Historical-baseline follow-up](R02_BASELINE_RESULTS.md), 2026-10-04, supersedes the older scanner measurements below. Exact original retained in the maintainer's 2026-10-26 documentation archive.

## Fixed costs

Dashboard now reads recipe selections in one authorized project transaction rather than two DB reads/file; only visible projects/selections reach shared ProjectRecipes.match_file matching. Shared cache cleanup scans once across visible projects, preserving other actors' entries; recipe hash once/object, default provider once/snapshot. GenericFileTemplate.read now streams≤64 KiB instead of allocating 64 MiB for small files, retaining EOF/exact 64 MiB/+1-byte and multibyte validation. Matching cache retains current path/mtime/size/candidate classification, not every mtime; size-with-same-mtime or same-name recipe replacement invalidates it, as does catalog reload. After reauthentication/API read, unchanged projections retain DOM, selection, scroll; translator compares its project, dashboard also draft/language, and expansions synchronize independently. Changed data still updates command targets by ID. No HTTP/SDK/schema migration; SQLite V31. Filesystem still scanned; no watcher/DOM virtualization.

## Measurements

Comparable before→after: 500 projects×1 file, cold 16.88→1.88 s, warm median 3.23→0.63 s; 1 project×1000 files, cold 32.02→2.84 s, warm 5.86→0.61 s. Same one-off probe/files/configuration with an extra empty installation tab, two warm reads. Reproducible benchmark uses real WSGI login/HTTP, new workspace, no listener/workers, and receipts with timings/query counts/environment/source hashes plus pstats.

Final one-cold/five-warm fresh runs: 2000 projects×1 file/team, cold 8.02 s, warm median/p95 2.37/2.44 s, response 618,134 B; 1 project×3000 files/local, cold 8.64 s, warm 1.65/1.75 s, response 192,382 B. Every read 3 DB connections/9 SELECT. No historical baselines/large job history; not every migrated project's budget or an SLA/CI timing threshold. WSGI excludes TLS/transfer/team behavior.

Large UI held 2000 projects and 3000-file project; three engines tested search, expand, refresh, select-all, unselect last, indeterminate and correct preview at 390/1280 px. renderProjects function medians before→after stable-DOM skip (Chromium/Firefox/WebKit): dashboard 563→9/1286→7/1208→3 ms; translator 349→6/646→4/717→2 ms. These are function timings, not response/frame times. First DOM build, large selection/layout remain expensive; reads still take seconds. No physical-phone smoothness claim.

## Tests, failures and limits

Dependent Windows 100 cases: 98 PASS, 2 filesystem SKIP; both completed Linux/WSL PASS. Formats 27 PASS; recipe-selector rerun 11 overlaps. **127 distinct backend PASS** after Linux completion. Large lists 6 PASS/three engines; dependent Chromium 37 PASS. Initial dependent run 35 PASS/2 expansion failures; local-state sync fixed and full scope rerun. Added stable DOM/expansion/status/language test 3 PASS across engines. Initial shared-fixture state error corrected by explicitly setting active and checking behavior rather than requiring DOM replacement on status change.

Architecture 323/0, HTTP 142 rules/164 operations/151v1/0 errors, Ruff/diff PASS. Full backend/Node/551 UI not repeated. New-directory/bounded-input enforcement tested before creation; large UI is explicit separate gate with whole-run/cleanup mutex. Before/accepted/backend/Linux/UI timing/JSON logs retained, including failed runs and final r02-scale-state case. Representative large imported projects/baseline/job histories, actual-execution ETA, long sessions, physical phones and concurrent users remain open; [functional matrix](FUNCTIONAL_ACCEPTANCE.md) remains partial.

## Recorded command examples

```text
python tools/benchmark_dashboard.py .artifacts/my-new-scale --projects 2000 --files 1 --runs 6 --profile team
python tools/benchmark_dashboard.py .artifacts/my-new-files --projects 1 --files 3000 --runs 6
pnpm exec playwright test --config tools/dashboard_scale.config.cjs --browser=all
```
