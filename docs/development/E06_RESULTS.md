# E06 — durable translation and events

> **Historical checkpoint — reviewed 27 October 2026.** Dates, versions, counts and acceptance results below describe the original recorded scope. They are preserved as history and do not certify the current package, provider availability or every platform. Where an execution date was not recorded, this review date does not supply one. Use current implementation files and release-specific evidence for present behavior.


Historical acceptance: E06.1–E06.5 **done**, gate met 2026-09-12. Exact original retained in the maintainer's 2026-10-26 documentation archive.

## Delivered scope

V5 Job/Batch/Attempt state, snapshots of source/settings/provider, active-document index, claim/lease, crash recovery, bounded executor and lifecycle. Dispatch/received/apply are separate; batch writes include revision checks/history. Durable retries/backoff, pause/cancel and explicit uncertain-cost approval are supported. Active routes and synchronous facade use the queue; UI reads DB and distinguishes queued, uncertain and export-pending work. Mobile translator rows were compacted. Outbox acknowledgements/backoff are per receiver; identical export retries reuse artifacts and plugin failures do not block editing/export. Logs contain IDs/codes rather than content; stored-result access and terminal-payload retention are explicit. Direct Discord calls left the runner. JOBS, ADR 0007, Jobs OpenAPI, PLUGINS, EDITS and DATA_MODEL changed together.

## Recorded evidence

Fresh installation: 253 files, 47 locked packages, Unicode/spaces path. Full regression: **242 Python, 241 PASS, 1 Windows-symlink-privilege skip**, 174.120 s, e06-final-restored-tests.log. After a final job-creation idempotency race fix, **19 queue tests PASS**, 41.356 s, e06-final-jobs.log; the whole regression was not rerun after that narrow fix. All 253 source files matched byte-for-byte before report finalization. Earlier restored trial: 241 tests PASS with 1 skip, e06-restored-tests.log. Final checkpoint: e06-complete-source.zip; installation: e06-final-install.log.

Node 11 PASS, e06-node.log; Chromium 8 PASS 35.2 s, e06-ui-gate.log. Actual mobile controls covered reload, cost refusal/approval, row width and action availability; 390 px light/dark screenshots were reviewed. Ruff/dependency checks: 78 modules, 0 violations; 6 plugin manifests/setup and 2 native themes PASS. No new dependencies or lockfile changes. Commands included locked sync, full unittest/test_jobs, pnpm tests, ruff and architecture/plugin/theme validators. Mock plugin/TM failures were expected; test processes stopped.

Real child processes used os._exit(27/28) during requests and after result storage. Reopening the same synthetic DB left uncertain attempts awaiting approval; received results did not call the provider again. Tests covered concurrent claims, expired ownership, bounded retry, timeout, cancel/pause during API calls, manual-edit conflict, source/recipe changes, revoked roles, secret-free snapshots, receiver failure, export idempotency, retention and response schemas.

## Limits and handoff

No paid API, Discord, Cloudflare, game, active 20133 or private-data access. Fixtures used separate directories/20135–20136. Linux/remote CI and interactive in-game overlay were not run. One process owns a data directory. Leases remove stale write authority but do not kill arbitrary plugins. No exactly-once external billing or transaction with another file editor is guaranteed. Receivers must deduplicate event IDs; only classified failures retry automatically, uncertainty requires user choice. Retention previews/deletes terminal payloads, not history/receipts/import plans/artifacts; full backup/retention remained E10. Legacy output-only state must first use E05 preview import; runner does not update/delete .progress/.done. Back up and trial V5 migration; startup continues approved queued jobs, so pause them before shutdown when needed. V4 rollback requires matching code/data restore. Next: E07.1 public SDK/host services.
