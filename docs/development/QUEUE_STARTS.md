# Project start, global start and dry-run

06.10.2026. [Jobs OpenAPI 1.8](../../schemas/jobs.openapi.json),
[ADR 0047](../adr/0047-resumable-queue-start.md), [pausing](QUEUE_CONTROLS.md).

Dashboard/translator share `queue-starts.js`.
In V3, a card's primary action starts one project. Global operations/dry-run
are additional tools in the translation-operations menu.
Old `/start` and `LegacyWeb._queue_file` were removed without aliases. The
“Check queue” button beside start invokes local dry-run.

## Contract

POST `/api/v1/job-queue/start` accepts a global command:

```json
{"operation_id":"410db4ce91734f939b5448ee0681f569"}
```

Optional `project_id` (32 lowercase hex characters) selects exactly one
active project. Neither folder nor name identifies the target. A missing or
retired project yields 404; existing paused/draft yields 409 before scanning.
`project_id: null` is rejected; global scope means omitting the field.

```json
{"operation_id":"410db4ce91734f939b5448ee0681f569","project_id":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"}
```

Operation ID binds administrator and immutable scope. Changing project_id
or global↔project yields 409 even after operation completion. The receipt
contains `project_id`: target ID or null for global scope. Replay
selects no new target and still checks current administrator session.

Operation ID: 16–128 ASCII letters, digits, `_`, `-`. Current administrator session
and CSRF/origin are required in local/team; no query; body up to 1 KiB, no-store.
The first POST stores a manifest without creating jobs. Later POSTs with the
same ID process **at most one item**. This is an explicit continuation protocol,
not a repeat of the entire scan. The client continues after a valid ACK; after
timeout/unknown outcome it awaits explicit retry of the same ID.

Result: `success`, `operation_id`, `project_id`, `state` (pending/completed/interrupted),
`total`, `pending`, `started`, `skipped`, `rejected`, `errors`. Item counters
sum to total. errors contains the first 100 rejected
files `{project_id,folder,file_key,code}`; code is input/changed without exception text.
A terminal result does not change on later POSTs. Interrupted may
have unfinished pending items; retry does not restart them.

Known per-file errors finish only that item as rejected. Infrastructure
failure yields 503 and leaves the item retryable. Previously
committed jobs may already execute in the existing runner. 401/403 does not
undo earlier items. The client **does not automatically delete** the start ID
after such errors. 400 means invalid body; 409 means another actor's ID or
project/fence change during the first scan; 413 means body/scope limit.

## Selection and consistency

One selected active project or all active projects; exact source keys from ProjectSources/file_catalog.
Excludes output/output2, metadata and catalog-excluded directories.
No job → create; paused → resume. Other states are skipped, including
uncertain/failed/completed/cancelled. Global start does not reset jobs
or replace renewed-provider-cost confirmation.

The manifest persists project/document IDs (null before first import),
folder/key, metadata/source hashes and predecessor
ID/revision. New files do not expand an ongoing operation.
Source, project, document or job changes before a step yield rejected/changed.
Configuration secrets/document text are not persisted. At most
10000 manifest items; source up to 64 MiB. Scope overflow publishes no
partial manifest; individual-file start can be used instead.

Global start skips files with fully confirmed initial state in SQLite.
Adoption conflict yields rejected/input; partial initial state skips only confirmed
units when creating the job. Disk markers do not affect the live queue.
[One-time migration and report](QUEUE_MIGRATION.md). An empty file supported by
the selected recipe is skipped. Unrecognized structure (for example, empty JSON
not matched to a recipe) is rejected/input—without
guessing a recipe or invoking a model.

Context, recipe and configuration are prepared for each file
in its step, not frozen installation-wide for the whole operation.
JobPreparation checks them again before publication. Every published
job retains its own snapshot; resume preserves the previous snapshot.

## Transactions, stop and recovery

Scanning/parsing occur outside the write transaction. Authorization is
repeated before writing. One step atomically saves import/job or
resume plus the item result. A savepoint rolls back partial import before recording
item rejection. A result-write failure also rolls back the job. Two concurrent steps
for the same item publish it only once.

V17 adds queue_start_operations, queue_start_items and queue_start_fence.
V34 adds immutable operation project_id and separate project fences.
All historical receipts remain global (project_id=null), including
empty and single-project receipts. Migration changes neither items nor jobs.
Scoped pause interrupts a project manifest; in global manifests,
it rejects only that project's pending items as changed, allowing others
to continue. Its fence blocks a delayed scan of that project and a global scan,
without blocking another project's scan.
Global pause covers pending manifests/jobs in one transaction.
It also advances the fence, preventing a start still scanning sources from publishing
a manifest after stop. A preparing file checks operation state before
publication. Start is not another runner—it only creates/resumes existing
Jobs. It calls no providers within the HTTP request.

Server restart does not continue manifests automatically. Previously queued
jobs retain existing runner rules. The dashboard shows a pending manifest
as an active operation even before the first job, enabling global Stop.
An administrator can interrupt another administrator's manifest; continuing a specific
operation_id requires its original actor and current administrative access.

The browser persists the ID before the first POST in installation/account sessionStorage.
Owner comes from `BrowserScope.account(document)`, key from
`BrowserScope.key(scope, 'queue-start', 1)`. `scoped-draft-store.js` writes
`{version:1, scope, records:{start:{kind:"queue_start", command:{operation_id}}}}`.
The client also requires scope in `createClient({api,storage,key,scope})`.
A project command additionally stores `command.project_id` in the same envelope.
`client.run(projectId)` starts/retries only that target. Calling
with another ID during a retained/in-flight command rejects scope_changed without
transport. `client.run()` retries retained scope; only an empty
envelope selects global start. ACK must have exactly matching
operation_id and project_id. Types: [queue-starts.d.ts](../queue-starts.d.ts).
UI `run(projectId)` returns a confirmed receipt or null on error;
`hasPending()` checks any command, `hasPending(projectId)` only that
project, `busy()` any transport. A panel inside `.v3-main` describes the target.
The client validates the whole envelope and exact command-field set, without compatibility aliases.
An unrelated/damaged record stays blocked and preserved. Historical keys
without installation are neither read, deleted nor imported automatically.
Every step compares/persists the same command before transport; storage
changes stop continuation. First-write failure retains the original ID
in memory, blocks POST and prevents later actions replacing the operation.
Failed cleanup after terminal ACK retains the ID for terminal replay.
Acknowledgement writes an empty envelope instead of deleting the storage baseline.
Reload shows a continuation panel without automatic submission. Global
Stop stays available during start. Discarding a local ID neither undoes
jobs nor cancels a manifest; use Stop to interrupt it. Losing the entire tab/
storage requires checking state and stopping an orphaned manifest before
another start. A new start after Stop is a separate explicit operation.

## Dry-run

POST `/api/v1/job-queue/preview`, body `{}` for all active
projects or `{"project_id":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"}` for
one active project; the same credentials/CSRF/limits apply.

The client grants preview and one global-start step 120 seconds:
file discovery/parsing across the entire project collection may
exceed the standard 30-second read timeout. Timeout
shows an error, unlocks the button and permits manual read retry; it starts
neither jobs nor automatic retries. Start timeout retains operation_id for
explicit continuation; Stop can still interrupt its manifest. Other API
request timeouts are not extended.
Returns `{success,project_id,total,units,files}`; each file has folder, file_key, action,
units, code and ready/empty/rejected status. This previews current candidates,
**not a reservation of future scope**. The UI shows the first 100 rows;
counters cover everything. Preview failure does not start translation.

Preview uses only sources/parsers. It prepares no provider request,
needs no provider key, imports no entries and creates neither manifest,
jobs, history nor TM. After I/O it rechecks actor, projects and jobs.

## Evidence and further work

`test_queue_starts.py`: local/team, freeze, partial execution/replay,
races, rollback, source changes, stop during scanning/preparation,
dry-run without provider, preserved V16 receipts. `test_migrations.py`:
V16→V17, DDL rollback/integrity/no downgrade. Node/Playwright:
both views, mobile/dark/light, lost ACK/reload, Stop during start.

Receipts/manifests have no automatic retention. [JobRetention](JOB_RETENTION.md)
removes job payloads but preserves these unchanged; do not delete completed
operation IDs without a new retry contract. This change does not deploy migration to the active installation.


## Web keyboard (R02/F07.1)

Queue preview retains button focus while disabled and restores it after
success/error only if the user is still waiting there.
Closing preview results returns to its button; closing start results
returns to start/stop. After manifest retry, focus stays on Continue;
completion moves it to Close. data-queue-action identifies
an action during panel rebuilding. The global button remains available as
Stop during start; the UI does not move focus away from it. Moving work areas
or performing a newer action on the same toolbar blocks stale focus restoration.

Queue-keyboard tests in test_queue_starts_ui.cjs cover standalone Translator
at 390/1280, preview failure/retry without models, closure, uncertain start
and deliberate continuation of the same operation_id, real queued state, Stop during
held continuation and late preview failure after focus changes. Manifests,
automatic page continuation, receipts and timeouts were not changed.
