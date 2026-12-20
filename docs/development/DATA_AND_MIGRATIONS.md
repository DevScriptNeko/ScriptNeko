# Data, migrations and recovery

One runtime owns one data directory. As reviewed on 27 October 2026, the registry ends at SQLite V66 with `schema_migrations`; `src/scriptneko/adapters/persistence/migrations.py` is the authoritative ordered registry. Migration rejects newer/discontinuous ledgers and applies pending steps transactionally. The chronology below records earlier versions, not competing current schemas. Plugins have their own versioned public-SDK migrations.

## Storage and backup boundary

| Location | Contents |
|---|---|
| `config.json` | Installation/plugin settings, schema 3 |
| `translator.db` | Accounts, project/document catalogue, edits/revisions/history/TM, queue and receipts |
| `projects.json` | Hash-controlled evidence of former import |
| `projects/` | Source files and exports |
| `game_templates/` | Recipes and samples |
| `plugin_data/` | Extension state |
| `devices/` | Native-client preferences/drafts |
| `installation-id` | Stable installation identity |
| `bin/` | Existing tools |
| `project-creations/` | Versioned evidence of empty-project publication |

After interrupted creation, fresh SQLite state decides whether to retain the directory or remove only an unchanged empty directory. Unknown staging/private files remain. Backup/migrate-data reconciles known evidence only in its private copy; it does not mutate the source. This journal required no SQL migration.

Process memory, virtual environments, package caches and logs are not substitutes for data. Do not copy another installation's `installation-id` into an independent installation; retain it when restoring the same installation.

E10 requires an OS lock before factory/migrations/backup. Do not delete the lock file. SQLite backup includes WAL; copying a live `translator.db` alone is invalid. Stop all writes for DB/file consistency, including native/external editors. SQLite checks and hashes verify integrity. Commands: [OPERATIONS](../OPERATIONS.md). Models: [PROJECTS](PROJECTS.md), [EDITS](EDITS.md), [JOBS](JOBS.md). No automatic DB downgrade: restore matching old code and complete data. `test_recovery.py` covers failed updates, incompatible schemas, damaged packages, WAL, settings and process-death recovery.

K02a/V21 established [one recipe-assignment model](PROJECT_RECIPE_ASSIGNMENTS.md), preserving parser order without duplicate `template`. K02b stores `sample_content`, configuration, revision and receipt in storage V3 envelopes. New files use UUIDs; old names remain. [Pre-start migration](RECIPE_STORAGE_MIGRATION.md) moves flat/V1/V2 files and samples once; runtime reads no sidecars. V22 converts copied queue definitions through [recipe schema 2 migration](RECIPE_DEFINITION_MIGRATION.md). Downgrade needs matching code and full data backup.

## M04a — comment receipts, SQLite V6

V6 adds `comment_operations`, keyed by actor/operation_id, with request fingerprint and comment ID. Comment, mention notifications and receipt share one transaction. Historical tables/IDs are not rewritten. [DIALOGUE_DISCUSSION](DIALOGUE_DISCUSSION.md), ADR 0014 describe downgrade refusal/consistent backup. Migration tests cover interrupted DDL, retry, old comments and independent V5 backup.

## M04b — tasks, SQLite V7

V7 adds revision to translator_tasks (old rows: 0), nullable task_id to translator_editor_notifications and task_operations. Existing task/reply/notification IDs/content remain. Receipts have neither task FK nor automatic retention: deleting a task must not unlock an old operation. Assignment notification/data commit atomically. [TASKS](TASKS.md), [ADR 0015](../adr/0015-project-tasks.md).

V6→V7 tests: interrupted DDL, rollback/retry, integrity, retained records and independent V6 backup. V6 code refuses V7. Downgrade restores matching code/all data. This milestone neither migrated the private installation nor changed SDK/DOM versions.

## M04c–i — services without DDL

These milestones kept SQLite V7:

| Milestone | Persistence contract |
|---|---|
| M04c ProjectInfo | Reads/conditionally updates existing metadata.info_text through ProjectsRepository in one UOW. No second store, receipt or DB counter; revision derives from project ID/content. GET does not modify history. [PROJECT_INFO](PROJECT_INFO.md) specifies limits/retry and ProjectConfiguration concurrency; backup format unchanged. |
| M04d Review | ReviewRepository maps canonical identity onto translator_comments (folder/file + unit_id) and translator_edit_history. EditsRepository atomically keeps its existing translation-history projection, separate from translator_editor_history. CommentReceipts reuses comment_operations, fingerprint including review namespace. DELETE has no receipt (AUTOINCREMENT; deletion only). Orphan historical rows remain. [REVIEW_DISCUSSION](REVIEW_DISCUSSION.md) covers reused external keys/read limits. |
| M04e FileCatalog | One query/transaction combines canonical-entry counts, status, pipeline, assignments and attachment presence. Source scan holds no SQLite lock; ACL/recipe assignments are rechecked afterward. Disk error is not an empty list. Missing sources retain records/history. DB snapshot is not a filesystem snapshot. [FILE_CATALOG](FILE_CATALOG.md). |
| M04f ProjectExports | Chooses canonical documents; EditExporter persists artifacts/provenance as before. Entries/sources are unchanged, output is not published. Packing is not a project-wide transaction/global snapshot. Spool closes on response/error; earlier artifacts may remain. [PROJECT_EXPORTS](PROJECT_EXPORTS.md). |
| M04g GuestAccess | One metadata patch/commit stores flags/hash. Hash/compare occur outside transaction; administrator/revision rechecked inside write. State idempotency preserves salt without plaintext receipts. Other module data remains. [GUEST_ACCESS_ADMIN](GUEST_ACCESS_ADMIN.md). |
| M04h ProjectFeatures | One ProjectsUnitOfWork patch stores allow_chat/allow_user_uploads/stats_public with current role/revision, retaining other metadata. Shares administrator helper with GuestAccess. Global DM unchanged; group unread filters allow_chat. [PROJECT_FEATURES](PROJECT_FEATURES.md). |
| M04i Statistics | StatisticsWork reads project/actor/aggregations in one SQLite snapshot. A subsequent read rechecks ACL. No data writes/count-definition changes; two db_mysql facades removed. [STATISTICS](STATISTICS.md). |

## M04j — file groups, SQLite V8

V8 adds revision to translator_editor_file_groups (old rows: 0) and file_group_operations (actor/operation_id/fingerprint/result), retaining IDs/names/lists/sort_order. Receipts have no group FK or TTL: deletion cannot unlock old requests. CRUD/receipt share commit; receipt failure rolls CRUD back. [FILE_GROUPS](FILE_GROUPS.md), [ADR 0021](../adr/0021-file-groups.md).

V7→V8 tests interrupted DDL, rollback/retry, retained records, integrity, independent V7 backup. V7 code refuses V8. Restore matching code/full DB to roll back; never remove columns/ledger manually. Private installation was not migrated.

## M04k — document workflow, SQLite V9

V9 adds document_workflow_revisions (documents FK) and file_workflow_operations (actor/operation_id/fingerprint/result). Existing status/assignment, document identity, authors/timestamps remain. Missing counter means revision 0; first write creates it, then each status/assignment write increments it atomically with receipt. Receipt has neither document FK nor TTL and must survive resource deletion.

POST resolve idempotently registers source in existing documents without content import. Catalogue GET remains read-only. Unknown sources without IDs are rejected; historical records remain. [FILE_WORKFLOW](FILE_WORKFLOW.md), [ADR 0022](../adr/0022-file-workflow.md). V8→V9 tests DDL failure, rollback/retry, integrity, unchanged data, independent V8 backup. Old code refuses V9; downgrade restores code/full DB. Private installation was not migrated.

## M04l — query pages, SQLite V10

V10 adds dialogue_query_clock (random epoch/revision) and INSERT/UPDATE/DELETE triggers on seven tables listed in [DIALOGUE_QUERIES](DIALOGUE_QUERIES.md). Counter advances within writes, including legacy writes. Content/IDs/history remain; GET never touches clock; rolled-back writes do not invalidate pages. Tests V9→V10 cover interrupted DDL/no leftover triggers, retry, unchanged rows/documents, counter, integrity and V9 backup. V9 code refuses V10; downgrade requires matching code/full DB. Only fixtures were migrated.

## M04z — attachments, SQLite V11

V11 adds attachment_operations (actor/operation_id/fingerprint, pending/complete/expired state, result/pending event) and attachment_cleanup. AFTER DELETE on translator_editor_attachments covers entry-deletion cascades. Tables do not cascade-delete intent with the resource. Existing content/IDs/files/rows remain.

Upload reservation is durable before file I/O. Publication under DB lock precedes metadata/receipt/event commit. Unfinished intent has known retry/cleanup files after 24 hours. Logical deletion/cleanup enqueue is atomic in DB; physical unlink may follow later. [ATTACHMENTS](ATTACHMENTS.md), [ADR 0028](../adr/0028-attachment-recovery.md). V10→V11 tests interrupted DDL/no leftover tables/trigger, retry, old images, cascaded queue, integrity/V10 backup. Old code refuses V11; do not remove ledger/tables. Private installation was not migrated. Downgrade backup includes matching code, full DB **and images**.

### M04aa — existing import-plan context

No DDL, still V11. `document_import_plans.payload` includes project ID, folder/pair/templates and complete previous baseline. Apply CAS includes keep decisions even without text-revision changes. Old unbound payloads need new preview; no automatic current-language assignment. `applied_result` in the same transaction replays identical choices. Plans/baseline/source/output keep their storage. Use consistent DB/file backup; tests use temporary directories. [DOCUMENT_IMPORTS](DOCUMENT_IMPORTS.md).

## M04ab — chat, SQLite V12

V12 preserves historical DM/groups/members/messages/reads; adds group revision=0, chat_operations and indexed chat_outbox. Receipts survive group removal; delete retry still checks current permissions. No events are synthesized for old messages. DM remains account-pair-global. V11→V12 tests interrupted DDL/rollback, unchanged data/IDs, retry, integrity_check and V11 restore. Older code refuses V12; downgrade restores matching code/backup, never edits ledger. [CHAT](CHAT.md), ADR 0030.

## M04ac–ag — runtime and import changes without DDL

SQLite remains V12:

- **M04ac GuestEntry: ** ProjectsRepository reads policy before/after external verification. No password/token/receipt/guest-account persistence. Adapter records only verified-hash stamp in signed session cookie guest_unlocked_{folder}; HTTP/sockets reauthorize current policy. [GUEST_ENTRY](GUEST_ENTRY.md).
- **M04ad OverlayWindows: ** HWND registration/binding and original-style snapshot belong to runtime/Windows adapter, not DB/config. No desktop receipt/outbox. Restart creates new registration IDs; controlled shutdown restores existing-window styles. Process crash cannot guarantee restoration. [OVERLAY_WINDOWS](OVERLAY_WINDOWS.md).
- **M04ae Presence: ** PresenceWork reads current accounts/projects/membership/document-entry links. Connections/subscriptions/selections/revision/stream_id are process-local; no heartbeat/presence history. Restart needs reconnect, not state migration. DB reads/delivery run outside registry lock. [PRESENCE](PRESENCE.md).
- **M04af ReviewDocuments: ** Explicit preparation reuses importer documents/plans/baseline/EditService. New-target adoption commits history/TM/outbox/receipt with entries. Plan surface separates review from guest import; old plans default to import. Page GET neither writes nor durably snapshots nor reads source/output. [REVIEW_DOCUMENTS](REVIEW_DOCUMENTS.md).
- **M04ag RecipeSources: ** No DB/file migration. Bounded snapshot reads do not import entries. Existing projects remain; new create conflicts with occupied disk locations. Do not register private existing directories using create. [RECIPE_SOURCES](RECIPE_SOURCES.md).

## V13 — browser-session registry

browser_sessions stores token hash, user_id, stamp, unique login_key, expires_at, revoked. revoke_browser_credentials trigger revokes sessions atomically with password-hash change/deactivation. Existing data remains; old cookies require login after upgrade. Application rollback restores pre-V13 backup, not just ledger. V12→V13 tests account preservation, partial-DDL rollback, re-upgrade, integrity_check and newer-schema rejection. [SESSIONS](SESSIONS.md).

## V14 — job-control revisions and receipts

`translation_jobs.control_revision` starts at 0; trigger increments on state/cancellation-flag changes, including runner/SDK. `job_control_operations` stores command identity/actor/job/fingerprint/original response. State/receipt commit atomically; replay does not rerun. Durable receipts are excluded from job-payload compaction. Existing batches/results/history remain. V13→V14 tests preservation, partial-DDL rollback, re-upgrade, integrity_check and old-registry rejection. Restore matching DB/source for downgrade; back up via [OPERATIONS](../OPERATIONS.md). [JOB_CONTROLS](JOB_CONTROLS.md).

## V15 — job creation/reset receipts

`job_submission_operations` binds operation_id, actor, project, command fingerprint and original public response. Receipt/new job/batches/missing-entry import/predecessor cancellation commit together. Durable table is not payload-compacted; V14 receipts stay unchanged. Existing jobs/targets are not rewritten. Tests cover interrupted DDL, V14 preservation, retry/integrity. Downgrade restores matching DB/source. [JOB_SUBMISSIONS](JOB_SUBMISSIONS.md).

## M05b.2a — global pause, SQLite V16

queue_pause_operations stores actor, operation_id, scope revision and original result. All state/pause-flag changes and receipt share commit; rollback covers earlier jobs too. Sources/targets/TM unchanged. Retry excludes newly added/resumed jobs. Receipts have no TTL; [JOB_RETENTION](JOB_RETENTION.md). V15→V16/interrupted DDL/preservation/re-upgrade/downgrade refusal: `test_migrations.py`. [QUEUE_CONTROLS](QUEUE_CONTROLS.md).

## M05b.2b — global-start manifest, SQLite V17

queue_start_operations records actor/state; queue_start_items freezes file scope/results; queue_start_fence prevents publication of a scan begun before global Stop. Each step commits import/job/result together; a savepoint rolls import back before recording element refusal. Manifest has no secrets/text, no TTL per [JOB_RETENTION](JOB_RETENTION.md). V16 receipts remain; replay fills interrupted_starts=0. V16→V17 tests DDL interruption/reapply/integrity/downgrade rejection. Active installation was not migrated; deployment needs matching code/data backup. [QUEUE_STARTS](QUEUE_STARTS.md), [ADR 0047](../adr/0047-resumable-queue-start.md).

## M05b.3b — payload retention, SQLite V18

Job_retention_operations stores actor/operation_id/whole-body hash/result/time. Compaction and receipt share credentials/write transaction; selected scope freezes cutoff/revision. Existing payloads are not migrated; V14–V17 receipts/manifests stay. No TTL, automatic cleanup or ID deletion. State/revisions/unit_count/attempts remain. Interrupted DDL rolls back table/ledger; tests cover manifest preservation, integrity and re-upgrade. Downgrade is rejected. No active/private data migration or cleanup. [JOB_RETENTION](JOB_RETENTION.md).

## R02/F30.2 — task read state, SQLite V19

`task_reads` binds actor/task marker; CASCADE FK deletes it with task. Indexes serve actor reads/list sorting. Existing tasks/receipts remain. Explicit authorized endpoint imports old browser markers; [TASKS](TASKS.md) specifies limits/retention. Interrupted DDL rolls back table/indexes/ledger; retry tested. Code through V18 refuses V19. Deployment needs consistent code/data backup and copied-data trial via [OPERATIONS](../OPERATIONS.md). Active installation was not migrated.

## K03 — device credentials, configuration 2

[One-time configuration migration](CONFIGURATION_SCHEMA.md) removes folder-bound LOCAL_DEVICE_GENERATIONS. New credentials/revocation use project_id and need token reissuance. SQLite stays V22; native preferences/drafts keep ID keys.

## K05a — initial translation state, SQLite V23

V23 creates project-ID-bound `translation_baselines` and file-migration ledger `queue_adoption`. Copied job snapshots lose unused legacy_adopted counter; states/batches/responses/receipts stay. Under installation lock, bootstrap atomically adopts evidence before queue start; after success it never rereads markers. [Format/conflicts/retry/restore](QUEUE_MIGRATION.md).

## K05b — project context, SQLite V24

`context_adoption` and `context_import_attempts` close adoption of prompts/characters/glossaries. Bootstrap moves them to v2 aggregates; services read SQLite only. ZIP import explicitly adopts context inside project transaction. [Rules/report/retry](CONTEXT_MIGRATION.md).

## K05c — speaker images, SQLite V25

`avatar_adoption` records one-time inventory; `avatar_imports` stores durable publication intents; `avatar_import_events` stores history. After plan commit, images publish without overwrite. Exact hash identifies interrupted publication after restart. Avatar reads no longer use old aliases. [Migration/manual assignment/restore](AVATAR_MIGRATION.md).

## K07a — access and roles, SQLite V26

ACL/roles reference `projects.id` through FK, with no folder alternative. V26 maps the exact existing catalogue, including retired projects, preserving grant IDs/times/authors and AUTOINCREMENT high-water. Unknown folders, conflicting metadata or extensions to modified schemas block migration; arbitrary SQL is not cloned. Public accounts expose `projects` and `project_roles` keys as IDs. Other relations follow [K07b–f map](PROJECT_ID_RELATIONS.md); V1–V25 are frozen.

Runner explicitly supports `Migration(..., rebuild_foreign_keys=True)` for parent-table rebuild. FK is disabled only in its private migration connection before BEGIN IMMEDIATE, following [SQLite procedure](https://www.sqlite.org/lang_altertable.html#otheralter). Create new table, copy data, drop old, rename new; never rename old first. Migration recreates known indexes/triggers after contract checks. Runner performs complete `foreign_key_check` before data/ledger commit; violation/exception rolls everything back. Runtime connections still enable FK. Cascading-child preservation, rollback after DROP and missing-parent cases: `test_migration_rebuild.py`. This capability itself does not execute K07b.

## K07b–d — documents, files and collaboration, SQLite V27–V29

V27 moves dialogue/history/comment variants to document/entry FKs. V28 moves status/assignment to document FK, groups to ordered document membership, TM/generation to project FK. V29 covers tasks/notifications/chat/images: live targets have FKs; history/receipts survive detachment; image publication keeps immutable path snapshots. Tasks/notifications do not duplicate the current document-entry relationship. Complete offline preflight covers V25–V29 without another writer. V1–V28 are frozen; new work only adds the next migration. [Relation map](PROJECT_ID_RELATIONS.md), [V29 collaboration](COLLABORATION_IDENTITY.md).

## Current registry boundary — V66

The earlier sections are a selected chronology, not a complete list of migrations through V66. Migration 66 (`private-assistant-project-navigation`) adds nullable `ai_assistant_turns.navigation`; existing rows retain NULL and their original answer, state, usage and reservations. Navigation resolves current project-owned identities under current permissions; it does not authorize content edits. The earlier migrations remain append-only. See [assistant contract](AI_ASSISTANT.md) and the registry source above.
