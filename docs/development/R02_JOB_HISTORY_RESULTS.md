# R02 — large job history and dashboard projection

> **Historical checkpoint — reviewed 27 October 2026.** Dates, versions, counts and acceptance results below describe the original recorded scope. They are preserved as history and do not certify the current package, provider availability or every platform. Where an execution date was not recorded, this review date does not supply one. Use current implementation files and release-specific evidence for present behavior.

2026-10-04: **PASS within the recorded scope**. Fresh synthetic Windows 11 x64/Python 3.14.3 local/team installations: 100 documents ×100 runs ×20 units, 10,000 jobs, 10,000 batches, 100 attempts and 2,000 actual offline-translation history records. No user data or paid models. Exact original retained in the maintainer's 2026-10-26 documentation archive.

## Fixed projection

Dashboard previously materialized every latest-job summary, including detached terminal history and inaccessible projects, before Python filtering. The 9,900 detached jobs have no document_id and should not materialize for 100 current documents. Authorized project scope now enters SQL first; dashboard selects only document-bound jobs. One bound JSON parameter supports project catalogs exceeding SQLite parameter limits without interpolating IDs. SDK host.jobs.list also passes current project ID to its repository; authorized detached history remains available. Paginated HTTP Jobs/archive-by-ID retain history. Public DTOs, endpoints, SDK API 2 and SQLite V31 unchanged. Focused regressions previously materialized 62 summaries instead of 1 for dashboard and 62 instead of 2 for SDK; corrected scopes/archive access pass.

## Real synthetic benchmark

The new-directory-only generator publishes jobs through canonical services, cancels old jobs before dispatch and actually runs latest jobs through Workbench, checking exact DEMO: targets. It does not fake completion counters/provider responses. Detached fixture mode removes only unused QA documents after cancellation, retaining job FK evidence and creating new IDs for later same-file-key translations; not a new production delete API. Real WSGI session/CSRF checks dashboard, lists, details, explicit results and oldest cancelled job. All pages verified: 100 current positions normally; 10,000 positions/100 pages detached, no omissions/duplicates or stolen document IDs. quick_check/foreign_key_check PASS.

Warm medians in seconds (local attached /team detached before /team detached after): dashboard 0.1008/0.3338/0.0736; first Jobs page 0.0289/0.0761/0.0679; latest detail 0.0126/0.0136/0.0107; explicit results 0.0169/0.0160/0.0108; archive detail 0.0173/0.0135/0.0115. Each read uses 2 DB connections; SELECT counts respectively 9/7/8/11/8. Dashboard≈28 KiB; 50-job page≈21–23 KiB, no full-history payload loading. Seed times 155.77/150.31/122.85 s. Before-run overlapped HTTPS load, so whole cross-run differences cannot be attributed to the fix. Controlled same-DB alternating projection: 10,000→100 summaries, median 0.5013→0.1154 s, identical 27,693-byte response, after one warm-up/six trials each. Old projection existed only in diagnostics, not runtime compatibility. UI tests also loaded the host.

## Verification and limits

**131 distinct backend PASS**: dashboard 32, SDK 11, JobQueries 20, jobs 28, generator 3, team tools 7, access 11, bootstrap 13, new author 6. **42 UI PASS, no skips**: 14 dashboard/jobs/control scenarios ×3 engines. V31 release smoke PASS: offline translation→edit→export→paired backup→upgrade→restore, identity/settings preserved. Linux/WSL6 overlapping tests PASS(generator 3, scope 2, SDK 1), not added to 131. Full H04/unrelated suites not repeated. Generator bounds: 1–1000 files, 2–500 jobs/file, total≤10,000,1–500 units, 2–50 reads; existing destinations rejected. This measures metadata/pages, not 10,000 expensive translations.

Private local/detached-before/detached-after receipts each bind 989 source hashes; controlled comparison, scope/UI/release-smoke logs and earlier failures retained. Provider changes have separate [acceptance](PROVIDER_DEFAULTS.md). Linux used reviewed server 3.14.3/current source. No representative private projects, large retained AI payloads, paid providers or months-long operation. This is a subset, not complete [E11.1](FUNCTIONAL_ACCEPTANCE.md).20133 unchanged; fixtures and 20135/20136 stopped.

## Recorded command examples

```powershell
.venv/Scripts/python.exe tools/benchmark_job_history.py `
  .artifacts/new-job-history --files 100 --jobs 100 --units 20 --runs 5
.venv/Scripts/python.exe tools/benchmark_job_history.py `
  .artifacts/new-detached-history --profile team --detached
.venv/Scripts/python.exe -m unittest discover -s tests -p test_job_history_benchmark.py
```
