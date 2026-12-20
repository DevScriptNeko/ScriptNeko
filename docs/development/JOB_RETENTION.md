# Job payload retention — M05b.3b

2026-09-29. [Jobs OpenAPI1.6](../../schemas/jobs.openapi.json),
[ADR0048](../adr/0048-reviewed-job-retention.md),[reads](JOB_QUERIES.md).

JobRetention solely owns administrative payload compaction. It runs no background
work, adds no second runner/web panel. Current local/team administrator session
required; POST needs CSRF/origin. Service authorization shares the scope/write transaction.

## 1.Review the scope

`GET /api/v1/jobs/retention-scope?days=90`

Days7–3650, default90. Response:

```json
{
  "success": true,
  "days": 90,
  "cutoff": 1782777600,
  "revision": "<64 SHA-256 characters>",
  "jobs": [],
  "count": 0,
  "has_more": false
}
```

jobs contains≤1000 records with id, folder, file_key, state, revision(control_revision),
updated_at: first batch ordered updated_at/ID. has_more means additional candidates
need separate review; count covers only shown batch. Candidates are completed/
cancelled, updated_at strictly before cutoff, no compacted_at. Retired projects/
older file runs included; queued/running/paused/failed/uncertain/export_pending
excluded. Read fetches no payloads, creates no DB plan and mutates nothing.
cutoff=preview time−days×86400.

## 2.Persist intent and approve that same batch

`POST /api/v1/jobs/retention`, exactly:

```json
{
  "operation_id": "1be54ecadeaf4b7cac1699f2355b83f27",
  "days": 90,
  "cutoff": 1782777600,
  "revision": "<revision from reviewed preview>"
}
```

Never generate revision yourself. Save operation_id/entire body before POST.
ID16–128 ASCII letters, digits, underscore/hyphen. Body≤2 KiB, no query. days/cutoff/
revision come from reviewed scope; example dates are illustrative, not executable instructions.

Server selects with the **same cutoff**, compares whole shown-batch SHA-256
including job revisions and compacts only that batch. Time passing never widens
it. Added older candidate, changed revision/state or concurrent compaction yields
409 before writes. Changes outside the first batch do not block an identical
shown scope. cutoff cannot shorten retention relative to current clock; clock
rollback may require new preview.

Compaction, credentials and receipt share one BEGIN IMMEDIATE. Any job/receipt
failure rolls everything back. No partial success/automatic new-batch selection
on conflict; no separate persisted preview-command registration required.

Receipt: success, operation_id, days, cutoff, revision, job_ids, count, compacted_at, replayed.
Identical actor/body replays original with replayed=true after restart/data changes,
still requiring current admin. Different actor/body under same ID gives409.
Empty batches also get durable receipts; later retry cannot select new jobs.

## Removed and retained content

- Job snapshot becomes `{compacted_at}`.
- Batch snapshot becomes `{unit_count, compacted_at}`; result becomes null.
- IDs, states, revisions, counters, attempt metadata remain.
- Editor text, history, TM, outbox/delivery, exports remain.
- Edit/control/submission/pause/retention receipts and pending/completed/interrupted
  start manifests remain unchanged.

Logical SQLite compaction is not secure media erasure; WAL/free pages/old backups
may retain bytes. No VACUUM, source/output deletion or backup deletion. Jobs API
cannot recover removed payloads; use a consistent earlier backup. Details expose compacted_at.

## Errors and client migration

400 body/query/date range;401 credentials;403 role/CSRF;409 changed scope/used ID;
413 body;503 infrastructure without exception content. All no-store. After
timeout/503, retry **identical body**. After409, review new scope and explicitly
create a new command. Missing acknowledgement is no reason to discard local operation_id.

Old `{days,apply}` body rejected; no alias/default apply. Old
adapters/job_retention.compact and http/jobs.py transport removed. Administrative
clients migrate to read→review→command. Persistence adapters own SQL/transactions;
plugins receive neither tables nor runtime factories as public SDK.

## Migration and policy

V18 adds only job_retention_operations; V14–V17/earlier data remain. Tests cover
interrupted DDL, ledger rollback, preserved manifests, re-upgrade, integrity/no downgrade.
Active deployment needs code+data backup; tests do not migrate it.

Receipts/manifests have no TTL: deleting IDs could re-execute old intent.
Future archival needs a separate retry-horizon/tombstone contract. Current
retention bounds large payloads, not whole DB size; never manually delete these tables.

Tests: test_job_retention(local/team), test_jobs, test_job_queries, test_migrations.
Actual V14–V17 receipts replay after compaction; other tables compared before/after.
Same-command races, second-job/receipt rollback, fixed cutoff,1000 limit and revoked
session use isolated data without paid providers.
