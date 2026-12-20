# Durable translation — Job API 1

E06 replaces the in-memory scheduler with a SQLite queue. One installation/data directory has one owning process; Redis, Celery, and cloud services are unnecessary. Composition: `bootstrap/factory.py`; execution: `adapters/translation_jobs.py`; states/safe errors: `services/jobs.py`; SQL: `adapters/persistence/jobs.py`. Executable examples: `tests/test_jobs.py`, `tests/test_jobs_ui.cjs`.

Since M05c.1, the runner builds requests directly through `domain.translation.build_request`, reading `runtime.project_configuration.context` once for all file batches. Execution uses `adapters.translation_provider.execute_translation` and the same instance's plugin manager. Preview/dialogue suggestions share the parser/dispatch. There are no root translator.py/translation_service.py facades, separate retry loop, or application-independent CSV context reads. Service entry points and the runner provide authorization, not the builder.

Persisted batch requests capture no Flask-session actor. At invocation, the runner supplies job owner, attempt number, and SDK `Invocation` with batch ID, project, and cancellation. `translation.before/after` hooks receive the same actor. Changing HTTP context cannot switch the queue's plugin manager. Extension authors use public SDK `host.jobs`; user scripts use versioned HTTP. Runner internals are not SDK.

## Data and transaction boundaries

[V30 relationships, source preparation, and migration](JOB_IDENTITY.md) describe the K07e contract. Folders are source-location evidence, not identity.

A Job references project_id/document_id, actor, provider, source hash, and creation-time settings. Each Batch contains the prepared request, units, document ID, entry revisions, and durable `operation_id`. Separate Attempts identify each invocation. Snapshots include prompt, glossary/character context, languages, recipe, and public provider settings. `secret`/`secret_list` values are not copied; current secrets are loaded at execution. API-key rotation is allowed. Provider version, manifest, and Python code are checked before subsequent calls.

1. Before network: atomic leased claim, authorization, source/recipe validation, durable Attempt `dispatched` and Batch `dispatching`, commit.
2. Response: since V37, commit exact `TranslationResponse.text`/`tokens` to the attempt before parsing. Then validate completeness/types and commit Batch `received` plus result. Invalid responses retain raw text for diagnostics. Failure to persist a response becomes `uncertain` and never automatically repeats a paid call.
3. Application: reauthorize/revalidate source/recipe, then `EditService.apply_in_work` using retained revisions. Entries, history, TM, outbox, receipt, and Batch `applied` share one transaction.
4. Export consumes outbox. Failed output publication becomes `export_pending`; translations remain in the database and are not ordered from the model again.

No SQLite transaction waits on an API. Only the current lease owner may persist responses. `BEGIN IMMEDIATE` serializes claims; a partial index permits one nonterminal job per document. Panels read SQL counters without loading prompts/document contents on every refresh.

## States, interruption, and cost

| State | Meaning / next action |
|---|---|
| queued | Waiting for capacity or a durable retry deadline. |
| running | Worker owns a lease and may call a provider or apply a result. |
| paused | User pause; resume preserves results/snapshots. |
| uncertain | Provider completion/billing is unknown; retry requires cost confirmation. |
| failed | Input, permission, revision, provider, or exhausted-attempt failure; explicit resume required. |
| export_pending | Results are in the database; retry export without another AI call. |
| completed | Saving and required exports finished. |
| cancelled | Terminal cancellation; another job requires a new explicit start. |

Leases last 600 seconds; request timeout is capped at 300 seconds. Expired leases without responses during `dispatching` become `uncertain`. `received` results can apply without network access. At server startup, the supervisor resumes previously committed `queued`/`export_pending`: **restart may continue paid work previously started by an administrator**. `uncertain`, `failed`, and `paused` never start themselves.

Pause/cancel during API calls kills neither thread nor connection. Returned results are retained but not applied. Timeout while paused still becomes `uncertain`. Broken plugins may exceed timeout; arbitrary Python cannot be guaranteed interruptible. Expired workers cannot regain write authority. Shutdown preserves resources used by active calls and reports exceeded wait limits.

HTTP 429/503 have controlled retries: `MAX_RETRIES` capped at 0–5, exponential backoff 2, 4, 8… seconds up to 300. `BATCH_DELAY`: 0–300 seconds; `BATCH_SIZE`: 1–1000; `max_parallel`: 1–16. Executor capacity is set at creation; changing it drains active batches and recreates the pool. Out-of-range values are clamped. `PluginError.retryable` remains an API 1 compatibility field, not independent retry authorization. Optional `code`/`uncertain` distinguish rate limits, networking, and uncertain outcomes. Unknown errors require manual decisions. External APIs have no exactly-once billing guarantee, including repeats after server errors.

Conflicts never replace frozen revisions with fresh ones; reapplying the same result still conflicts. Administrators can inspect results, manually edit through Edit API, or cancel and explicitly order a new snapshot. Global Start handles new files/paused jobs without bypassing uncertainty or resetting completed files.

## HTTP

An active administrator, session, current permissions, and CSRF for POST are required. Never accept browser-supplied actor_id. Specification: `schemas/jobs.openapi.json`.

| Endpoint | Contract |
|---|---|
| GET `/api/v1/job-queue/pause-scope` | Revision/count of all global-pause candidates. |
| POST `/api/v1/job-queue/pause` | `{revision, operation_id}`; atomic pause of the read scope and V16 receipt. |
| POST `/api/v1/job-queue/start` | `{operation_id}`; durable V17 manifest and explicit per-file continuation. |
| POST `/api/v1/job-queue/preview` | `{}`; local preview without import/provider calls. |
| GET `/api/v1/jobs` | Latest jobs per document_id plus detached history; page/per_page (50, max 100), project_id/state, total. |
| GET `/api/v1/jobs/{id}` | One snapshot: state, counters, attempts page, compacted_at. |
| GET `/api/v1/jobs/{id}?include_result=true` | Explicit administrator results page: results_page, per_page, 2 MiB payload limit. |
| GET `/api/v1/jobs/{id}/attempts/{attempt_id}` | Lazy exchange: prepared system/user, languages, public settings, timeout/attempt number, exact SDK response, parser result. 2 MiB; no query parameters. |
| GET `/api/v1/projects/{id}/translation-batches` | One metadata row per batch; latest attempt, stable public number, pagination, batch filters. |
| GET `/api/v1/jobs/{id}/batches/{batch_id}` | All frozen rows up to 1000/2 MiB, targets by UID, header, paginated attempt history. |
| POST `/api/v1/jobs/{id}/resume` | `{revision, operation_id, confirm_retry}`; true for uncertain/failed attempts; durable receipt. |
| POST `/api/v1/jobs/{id}/pause` | `{revision, operation_id, confirm_retry:false}`; flagged pause before the next write. |
| POST `/api/v1/jobs/{id}/cancel` | `{revision, operation_id, confirm_retry:false}`; terminal cancellation without reverting applied batches. |
| GET `/api/v1/jobs/retention-scope` | Days 7–3650; up to 1000 jobs per batch, cutoff/revision. |
| POST `/api/v1/jobs/retention` | `{operation_id,days,cutoff,revision}`; atomic compaction of the inspected batch and V18 receipt. |

Views refresh through post-commit `translation_changed` on existing Presence/Socket.IO ([contract/ACL](PRESENCE.md#translation-hints)). This is a content-free hint to read the API above. Its port connects HTTP/SDK create/control, queue operations, runner/recovery, and retention. Replayed receipts/rollback emit nothing; realtime failures never repeat paid provider calls.

[JobQueries](JOB_QUERIES.md) owns reads with administrator-session validation in the same transaction. HTTP list/details perform no SQL or runner-mediated reads. [JobRetention](JOB_RETENTION.md) describes retention.

Since M05b.1a, controlling existing jobs requires revision/durable operation_id. GET `/api/v1/projects/{id}/translation-job?file_key=...` prepares identity; see [JobControls](JOB_CONTROLS.md). `/file/stop/{key}`, `/file/translate/{key}`, and `/file/control` are removed. Creation/reset: POST `/api/v1/projects/{id}/translation-jobs`, [JobSubmissions](JOB_SUBMISSIONS.md). Reset requires predecessor identity, revision, and cost confirmation; running jobs must finish pausing first.

Atomic [QueueControls](QUEUE_CONTROLS.md) replaced global `/stop` in M05b.2a. `/start` was removed in M05b.2b; [QueueStarts](QUEUE_STARTS.md) describes global start/dry-run. M05c.1 removed process_single_file/process_batch facades; integrations use JobSubmissions or SDK host.jobs. Settings-draft preview uses [TranslationPreviews/v1](TRANSLATION_PREVIEWS.md); editor suggestions use DialogueTranslation. Both share Provider without file jobs. Dry run parses local data without jobs, paid APIs, or translation writes.

Since K05a, runtime reads neither `.progress` nor `.done`. A one-time importer stores verified initial state in SQLite V23. The first job uses it only with matching source/recipe hashes and persisted targets, rechecked transactionally at publication. Empty targets are valid results. Resetting existing jobs starts a fresh snapshot without initial skips. Unresolved adoption conflicts block new orders. See [Migration report/conflict resolution](QUEUE_MIGRATION.md).

## Event consumers and diagnostics

`event_deliveries` persists acknowledgements, attempts, and backoff separately for editor/export/plugin consumers. First dispatch selects consumers; new plugins do not automatically receive historical writes. Disabled/removed consumers retain pending work without blocking other channels. Automatic delivery honors backoff; `editing.deliver(force=True)` is an explicit administrator/test retry.

Consumers must deduplicate their own effects by `event_id`. Delivery is at least once: failure after effects but before acknowledgement may call them again. Delivery acknowledgements commit in groups of at most 25 callbacks per consumer (R02/F18.4). Callbacks run outside DB transactions, including when writing through host services. Failure before group commit may repeat up to 25 effects; earlier committed groups/other acknowledged consumers are not repeated. Ordinary callback errors do not interrupt the group; only that event gets backoff. ACK-write failure rolls back the whole acknowledgement group without changing edit transactions/receipts.

Core creates no new history/TM during redelivery. UI receives current database entries; export uses current revisions, and identical bytes reuse the same artifact whose ID depends on content/provenance. Presence remains project-scoped. Reconnect/five-second polling read `/api/v1/dashboard` from the database.

JSON logs contain request/job/batch/attempt/provider IDs, time, and event codes. Arbitrary exception text, prompts, and responses are excluded. Database attempt diagnostics replace the old text-block parser. API logs: 5 MiB plus three rotations; errors: 2 MiB plus three rotations. Explicit `include_result` is a debug read mode, not a global switch for private-text logging.

Exchange details are private administrator data behind sessions and `Cache-Control: no-store`. `request` projects the frozen SDK request; `settings` contains public plugin configuration, not the plugin's full outbound HTTP JSON. `response.text` is exact SDK content before parsing; tokens are the SDK counter, with zero meaning unavailable information. Keys, HTTP headers, and arbitrary SDK objects are not stored. `result` is separate parser output only for the selected received attempt. Earlier failed attempts never receive later retry results.

V37 does not recreate missing historical responses: `response=null` means raw content was not retained. Original snapshots still expose real instructions/input; parsed results are labeled separately. After explicit compaction, request/response/result are null and compacted_at explains why. File lists, attempt feeds, and ordinary details neither load exchange content nor invoke providers.

Payload retention is explicit and defaults to showing scope only. It never compacts uncertain/failed/paused jobs, history, receipts, TM, or output. Terminal-job states, counters, and attempt metadata remain. Removing artifacts, old import plans, and historical receipts requires a separate E10 backup policy; E06 performs no background cleanup of them.

Direct Discord delivery from the translator was removed. E07 attaches a plugin consumer with event_id/its own deduplication. No test sends webhooks.

## Migration

V5 follows V4 with atomic DDL/ledger rollback. It creates an empty queue and preserves all existing data/events. First dispatch splits old undelivered events by consumer. Backup/copy testing: [Projects](PROJECTS.md). Do not run V4 code on a V5 database. Restore requires matching code/data. Tests use temporary installations only.
