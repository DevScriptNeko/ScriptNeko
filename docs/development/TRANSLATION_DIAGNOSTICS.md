# TranslationDiagnostics/v1

M04ak.2. [OpenAPI](../../schemas/translation-diagnostics.openapi.json), [ADR 0042](../adr/0042-translation-diagnostics.md).

## Batch history — V38

The translator's default log view uses GET `/api/v1/projects/{project_id}/translation-batches`, with the same `file_key/page/per_page/filter` parameters/permissions as attempt history. One item represents one actual batch having at least one attempt. Retry does not add another row. `total`/pagination count batches; filtering uses the latest attempt and batch-application state.

Item metadata: `{batch_id,batch_number,batch_position,job_id,file_key,provider,state,unit_count,attempts_total,latest_attempt}`. `latest_attempt` has the technical attempt-history metadata below. New attempts change their number/state/time while retaining batch_id and public batch_number. Order: most recent attempt start descending, then batch_number descending.

`sent` means dispatched; `saving` means a received/parsed result awaiting application; `translated` means only Batch `applied`. `error` includes failed attempts or failure to apply a received result; `uncertain` requires an explicit decision about possible repeated cost. `success` filters only applied; `error` includes error/uncertain. A parsed result without confirmed application is not displayed as completed translation.

V38 gives batches durable public numbers through a separate SQLite AUTOINCREMENT sequence and batch_id FK. Existing batches are backfilled in original-record order; afterward numbers are persisted identities, not rowid-derived promises or UUID fragments. One trigger allocates a number with batch INSERT in the same transaction. Gaps are allowed; retention, file renames, and VACUUM do not change numbers.

The feed remains metadata-only and does not decode content. Opening a batch uses [JobQueries](JOB_QUERIES.md); exact provider exchanges use existing per-attempt endpoints. Technical attempt history remains a list of calls for diagnostics, not an alias for batch history.

## Attempt history

GET `/api/v1/projects/{project_id}/translation-attempts` requires a current administrator session. Parameters: optional `file_key`, `page` (1–100000, default 1), `per_page` (1–100, default 20), `filter` (`all`, `error`, `success`). Unknown/repeated parameters are rejected. `file_key` is a logical relative key, 1–1024 characters, without empty segments, `..`, `.`, backslash, colon, or NUL; it is never a disk path to open. Omission means project-wide history; `file_key=` is invalid, not shorthand for every file. Both scopes share pagination, filters, and administrator policy.

Projects use stable IDs. Project scope retains all jobs' history, including jobs detached after document deletion. `items[].file_key` uses the current document key or frozen job-source key if its document no longer exists. Renaming a document does not detach attempts: filtering the new key includes its document_id history. The old key does not redirect to the moved document.

Filtering an existing document uses identity, so a recreated file under the same name cannot inherit the old document's detached attempts. Unregistered keys may read detached history under frozen keys. Missing/withdrawn projects return 404; unknown keys without history in an existing project return an empty page. Reads register no documents, write no history, and perform no migration, import, or disk operations.

Response: `project_id`, `file_key`, `page`, `per_page`, `filter`, `total`, `items`. Response `file_key` is `null` for project scope or echoes the explicit file filter. Each attempt has `id`, `job_id`, `file_key`, `batch_position`, `number`, `state`, `started_at`, `finished_at`, `provider`, `error_code`. Times use Unix seconds; finished_at may be null. Provider is at most 128 characters matching `[a-z][a-z0-9_.:-]*`; invalid historical identifiers become `unknown`. Error codes use the schema's explicit allowlist; other values become `unknown`. job.error_message, requests/responses, prompts, snapshots, and translation output are not returned. Attempt state takes priority over whole-job errors.

`error` includes failed/uncertain; `success` includes received. Received means the response was recorded, not that translation was applied/exported; the UI explains this distinction. Dispatched means sent without a persisted result; uncertain warns of repeated provider cost on retry. This view starts no retry.

Authorization, project checks, count, and rows share one SQLite transaction. `started_at DESC, id DESC` breaks ties. Each page is a current snapshot, not a frozen multipage export: new attempts/state changes may shift rows between reads. The UI uses server totals/filters instead of capping all history at 100.

Projection begins with registered project documents and detached jobs, then reads batches/attempts using existing indexes `documents(project_id,file_key)`, `translation_jobs(document_id)`, `translation_batches(job_id,position)`, and `translation_attempts(batch_id,number)`. Explicit SQLite join order avoids scanning the global attempts table, including without `ANALYZE`. No new indexes/migrations are needed. Exact count still reads the chosen project's attempts; newest-first sorting uses a temporary tree only for that scope. Page-size limits do not imply constant cost for huge project histories.

```js
const query = new URLSearchParams({page: '1', per_page: '20', filter: 'error'});
// Omitting file_key selects the whole project.
// query.set('file_key', 'chapter/dialogue.json') restricts it to one file.
const page = await scriptNekoApi.request(
  `/api/v1/projects/${encodeURIComponent(projectId)}/translation-attempts?${query}`);
// Render values as text, not HTML.
```

## Installation diagnostic files

GET `/api/v1/operations/diagnostic-files` returns `revision`, `scope: active_files`, `files: [api, errors]`, `available`, `rotations_preserved: true`, `history_preserved: true`. This is installation-wide operation metadata, not a log-content download endpoint.

POST `/api/v1/operations/diagnostic-files/clear` accepts only `{revision, operation_id}`: revision is 32 lowercase hex characters; operation uses 16–128 ASCII letters/digits/`_`/`-`. Body limit: 2 KiB; no query parameters. Administrator session, same origin, and CSRF are required. A SQLite writer reservation orders session/role revocation against the effect without changing database records.

The adapter receives only two handlers created/owned by Runtime. It accepts no user paths and scans neither directories nor extra plugin handlers. It locks both handlers' emit/rollover in fixed order and performs flush/seek/truncate/flush on active streams. `.1`–`.3` files and job/attempt history remain. Default rotation limits active API logs to 5 MiB and error logs to 2 MiB, retaining three copies each. Completed-job payload retention is separate (`job_retention.py`).

200 response: `success: true`, `outcome: cleared|partial`, `revision`, `previous_revision`, `operation_id`, `replayed`, and exactly two `files` results `{name: api|errors, state: cleared|failed}`. Success acknowledges command handling, not success for every file. `partial` must display both results; a failed file may already be partially changed. The filesystem cannot transact both streams. No paths/exception text are exposed. New log entries may arrive immediately after locks release.

Revision and the last receipt live in instance memory. Persist the original command BEFORE POST. The same actor and revision/operation_id pair reads its receipt without clearing again, including partial outcomes. New operations require current revision. After another operation or restart, old revisions return 409 and never authorize deleting newer entries. Receipts are not durable audits: new instances cannot resolve old outcomes but will not repeat them. Missing handlers or a closing runtime return 503 before clearing starts.

```js
const state = await scriptNekoApi.request('/api/v1/operations/diagnostic-files');
const command = {revision: state.revision, operation_id: scriptNekoApi.operationId()};
// Persist command before sending. Retries MUST retain both fields.
const receipt = await scriptNekoApi.request('/api/v1/operations/diagnostic-files/clear',
  {method: 'POST', json: command});
// Verify the command echo, new revision, outcome, and both file results.
```

Responses use no-store. Statuses: 400 contract, 401 session, 403 role/CSRF/origin, 404 project, 409 revision, 413 size, 503 unavailable resource. Partial uses 200 with explicit outcome because its receipt resolves the operation and must not trigger automatic repetition. Mutations have no automatic retry.

## Modules and client

`services/translation_diagnostics.py` owns policy, validation, and transaction boundaries. `adapters/persistence/translation_diagnostics.py` owns SQL/projection. `adapters/diagnostic_files.py` implements DiagnosticFiles. Bootstrap binds them to runtime; HTTP transports current credentials only.

`static/translation-diagnostics.js` contains a DOM-independent command client and both Neko views. It owns file/page/filter state, invalidates late replies after changes/closing, renders literal DOM, and offers explicit read retry. Realtime does not start parallel reads. The command client uses `browser-scope.js` and `scoped-draft-store.js`.

`createClearClient({api, storage, scope})` accepts exactly the installation scope/account ID supplied by the host; `createUI` derives it from document metadata. Its only key is `scriptneko:diagnostic-clear:v1:<JSON scope>`. The record is exactly `{version: 1, scope, records}`; `records.pending` is null or `{kind: "diagnostic-clear", command: {revision, operation_id}}`. Validation covers version, owner, type, exact command fields, and both operation identities. Commands are frozen/persisted before every POST, including retry. Receipts are validated; double clicks share a promise. Storage failure or concurrent-record changes block transport. There are no unsecured writes, empty scopes, or automatic new baselines after storage conflicts.

Lost/malformed ACKs do not clear intent. After reload, the identical command can be retried. Failed journal finalization after ACK retains the command for the same retry. Conflict requires explicitly discarding a valid pending command and rereading; new clearing requires renewed scope confirmation. Corrupt/foreign/unknown-version records remain untouched and block mutation/discard. Attempt history remains available even if account scope cannot be established. Historical `scriptneko-diagnostic-clear:<account>` keys are not read, transformed, or executed; they remain data. Closing the modal does not cancel an already-dispatched operation.

R02/F09.1: pagination has PL/EN accessible names. During reads, focus from a replaced control stays in the panel; afterward it returns to the same action/attempt by stable ID if still available, otherwise the first enabled control. This also covers error retries and clear results. Responses do not steal focus moved outside the refreshed panel. Quiet refresh retains expanded attempt details. Logic belongs to the module instance; themes need neither duplicate implementation nor new required IDs.

Removed without aliases: `/file_logs/<key>`, `/logs/clear`, clear_translation_logs, and the old raw request/response formatter. Global script.js retains only modal entry points/realtime wiring. External integrations must use this contract. Plugin SDK/theme contracts remain unchanged.

## Verification and limits

`test_translation_diagnostics.py`: local/team, more than 100 records, project/file pagination, project/file isolation, document renames, detached history and recreated files without old-attempt takeover, filters/ties, redaction, schema, CSRF/bounds, roles/revoked replay, rotations/history, lost ACK, partial results, new instances, concurrent retry, and emit versus clear. `test_translation_diagnostics_client.cjs`: storage, receipts, retry/reload, duplicates, partial, conflict, late reads. UI: both surfaces, 320 px light/dark, literal IDs, pagination, late/error/retry, lost ACK/reload, and partial failure.

R02/F09.1: ten UI scenarios in Chromium/Firefox/WebKit, including four keyboard combinations (dashboard/translator × 390/1280 px): Enter/Space, focus after page/refresh/retry, no focus steal after delayed responses, clear cancellation/confirmation, Escape, and return to the actual Logs button in the file list. Data comes from isolated fixtures.

Tests use temporary databases/files only. This checkpoint did not include physical phones, screen readers, Linux, or power-loss acceptance. Large archives require separate performance measurements; response limits do not imply constant COUNT/OFFSET time. Distributed multi-host clearing is unsupported; the model is one runtime with DataDirectoryLock.
