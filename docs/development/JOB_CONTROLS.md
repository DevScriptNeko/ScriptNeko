# Controlling an existing job — M05b.1a

29.09.2026. [OpenAPI](../../schemas/jobs.openapi.json),
[queue and execution](JOBS.md). This batch covers pause/resume/cancel.
Creating/resetting a new snapshot is described in [JobSubmissions](JOB_SUBMISSIONS.md); global stop in [QueueControls](QUEUE_CONTROLS.md),
start/dry-run in [QueueStarts](QUEUE_STARTS.md), and reads/retention in
[JobQueries](JOB_QUERIES.md) and [JobRetention](JOB_RETENTION.md).

## HTTP contract

GET `/api/v1/projects/{project_id}/translation-job?file_key=dialogue.json`
returns `{success, project_id, file_key, job}`. `job` is the document's latest job
or null. Reading neither scans disk, imports source
nor invokes a model. Project ID/logical key define scope;
key up to 1024 characters, without empty segments, `..`, `.`, backslash, NUL
or colon. Query requires exactly one `file_key`.

POST `/api/v1/jobs/{identity}/{action}` requires exactly:

```json
{
  "revision": 3,
  "operation_id": "bda561dc640b42aeae8bf13627cdb391",
  "confirm_retry": false
}
```

Action: pause/resume/cancel. Revision is a nonnegative JS-safe
integer; operation_id has 16–128 ASCII letters, digits, `_` or `-`.
confirm_retry is boolean, required even for pause/cancel. Body up to
2 KiB; no query. Calls require a current administrator session
in local/team and CSRF/origin for POST. There is no client actor_id field.

Success contains `success`, `operation_id`, `job_id`, `previous_revision`,
`action`, `job` and `replayed`. Job contains `revision`, `project_id` and nullable
`document_id`. Clients require matching project_id; a detached terminal receipt
does not acknowledge a new document. [V30 relations](JOB_IDENTITY.md).
Responses are `no-store`. Statuses: 400 validation, 401 session, 403 role/CSRF,
404 job/project, 409 revision change or state requiring deliberate
decision, 413 size, 503 infrastructure failure. `code=confirmation` means
uncertain/failed without cost confirmation; `code=state` an invalid
transition; `code=conflict` stale revision or reused ID.

## Ownership and transaction boundary

`services/job_controls.py` owns credentials, command shape,
revision and replay. `adapters/persistence/job_controls.py` keeps receipt
and current credentials in the same SQLite `BEGIN IMMEDIATE` transaction.
Shared `services/jobs.change_job` serves HTTP, trusted host and SDK;
`TranslationJobs.control` still authorizes existing
host/SDK calls. We create neither a second runner nor state machine.

V14 adds control_revision and a trigger on state or
cancel_requested changes. A queued → paused → queued cycle therefore does not restore
an old revision. The trigger covers runner, lease recovery and SDK controls.
This is a control revision, not translation content or every counter change.
Time updates without state changes do not invalidate a command. A no-op may
return the same revision. Existing shared stop/cancel policy remains
unchanged; uncertain/failed cost requires confirmation on resume.

Commands target a specific job ID, never `latest` during
writes. Reading latest serves only to prepare a new command.
After reading its revision, any state change conflicts. Control performs neither
networking, source import nor target/TM writes. Pause/cancel during an ongoing
call sets a flag, not kills a thread. The runner retains the received result.
Resume removes neither received output nor its original edit revisions.

## Retry and costs

State/receipt commit together. The same administrator and identical
command with the same operation_id receive the original result with `replayed=true`,
even after restart or later job changes. This is not current job
state: refresh the dashboard after ACK. Replay neither resumes nor pauses a newer
job for the file. Another actor/content under the same ID yields 409.
Current session/role are required for replay too; a deleted project yields
404. Receipts are not returned to someone whose administrative access was revoked.

The browser saves the command in sessionStorage **before** POST under
`scriptneko:job-controls:v1:<JSON [installation_id, account_id]>`.
`BrowserScope.account` uses host metadata. `scoped-draft-store.js` persists
`{version:1, scope, records}`. A record slot is the JSON pair `[project_id,file_key]`;
its value contains exactly `kind`, `destination`, `command`, `label`.
Kind is `job_control` or `job_submission`; destination is project_id/file_key;
command is the complete command; label is presentation-only. Validation covers
type, ID, revision, operation_id, relative key, body bounds and agreement
of nested destination with the slot and creation/reset command.
A new command's ID comes from the same dashboard snapshot that renders
the row, without finding a project by folder. Timeout/network/503 or a mismatching ACK leaves the command.
The top-of-page panel allows exact retry or explicit
discard; closing/reload does not submit automatically. Locking
also covers clicks during read/confirmation and row refresh.
All rejections, including 400/401/403/404/409/413, retain the command until
a valid receipt or explicit discard. A later rejection after lost ACK
does not prove absence of an earlier commit; authorization precedes receipt replay.
After explicit discard, a new action needs a fresh read. Storage failure blocks new POSTs.
SessionStorage is not a server journal: losing tab/storage requires
checking the current job. Discarding a local command does not undo effects.

```javascript
const current = await api.request(`/api/v1/projects/${projectId}/translation-job?` +
    new URLSearchParams({file_key: 'dialogue.json'}));
const scope = ScriptNekoBrowserScope.account(document);
const client = ScriptNekoJobControls.createClient({api, storage: sessionStorage, scope,
    key: ScriptNekoBrowserScope.key(scope, 'job-controls', 1)});
const destination = {project_id:projectId, file_key:'dialogue.json'};
await client.run(destination, {
    job_id: current.job.id, revision: current.job.revision,
    operation_id: api.operationId(), action: 'pause', confirm_retry: false
}, 'Demo/dialogue.json');
// After an uncertain error, client.run(destination) retries the retained command.
```

Idempotence covers commands, not external-API billing. Resuming after
uncertain/failed may request another attempt; explicit cost confirmation
therefore remains mandatory. Trusted plugins still honor the Jobs SDK contract.

Panel retry uses the persisted destination even after project/file disappears
from the current list or is renamed. A similarly named project cannot
adopt an old command. Another click for the same destination does not
replace unacknowledged intent. Transient first-write failure
retains it in memory; failed cleanup after ACK retains it for replay.
Every retry compares storage again before POST. An unrelated/damaged envelope
or writer conflict blocks writes/transport without overwriting evidence.
Historical account/folder keys are neither read, removed nor imported.
Acknowledgement/discard removes only the record, retaining the versioned envelope.

## Migration and remaining scope

V14 changes neither history nor payloads; existing jobs begin at
revision=0. Before updating an active installation, back up following
[OPERATIONS](../OPERATIONS.md). Old code cannot handle V14; rollback
requires a compatible database/source backup. Migration tests check rollback
of partial DDL, data preservation, repeated upgrade and downgrade rejection.
This session neither migrates the owner's database nor restarts 20133.

`/file/stop/{key}` was removed. M05b.1b also removed `/file/control`
and `/file/translate/{key}`. POST `/api/v1/jobs/{id}/{action}` no longer accepts
old `{}` / confirm_retry-only bodies. External clients must read
revision and persist operation_id before dispatch. Neko and host script.js
use the new contract. Shared appearance_assets supplies
job-controls.js and scriptneko-user-id metadata to the translator page too.

Create/reset uses [JobSubmissions](JOB_SUBMISSIONS.md).
Global start/stop uses QueueStarts/QueueControls. Control receipts are durable,
without automatic retention; existing payload compaction does not delete them.
They contain neither prompts/targets nor secrets, only public job projections.

Tests: `test_job_controls.py`, `test_migrations.py`, `test_jobs.py`,
`test_job_controls_client.cjs`, `test_job_controls_ui.cjs`, `test_jobs_ui.cjs`.
Local/team fixtures and an offline model; no paid APIs. Physical-device,
Linux and real power-failure acceptance remains separate.


## Web buttons and focus (R02/F07.2)

The dashboard tree and translator table share
createFileMenu/setFileMenu: pause, cancel (Stop), resume and new
translation (Reset), depending on projected state. A canceled job has Reset,
not invalid Resume for a terminal job. Previously the menu was
available only in fallback tiles. Actions invoke the same v1 commands;
cost confirmation and resume/reset meanings are unchanged.
The menu is an ordinary native-button list: Tab/Shift+Tab, Enter/Space,
Escape back to its toggle. Manual popover places it above the scrolling
container; the host positions it in the viewport, updates after scroll/resize,
and closes on outside click. List replacement restores an open menu
only for a still-visible file, retaining the selected available action. The theme
defines appearance, touch sizes and mobile actions below the filename.

Buttons have data-job-file and stable IDs from encodeURIComponent of the full
key (without basename/punctuation collisions). data-job-command marks controls
locked during that file's operation; others stay available.
The retry panel distinguishes file key and data-job-pending (retry/discard).
UI.holdFocus(file?, keepMenu=false) returns a callback restoring the current
equivalent control after rebuilding through ScriptNekoUI.holdActionFocus with stable
projects-container. It runs before disable and in finally; the renderer also uses
it during snapshots/live menu updates with keepMenu=true.
If the old action is absent in new state, focus returns to the toggle.
After an action in a closed menu, focus returns to its toggle;
after retry/discard, to that file's start button (or tile
menu). If the user moved focus or started a newer action,
an old response does not reclaim it. Missing/hidden controls are not focused.
Request completion also unlocks new buttons in a refreshed
row, not only the detached original element.

Keyboard tests in test_job_controls_ui.cjs check both views,
390/1280, 503 retry, real pause/resume/cancel/reset, Tab/Escape,
post-conflict focus, open menu during polling and late responses.
An open popover is checked in dark/light by hit-testing its
visible element, not DOM presence alone. Playwright handles native dialogs;
this is not acceptance of system dialogs on a physical phone.
