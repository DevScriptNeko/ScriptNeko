# Creating and resetting translation jobs

M05b.1b, 29.09.2026. [OpenAPI](../../schemas/jobs.openapi.json),
[existing-job control](JOB_CONTROLS.md), [runner and SDK](JOBS.md).

## HTTP command

POST `/api/v1/projects/{project_id}/translation-jobs`, exact JSON up to 2 KiB:

```json
{
  "file_key": "dialogue.json",
  "action": "create",
  "previous_job_id": null,
  "revision": null,
  "operation_id": "dfe4f10cc58b473da86d063e0cc53c127",
  "confirm_retry": false
}
```

`create` requires explicit absence of a predecessor: both fields null. If any
latest job exists for the file, the server returns 409. To resume
an existing snapshot, use [JobControls](JOB_CONTROLS.md).

`reset` requires the latest job ID, its control revision and
`confirm_retry: true`. Read them through GET
`/api/v1/projects/{project_id}/translation-job?file_key=dialogue.json`.
Reset creates a new snapshot and may charge the model account again. It deletes
neither history, targets nor previous jobs. For running, request pause first
and wait for the current call to finish; resetting running yields 409,
without changing flags/state. For other states, predecessor cancellation
and successor creation are atomic. Completed/cancelled retain their states.

`file_key` is a relative key up to 1024 characters, without `..`, `.`, empty
segments, backslashes, NUL, colon, reserved names or linked paths.
It must exactly match the project-source catalog, including
case. Windows alias `A.json` for `a.json` and `output` files are rejected.
`operation_id`: 16–128 ASCII characters from `[A-Za-z0-9_-]`, new for a new intent,
the same for retry. Revision: integer 0–9007199254740990.
Current administrator session, CSRF and origin apply in local/team.
Query and actor/provider/recipe/prompt fields are rejected—saved project
settings and the active provider plugin are used.

Response 200 contains `success`, `project_id`, `file_key`, `action`,
`operation_id`, `previous_job_id`, `previous_revision`, `job`, `replayed`.
Job is a projection from commit time, initially queued. After acknowledgement,
refresh dashboard; a historical receipt is not current queue state.
Responses have no-store. Errors: 400 shape/settings/path; 401 session;
403 role/CSRF; 404 project/source outside catalog; 409 predecessor/revision/context/source/running;
413 body; 503 unconfirmed preparation/infrastructure failure.
A file-read failure may yield 503; messages expose no exception details.

## Preparation and transaction

`JobSubmissions` checks credentials, project, receipt and latest-job
ID/revision. `JobPreparation` selects an assigned recipe and freezes
configuration. Shared `TranslationJobs.prepare_file` reads source
(64 MiB limit), parses it and builds batch requests. This phase neither imports
entries, cancels jobs, writes targets nor invokes models.

Then one `BEGIN IMMEDIATE` transaction rechecks current session,
role, project and predecessor/CAS. It verifies global configuration, project-context
revision (prompt, characters, glossary, languages), recipe and source
hash. `publish_file` uses `Editing.import_units_in_work`: only
missing entries are adopted; an existing-source difference blocks publication.
Snapshot revisions/targets come from the same transaction. Existing
translations are not overwritten. Old-progress markers are honored only
for the first job with a confirmed target; changing that target
during preparation blocks publication.

Import, predecessor cancellation, job/batch insertion and receipt commit
together. Any error rolls back everything, including newly imported entries. Two
identical concurrent commands can prepare in parallel but
publish one job. Different commands with the same predecessor
conflict rather than automatically selecting a new `latest`.

Trusted host/SDK `TranslationJobs.create_file` uses the same
prepare/publish and atomic import. It preserves its own compatibility contract
for returning an existing job; durable operation_id belongs to HTTP.
Runner, model retry, result delivery and export remain shared.
Preparation/publication hold no transaction during model calls.

## Retry after failure

The receipt binds operation_id to actor, project and the complete command's
fingerprint. Exact retry returns the original response with replayed=true
before reading files, even after source deletion, restart or a newer
reset. Another actor/payload/project yields 409. Current permissions and project
existence also apply to replay. Receipts contain neither prompts,
targets nor secrets and have no automatic retention.

Host `job-controls.js` saves the full command in installation/account
sessionStorage before POST. The versioned envelope and `[project_id,file_key]` slot
follow [JobControls](JOB_CONTROLS.md). A `job_submission` record
also validates destination against nested command project_id/file_key,
null predecessor for create, deliberate consent/reset, Unicode/key,
revision/body limits. A new project's ID is authoritative from rendered
data, not inferred from folder. Lost ACK, timeout, 503 or malformed response leaves
the pending-command panel. Reload sends nothing automatically. Retry
uses stored project, predecessor, revision and operation ID. Reset and
further clicks during submission are blocked. Discarding a command
is explicit and does not undo server effects. Losing tab/storage requires
checking server state; this is not an exactly-once API-cost guarantee.

A failed storage write blocks transport; original operation_id/intent remain
in memory even after another action is clicked. Failed cleanup
after ACK retains the exact reset/create for replay. Panel retry does not require
the file/project in a new rendering and does not change target ID.
Damaged/unrelated envelopes are retained, blocking replay/discard; historical
keys without verified ownership do not participate in normal operation.
We neither supplement their commands with new IDs nor remove originals.

## Migration and removed entry points

V15 adds `job_submission_operations`; it rewrites neither jobs nor translation
data. V14 control receipts remain unchanged. Backup/rollback follows
[OPERATIONS](../OPERATIONS.md); older code requires a compatible
database copy. Tests check interrupted DDL, integrity, V14 preservation,
repeat upgrade and older-registry rejection of newer schemas.

`/file/translate/{key}` and `/file/control` were removed without aliases.
Dashboard/translator use only new single-file commands.
`/start` and `/stop` were also removed; global queue uses
[QueueStarts](QUEUE_STARTS.md) and [QueueControls](QUEUE_CONTROLS.md).
Reads/retention are described in [JobQueries](JOB_QUERIES.md) and
[JobRetention](JOB_RETENTION.md); submission receipts remain without TTL.

Evidence: `test_job_submissions.py` local/team, `test_migrations.py`,
`test_jobs.py`, `test_job_controls_client.cjs`, `test_job_submissions_ui.cjs`.
Fixtures are isolated, without paid APIs or owner data. Physical
devices, other systems and actual power failure have separate acceptance.


R02/F07.2: the shared [JobControls](JOB_CONTROLS.md) menu also exposes reset
in dashboard trees and translator tables. After acceptance,
rejection or failure, UI retains appropriate focus. Enter/Space retry after a lost
job-creation ACK uses the same stored command;
after list refresh, the new row's button is available again.
test_job_submissions_ui.cjs uses real buttons in both
views at 390 px, checks queued state and no extra POST when
reset is rejected. Earlier receipt/reload/duplicate tests remain.
Both modules' fixture names are separated per browser engine.
