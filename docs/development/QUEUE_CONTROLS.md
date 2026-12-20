# Pausing a project or installation-wide queue

06.10.2026. [Jobs OpenAPI 1.8](../../schemas/jobs.openapi.json),
[ADR 0046](../adr/0046-atomic-queue-pause.md), [Jobs execution](JOBS.md).

The dashboard/translator “Stop” button uses this service.
Old `POST /stop` was removed without an alias. Global start/dry-run is described in
[QueueStarts](QUEUE_STARTS.md); reads/retention are described in
[JobQueries](JOB_QUERIES.md) and [JobRetention](JOB_RETENTION.md).
No second runner was created.

## Read and command

`GET /api/v1/job-queue/pause-scope` returns `{success: true, project_id: null, revision, count, pending_starts}`.
Revision is SHA-256 of ID/control_revision pairs for queued/running jobs without
a pause/cancel request, pending-start manifest IDs and the V17 fence epoch.
Count counts jobs; pending_starts counts manifests. This is an installation-wide
scope, including active jobs of retired projects. We do not filter
by latest, dashboard page or active project. Reads perform neither
file scans, import, translation nor writes.

Optional query `?project_id=<32 lowercase hex characters>` restricts reads to
one existing project. The pause command body must contain exactly
the same project_id. Scope/receipt persist project_id (null for a global
command). Other query parameters, repeated fields or a folder instead of an ID are
rejected. A retired project yields 404 for a new command; its previous
receipt remains available for replay of a matching command.

Scoped pause changes only that project's jobs and interrupts its project-specific
manifests. In global manifests it rejects only that project's unfinished items
(`rejected`, `changed`); other projects can continue. The
interrupted_starts counter counts affected manifests, including partially
rejected global ones. V34 preserves historical commands as
global and adds separate project fences. Pause blocks a delayed scan
of that project and a global scan, but not another project's scan.

`POST /api/v1/job-queue/pause` accepts exactly:

```json
{
  "operation_id": "61342348c7b6464999c7466d27ff78d1",
  "revision": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
}
```

Get revision from GET; do not construct it. Operation ID: 16–128
ASCII letters, digits, `_` or `-`. Body at most 1 KiB; no query. Both
calls require a current administrator session in local/team. POST
requires CSRF/origin. Responses have `Cache-Control: no-store`.

Success contains `success`, `operation_id`, `project_id`, `revision`, `affected`, `paused`,
`pause_requested`, `interrupted_starts`, `replayed`. paused plus
pause_requested equals affected; interrupted_starts counts manifests.
Queued becomes paused; running receives a pause flag. An in-flight
provider call may finish and retain its result—we do not kill
threads. ACK does not mean every thread has stopped. Running
jobs publish `state: running, cancel_requested: true` in the public DTO
(the internal database pause marker is 2). The project button shows
Pausing and blocks resume until the call actually finishes.
Cancel is not replaced by the weaker pause flag. Other states,
including uncertain/failed/export_pending, stay unchanged.

## Transaction, concurrency and retry

The service owns a BEGIN IMMEDIATE unit of work. In the same transaction,
it checks current credentials/admin, reads receipt, verifies scope,
changes all jobs through shared `jobs.change_job`, interrupts pending
manifests, advances the fence and writes a receipt.
A failure at any job or receipt rolls back all changes. There is no
partial execution requiring a separate repair process.

A scope or any job-revision change yields 409 before the first
write. The V14 trigger detects queued → paused → queued too. Jobs added
after successful commit are outside this operation. The fence also rejects a manifest
from a scan started before stop, even with an empty queue. An interrupted
manifest does not process remaining items on retry. This pauses the current
queue; it does not durably prevent new-job creation.

An identical command by the same administrator replays the original receipt
with `replayed: true` **before** checking current scope. This works after
restart, queue changes, job resume and project retirement. It does not
pause newer jobs. A different revision/actor/project_id under that ID yields 409. Replay
still requires an active session/role; it grants no access to a former administrator.

Statuses: 400 validation, 401 session, 403 role/CSRF, 409 conflict, 413 body,
503 unavailable infrastructure (without exception text/project data).
Timeout/503 requires retrying **the same** body. After conflict,
inspect current state and explicitly issue a new command, without an automatic loop.

## Client and extension authors

Host `static/queue-controls.js` saves the command and expected
job/manifest counts in sessionStorage before POST. `BrowserScope.account`
derives owner `[installation_id, account_id]` from host meta. The key is
`scriptneko:queue-pause:v1:<JSON scope>`. `scoped-draft-store.js` persists
`{version:1, scope, records:{pause:{kind:"queue_pause", command, expected}}}`.
`command` contains exactly operation_id/revision; `expected` contains count/pending_starts.
A scoped command also contains project_id. `client.run(projectId)` reads
scoped CAS and persists the target before POST. With a retained/in-flight command, another
ID produces scope_changed without transport. `client.run()` retries the retained
target, or selects global pause when storage is empty. ACK must have exactly
the same project_id. Types: [queue-controls.d.ts](../queue-controls.d.ts).
UI run(projectId) returns a confirmed receipt or null on error;
hasPending(projectId) checks a specific target, hasPending()/busy() any target.
Change metadata.status to paused only after a matching scoped ACK.
Project status alone does not change jobs: the runner reacts to pause_requested.
The client does not read a new scope on retry. It checks ACK identity/counters;
a mismatching response leaves the command. Duplicate clicks share
one promise; polling does not unlock the button during an operation.

After reload, the panel allows retry or deliberate command discard. Nothing
is sent automatically. Discard does not undo server effects. Closing
the tab or losing storage requires inspecting current queue state.
The client cannot guarantee retry after its local operation ID is deleted.
A new browser client can use:

```javascript
const scope = ScriptNekoBrowserScope.account(document);
const queue = ScriptNekoQueueControls.createClient({
  api: scriptNekoApi,
  storage: sessionStorage,
  scope,
  key: ScriptNekoBrowserScope.key(scope, 'queue-pause', 1)
});
await queue.run(); // New command or exact replay of the pending one.
```

This is a session-HTTP contract. Python plugins use the existing Jobs SDK;
they receive neither table nor runtime-factory access. Do not bypass authorization
through direct repository calls from an extension.

## Migration and acceptance

V16 adds `queue_pause_operations`; V17 adds manifests/start fences.
Replaying a stored V16 receipt supplies interrupted_starts=0 without changing
the original record. Historical browser keys without installation/owner
participate in neither normal reads, import nor replay; they remain untouched.
An invalid version, owner, type or nested command blocks writes
and transport, including panel discard. Missing scope does not mean a guest account.
Before every POST, including retry, the store compares the record with observed
state. A conflict is not adopted automatically. A transient first-write
error retains the exact intent in memory; a newer action does not replace it.
Failed cleanup after ACK retains the command for identical replay. After ACK,
an empty versioned envelope remains, protecting the storage baseline.
Every HTTP rejection leaves the command for receipt recovery or explicit discard.
Access denial/conflict after a lost ACK does not prove no previous
commit; after access returns, retry exactly the same operation.
Receipts have neither TTL nor
automatic deletion; [payload retention](JOB_RETENTION.md) preserves them.
Sources, targets, history, TM and provider snapshots are not overwritten.
Returning to old code requires a consistent code+data backup; there is no downgrade.

Tests: `test_queue_controls.py` local/team, `test_migrations.py` V15→V16,
`test_jobs.py` real runner with a fake provider,
`test_queue_controls_client.cjs` and `test_queue_controls_ui.cjs`.
They cover second-job/receipt rollback, CAS/ABA, concurrent replay,
revoked credentials, running/cancel, lost ACK and mobile dark/light.


## Web keyboard (R02/F07.1)

Pause retains focus before disabling its button. After result/error,
it restores the global button or the same retry-panel action. If the
panel disappeared, focus returns to the global button. A user moving to
another control prevents late-response focus theft.
Panel rebuilding preserves the focused action through data-queue-action; this also
covers closure after deliberate discard of an unacknowledged command.
The UI uses holdActionFocus in host ui-components.js, loaded before
queue clients. Transport, scope/revision and operation_id are unchanged.

Queue-keyboard scenarios in test_queue_controls_ui.cjs check standalone
Translator at 390/1280, Enter/Space, 503 error, identical retry, actual
paused state and late rejection after focus changes. Physical devices and
a screen reader remain separate acceptance.

Another overlapping-preview/pause test checks newer focus-owner priority,
panel-label refresh and deliberate discard of the retained
command. A real revision-conflict scenario also checks return
to the global button. Fixture job names are separated per engine.
