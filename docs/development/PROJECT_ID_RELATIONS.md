# K07 — Project identity map and relation migration

Implementation audit, 02.10.2026, base `439cef3`, SQLite V25. This is the historical
starting map; K06 and K07a–f are integrated. The V31 checkpoint also includes
H04's query-clock fix; the relation model was implemented in V30. Tables and
folder-based interfaces below describe the historical starting point.
The current model is in [DATA_MODEL](DATA_MODEL.md), with evidence in PROGRESS.

The audit checked migrations and the schema **recreated from scratch in a temporary synthetic
database**, repositories, services, HTTP/file adapters, bootstrap, SDK, browser/native
clients and import/retirement/backup. That schema has 69 tables (including
`sqlite_sequence`), 20 with `project_folder`, 9 with `project_id` and 4
with `document_id`. These are not bug counts: some tables are historical
evidence only; some data already has the correct FK. No private database
or project was opened. Evidence files `.artifacts/k07-schema-inventory.json`,
`k07-all-relations.txt` and `k07-ddl-inventory.txt` are not part of the release.

## One target contract

- `projects.id` is the sole project identity. Preserve existing IDs,
  including tombstones (`metadata IS NULL`). `folder` and `storage_key` remain
  storage attributes, never substitutes for an FK or permission.
- A document has `documents.id`, `project_id` FK and relative `file_key`.
  Dialogue references `document_id`; its project follows from the document. Do not add
  another independent `project_id` to the same dialogue.
- A service/repository accepts an unambiguous ID or typed authoritative
  project/document object. Remove `by_folder` and `project_or_folder` arguments.
  File adapters receive the resolved identity's location; they do not find
  projects from arbitrary paths. A shared transaction resolves ID and permissions.
- An HTML page may have a readable directory name in its URL if its adapter
  uses an explicit exact existing-directory resolver. This is a separate location
  boundary. Downstream commands, permission cookies, caches and events use IDs.
  There is neither “try ID, then folder” heuristics nor a public API alias.
- A project/document FK does not automatically delete history on project
  retirement. Do not recreate projects from arbitrary runtime rows.
  A missing relation blocks migration with a report instead of generating a new UUID.
- One batch includes migration, all writers/readers and contracts.
  Do not leave parallel old/new-field writes.

## Active SQLite relations

DDL sources: [migrations](../../src/scriptneko/adapters/persistence/migrations.py),
[legacy_schema](../../src/scriptneko/adapters/persistence/legacy_schema.py) and
`*_schema.py` modules. Frozen V1–V25 migrations must not be edited.

| Historical state | Writers / consumers | Target relation and migration condition |
|---|---|---|
| `translator_project_access.project_folder`, UNIQUE(user,folder) | `projects` grant/revoke/list; `edits` authorize; accounts, chat, tasks, notifications, file_workflow, project_exports, dialogue_discussion | `project_id REFERENCES projects(id)`, UNIQUE(user,project_id). Preserve grant IDs/times/authors and admin/member/guest distinctions. |
| `translator_user_project_roles.project_folder` | `projects` set_roles; `edits.effective_roles`; accounts and workflow | PK(user,project_id,role), project FK. Global roles remain separate; project override keeps its meaning. |
| `translator_editor_entries(project_folder,file_key,unit_id)` | `adapters/editing.py`, `document_transfers.py`; edits, queries, review_documents, file_catalog, hook_pairs, presence, speakers, statistics, exports repositories | `document_id REFERENCES documents(id)`, UNIQUE(document_id,unit_id). Preserve `id`, revision, order, source/target, lock/status, author/IP and all history. Explicit import creates documents, not a project-guessing trigger. |
| `translator_editor_file_status(project_folder,file_key)` | `file_workflow`; file_catalog/statistics | `document_id` as PK/FK. Do not confuse completion status with pipeline_status or lose updated_by/updated_at. |
| `translator_file_assignments(project_folder,file_key)` | `file_workflow`; file_catalog | `document_id` PK/FK. Include documents without entries; catalog preflight must not inspect entries alone. |
| `translator_editor_file_groups.project_folder`, JSON `file_keys` | `file_groups` save/delete/list | `project_id` FK; ordered document membership with FKs. `file_key` may remain a public location projection, not a JSON relation. Preserve order and missing files. |
| `translator_translation_memory.project_folder` + locales/source UNIQUE | `edits.memory`; `translation_memory` reads/cache | `project_id` FK, UNIQUE(project_id,source_locale,target_locale,source_text). Preserve IDs, text, usage_count, last_used_at and author. Migration neither “repairs” nor merges similar sentences. |
| `tm_generations.project_folder` and three TM triggers | V4 triggers; `translation_memory.context` | `project_id` PK/FK; new-schema triggers and caches keyed by ID + language pair + revision. Do not reset revisions. |
| `translator_tasks.project_folder`, optional entry_id/file_key | `tasks` create/update/page/mark_read/notify | `project_id` FK; optional document/dialogue must reference the same project. Do not infer dialogue from unit_id alone. Preserve task IDs, revision, categories, assignment and task_reads. |
| `translator_editor_notifications.project_folder`, entry_id/file_key/task_id | Writers `tasks`, `dialogue_discussion`; reader `notifications` | `project_id` FK, explicit destination; task/entry/document must match the project. Historical notifications may target deleted objects: retain evidence without false links. Preserve IDs/is_read. |
| `translator_chat_groups.project_folder` | `chat` groups/membership/contacts/delivery | `project_id` FK. Preserve group IDs, revision, members, messages and group_reads. DMs stay account-global; do not add a project to them. |
| `translator_editor_attachments` duplicates entry_id + folder/file_key | `attachments`; file_catalog, queries; `attachment_images` opens files | `entry_id` is the source of project/document identity. The host resolves file location through the document; preserve attachment IDs/filenames/authors and actual bytes. |
| `attachment_operations`: project_id without FK + folder/file_key/entry_id | `attachments` reservations/receipts; diagnostics and event dispatcher | Add a verifiable project/target relation for active reservations. File location is a publication snapshot, not alternative identity. Completed receipts must survive attachment deletion. |
| `attachment_cleanup(project_folder,entry_id,filename)` | After-DELETE trigger; `attachments` cleanup | Cleanup tombstones reference project ID and a verified location snapshot. Entry/attachment may already be absent after DELETE: do not rely only on a cascading dialogue FK. Preserve retries/path boundaries. |
| `translation_jobs`: project_id FK + folder/file_key, unique active(folder,file) | jobs, job_preparation/translation_jobs, controls/submissions, queue_starts, dashboard | `project_id` already governs permissions. Move latest/summaries/active uniqueness to project+document IDs, never folders. For imported jobs, create the document explicitly before publication; path snapshots are provenance. |
| `chat_outbox.project_id` without FK | `chat` record/delivery | Project FK, preserving outbox ID/retries. Do not make DM visibility depend on a new project FK in messages themselves. |

## Keys hidden in history and serialized data

| Data | Historical meaning / consumer | Decision and acceptance evidence |
|---|---|---|
| `translator_edit_history.file_key = folder + '/' + file_key` | `edits.history` still writes the review projection; `review_discussion.history` reads it | Explicit `document_id` + `unit_id`, preserving history IDs/text. Do not merge with `translator_editor_history`: both histories already exist with different contracts. |
| `translator_comments.file_key/unit_id` | Review: folder/file + unit_id; editor: `__editor__` sentinel + text entry_id | Explicit comment kind and document/unit or dialogue relation. Recognize sentinel before path parsing. An orphan/malformed key must not automatically become another project's comment. Preserve comment IDs/times/comment_operations. |
| `edit_operations`, comment/task/file-group/file-workflow/job/queue receipts | operation_id/fingerprint protect retry; result may contain a historical target projection | Change neither fingerprint nor intent. Preflight checks result, current target and actor identity separately. If a new public projection is required, use a one-time deterministic migration with same-operation retry tests; no runtime old-command converter. |
| `edit_outbox.payload.entry` | V20 converts top-level project_id, but nested entry may still contain project_folder | Current event uses canonical ID + explicit public snapshot, without private SQL-row leakage. Preserve event_id, receiver deliveries and exactly-once local application; do not resend an already-delivered event. |
| `queue_start_items.scope` | JSON has project_id, folder, file_key, revisions/hashes; pending manifests continue after crash | project_id remains authoritative. Verify existing folder snapshot, source_hash and recipe consistency. Never rebuild a manifest from current files. `queue_starts.start_result/recovery` returns folder as error description: ID should identify the target, folder may describe it. |
| `translation_batches.snapshot.request` | V20 already has project_id/file_key; retention may remove requests | Do not import deleted requests. Review active snapshots, attempts/uncertain/results and leases; K07 does not retry paid dispatch. |
| `document_import_plans`, baselines, export_artifacts | Document FKs; payload/revisions/recipe/hash identify approved snapshots | Preserve IDs, hashes and applied results. Verify document consistency; do not regenerate exports during migration. |
| `translation_baselines` | FK(project_id), file_key and payload; V23 adoption | ID+file_key remains valid before import; do not create artificial entries. Check hashes/adoption report. |
| `context_import_attempts`, `avatar_imports/events` | Existing project FKs and V24/V25 adoption evidence | Preserve conflict/completion reports without adopting old files again. |
| `projects.metadata.folder`, _configuration, _glossaries, _archive_import | Folder repeats storage attribute; context already in SQLite; upload receipt has no project | metadata.folder must match projects.folder. Bind import receipts to the created project ID; upload creates a new project, not a heuristic update of an existing one. |
| `import-recovery/*.json`, retirement intent, backup manifest | Directory/receipt/inode ownership evidence, backup/crash-recovery formats | Retirement already has project_id + folder + directory_id. Import publication needs explicit ID binding and DB consistency. Folder/inode remain location evidence and must not be removed mechanically. Restore retains installation-id, ledger/database; rebind inode only from an authorized manifest. |

## Historical evidence without a normal writer/reader

No normal runtime V25 reads/writes were found for
`translator_dialogue_files`, `translator_dialogues`, `translator_dialogue_history`
or `translator_editor_sync_meta`; they remain in the frozen baseline/catalog
migration. `legacy_glossary_v3` and `legacy_translation_memory_v3` are pre-V4
copies. `translator_glossary` supplies explicit context adoption, not the normal
glossary (which is `_glossaries` in metadata).

Do not delete this data to obtain a clean grep result. Its catalog/historical IDs
participate in counts/backups. If absence of reads remains
confirmed in final audit, it stays read-only evidence or is
explicitly moved to an archive with a documented format; it is not a second
working model. This permits neither the old API nor dual runtime writers.

## Service, adapter and client boundaries

| Historical location | Problem / source of truth | K07 work |
|---|---|---|
| `ProjectsRepository.get(identity,by_folder)` and `ProjectsService` get/status/languages/members/assign | One argument has two meanings; access/roles still use folders | Repository/service accept IDs only. Separate exact location resolver at page/creation boundaries, without a use-case flag. |
| `ProjectCatalog.get(folder)` and `ProjectRecipeCatalog` get_project_by_folder / project_or_folder | Trusted adapter receives metadata, but its interface is ambiguous | One ID catalog; recipes receive a resolved project/document. Change all call sites together, including factory.file_recipe. |
| `ProjectConfiguration.context(folder)` and `languages.language_pair(conn,folder)` | Provider language context still resolves by folder | Context by project_id in one transaction. Missing project/metadata gives an explicit error, not a default language pair. |
| `TranslationJobs.create_file/prepare_file` | Project extracted from path, then catalog/by_folder lookup; latest by folder | Prepare from authoritative project + relative file_key; disk paths belong only to adapters. Preserve pre-publication revalidation. |
| `Editing` import/entries and `DocumentTransfers` | Row import/lookup by folder+key | Use case explicitly passes project/document IDs. Create document in the same transaction; remove `editor_document_identity` from the normal writer. |
| `FileCatalog`, workflow, queries/review, speakers, statistics/export repositories | Public API has IDs, but internal joins return to folders | Query by document/project FK; preserve pagination, limits, snapshot/revision and missing files. |
| `PresencePolicy.project(...by_folder)` and Presence emit/broadcast/allows | Subscription uses ID, authorization/delivery still uses folder | Project ID in policy, subscription, emit and chat_delivery. Check ACL at publication; no permission cache after revocation. |
| Factory edit/attachment callbacks, hook_lookup, dashboard_files | Memory invalidations/state keyed by folder; callback uses event.entry.project_folder | Cache/callback by ID; catalog resolver only before I/O. Document-data keys use ID or project ID+relative key, not global folder/file relations. |
| Browser `rememberPosition`, editor_last_file/idx and launch_exec/overlay preferences | Navigation/launcher preferences still use folder keys despite K06 scoped commands/drafts | Project preferences by installation/account or guest/project ID; documents by ID. Historical positions are not mutations but do not transfer automatically to same-named projects. Recover launcher paths explicitly; do not launch the OS in tests. Theme/language preference stays global. |
| `GuestEntry.page(folder)` / Statistics page | HTML page resolves a location name | Exact resolution in the page adapter, then services by ID. A folder-based HTML URL alone does not prove an old API. |
| HTTP guest_entry/project_session and factory | `guest_unlocked_ + folder` session authorization key | Bind stamp to project_id, migrate all reads/writes together. Historical cookies grant no automatic new consent; explicit unlocking is required again. Preserve K06 guest-actor namespace. |
| Accounts public `projects` and `project_roles` | `/api/v1/users` returns folders and a folder-keyed map | One project-ID projection with separate label/folder. Migrate admin UI, OpenAPI and Python/JS contracts in one batch, without another field alias. |
| Notifications public `project_folder` and editor-notifications/dialogue-editor | Client compares folders and builds task/entry links | Public project_id + document/entry/task IDs and explicit label. Historical folder projection cannot select command targets. |
| Entry edit/conflict/results and outbox | `Edits.apply_in_work` returns private rows with project_folder | Explicit public canonical-identity snapshot; test all clients/OpenAPI/native/hook adapters together. Historical location stays in DB/evidence, not public SQL rows. |
| SDK 2/plugin API 2 and Device API 2 | TranslationRequest, ActionContext and device transport already use project_id | Add no compatibility layer or accidental ID-meaning changes. Test public SDK/examples with new internal consumers. |
| Native `windows._acquire_single_instance(folder)` | Production search finds a definition without a call site; transport already uses IDs | Confirm nonuse during launcher acceptance; remove dead helper or name the actual identity. Do not classify a parameter as active authorization without evidence. |
| Export/retirement/restore | Folder/manifest needed for safe I/O | Permissions/history state by ID; paths from resolved location. Check tombstones, publication journals, hashes and restart without deleting unknown files. |

## K07 vertical-batch order

1. **K07a — Preflight and access relations.** Migration report with a frozen
   count/ID manifest, exact folder/document map and unresolved-relation
   list. Then append-only access/project_roles FK migration and all
   use cases/authorization/accounts/public projections.
   No automatic identity creation for orphaned data.
2. **K07b — Documents, dialogue and history.** Entry/document FK, import, review,
   edit/export, both histories, comment separation, related receipts
   and outbox. Disable project-creation-by-entry trigger. Accept editor,
   review/native/SDK, conflicts, locks and lost-ACK retry.
3. **K07c — Files and translation memory.** Status/assignment, group membership,
   file catalog/queries/speakers/statistics and TM/generation/cache/languages.
   Preserve documents without entries, missing files, locales and usage_count. Migrate import/export
   with the schema, without dual writers.
4. **K07d — Collaboration and resources.** Tasks/reads/notifications, chat groups,
   attachment operations/cleanup, presence and guest sessions. Verify project–document–
   dialogue/task consistency, ACL revocation during active sessions,
   realtime recipients and historical missing targets.
5. **K07e — Queue preparation and file adapters.** Jobs/latest/unique
   scope, source preparation, project context/catalog/recipes, queue manifests,
   hook/dashboard invalidations and project navigation/launcher preferences.
   Receipts, uncertain dispatch and snapshots
   preserve intent. Do not generate a new manifest after process interruption.
6. **K07f — Import/retirement/backup and final ID audit.** Verify
   publications, retired projects, evidence-only tables, archives, restore and
   all callers/schemas/examples. Current-model documentation
   must describe target code; old findings must be explicitly historical.

Assign later migration numbers from the actual shared HEAD (at this checkpoint,
V30 after K07e). Each batch has one production path. The next
batch starts from the accepted predecessor commit. H04 is the full gate after K07f;
before then, test only the changed vertical batch and dependent contracts.

## Preflight, integrity and acceptance scenarios

Preflight runs offline under the data-directory lease on a copy made by
the existing backup adapter. Reports provide schema-ledger/installation-id hashes,
input hash and counts plus ID/row hashes for every migrated collection.
They expose neither private names nor content; verified backups include
versions/ledger.
The map comes from the existing project/document catalog, including retired entries.
Documents without entries are also found through statuses, assignments, history,
tasks/attachments and file groups. Exact mapping does not use casefold to
guess relations: name/case/Unicode collisions, invalid keys,
unknown projects, dangling entry/task/comment, contradictory ID/folder and invalid JSON
are reported for resolution. Resolution is explicit, versioned and bound
to specific unchanged records; changed input invalidates the decision.

Required evidence for each relevant batch:

- Before/after inventory: identical project/document/entry/history/task/comment/
  attachment/group/job/batch/attempt/event/operation IDs and matching row counts.
  Converting a text key changes only its relation, not content/time/author.
  If a new table normalizes JSON membership, compare member set/order
  using a separate manifest, not table counts alone.
- TM: source, target, locales, usage_count, last_used_at and generation without loss.
  Count historical copies separately, without merging into active TM/glossary.
- `PRAGMA integrity_check = ok` and violation-free `foreign_key_check`. Check indexes,
  UNIQUE/CHECK, TM triggers and relation boundaries with invalid insert/update
  attempts in a synthetic database. A successful SELECT is insufficient.
- A crash during schema/data rebuild leaves the old ledger and full old
  state; restart performs one migration. Rerunning completed
  migration changes nothing. A post-commit/pre-ACK crash creates no second
  write, history, job, comment or publication.
- A stopped queue manifest, pending attachment cleanup/outbox and receipts
  survive restart; a started unacknowledged model call stays
  `uncertain`, without another provider call.
- Retired projects retain historical IDs; a new project inherits neither
  directory, ACL nor text. Ordinary import into an unknown directory grants no history
  access through a trigger. ACL revocation also blocks delayed callbacks.
- Restore pre-/post-migration backups into **new** directories;
  check file hashes, manifest and data. Rollback means stopping the host
  and restoring a complete backup with compatible code, never running
  an older binary on a newer database. Tests use no private installation.

Existing tests to extend: `test_migrations.py`,
`test_project_concurrency.py`, `test_projects_service.py`, role/member HTTP,
`test_edit_service.py`, `test_edits_http.py`, `test_dialogue_discussion.py`,
`test_review_discussion.py`, `test_document_transfers.py`,
`test_translation_memory.py`, `test_file_catalog.py`, `test_tasks.py`,
`test_chat.py`, `test_attachments.py`, `test_presence_workflow.py`,
`test_jobs.py`, queue tests, `test_project_imports.py`,
`test_project_retirement_recovery.py` and `test_recovery.py`.
Choose concrete scenarios for the changed batch at current HEAD;
this list maps dependencies, not executed suites.

K07a completed: V26 and all ACL/role consumers use IDs; offline
`tools/installation.py preflight` examines a verified-backup copy.
K07b completed 03.10.2026: entries have document FKs; both comment kinds
have explicit relations; review history uses document_id. Public receipts
and conflict/current have a closed 16-field projection; dialogue reads add editor_name
as field 17. Folder remains a private host-event attribute.
Migration preserves original values/revisions and delivery state;
it does not replace history with current entries. Evidence: PROGRESS and K07B_*.md.

K07c completed 03.10.2026: status/assignment references documents, groups
reference projects, and group membership references documents/ordered positions. TM/generation
has a project FK. Public relative file_keys derive from membership;
new writes explicitly register configured documents in their transaction.
There is no second JSON writer. V28 evidence in PROGRESS and K07C_*.md covers
preserved receipts, historical membership order/duplicates and counters/generation.
Preflight recognizes the correct file-group table
and historical missing documents/changed labels in workflow receipts.
An existing target's mismatching project still blocks the report.
K07d completed 03.10.2026: V29 binds collaboration/images through FKs,
separates history from nullable live references and persists publication paths;
task notifications have only task references. Realtime/guest grants
use IDs. [Runtime, migration and UI evidence](COLLABORATION_IDENTITY.md).
K07e completed 03.10.2026: V30, Jobs/manifest/SDK by document/project IDs,
without rebinding historical targets; preparation/publication check
context/catalog. Catalog/context/recipes/dashboard/cache and project
preferences use IDs. [Evidence](JOB_IDENTITY.md), [ADR 0053](../adr/0053-job-document-identity.md).
K07f completed 03.10.2026: one ID selector, explicit page/import resolver,
browser commands retain their target; publication/retirement/restore audit,
ambiguous-JSON rejection and current data map.
[H04](H04_RESULTS.md) passed 03.10.2026; E11.3 closed.
This map does not mean production-data acceptance.
