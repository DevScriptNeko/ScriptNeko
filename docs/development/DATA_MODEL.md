# Data ownership — V44 model checkpoint

This inventory records the 10 October 2026 checkpoint after portable project packages. The schema reconstructed by the migration registry is authoritative, rather than historical table names; later migrations remain authoritative for newer modules. The older starting map and migration criteria are marked historical in [Project ID relationships](PROJECT_ID_RELATIONS.md).

## Active relationships

| Dataset | Identity and owner | Rule |
|---|---|---|
| Project | `projects.id`, Projects | Folder/storage_key are locations. A tombstone retains the ID and reserves the folder; it grants no access. Public DTOs use an allowlist. |
| Document | `documents.id`, project_id FK | UNIQUE(project_id,file_key). A game key is not an ID. Import explicitly registers a document; reading does not create relationships. |
| Dialogue | `translator_editor_entries.id`, document_id FK | UNIQUE(document_id,unit_id). The document determines the project, without a second independent project_id. Revision is monotonic; text/status/lock change it conditionally. |
| Edit history | `translator_editor_history`, entry_id FK | Committed changes, history, TM, receipt, and outbox share one EditService transaction. |
| Review history | `translator_edit_history.id`, document_id FK + unit_id | A separate, active dataset; do not remove it as duplicate dialogue history. |
| Comments | `translator_comments.id`, explicit kind | editor targets entry_id; review targets document_id+unit_id. CHECK prevents mixing variants. |
| TM | `translator_translation_memory`, project_id FK + locales/source | IDs, texts, and counters are retained. `tm_generations` and caches use project_id+language pair. Usage_count does not prove semantic agreement. |
| Configuration and glossary | `_configuration`/`_glossaries` v2 aggregates in projects.metadata | SQLite is the only writer. Reads do not synchronize CSV. Import/export/adoption are explicit, validated, and revisioned. |
| File status/assignment | `translator_editor_file_status`, `translator_file_assignments`, document_workflow_revisions | They target document_id; changing documents does not transfer an old file's assignment. |
| File groups | translator_editor_file_groups + file_group_members | Groups belong to projects; ordered members target document_id. |
| Task | `translator_tasks.id`, project_id, optional document_id/entry_id | FKs/guards verify targets belong to the project. A missing live target cannot attach the task to a new dialogue. Replies and task_reads target task_id. |
| Task-post media | `task_attachments.id`, task_id, optional comment_id | NULL comment_id means the author's post. A composite FK requires a reply from the same task. Bytes, hash, MIME, and receipt commit atomically with the post; thumbnails are cache derivatives. |
| Task-post reaction | `task_post_reactions.id`, task_id + optional comment_id | One current account reaction per post. Historical people/nicknames remain distinct after import; origin is local provenance, not portable authority. |
| Notification | `translator_editor_notifications.id`, project_id, target_kind | task/entry/none/chat targets are explicit. Missing targets retain evidence but lose their link. is_read and IDs remain. |
| Chat | translator_chat_groups + group_members/messages/reads | Groups belong to project_id; DMs remain global to accounts. Outbox delivery checks current access. |
| Attachment | `translator_editor_attachments.id`, entry_id and document_id | Guards require the entry's matching document. Operations/cleanup retain a verified cleanup location after target deletion. |
| Job | `translation_jobs.id`, project_id and live document_id | At most one nonterminal job per document. Terminal jobs may have document_id NULL; the original ID remains in source_context. They cannot take over a new document. |
| Batch/attempt | translation_batches.job_id, translation_attempts.batch_id | Results and application have durable operation IDs. Dispatched work without a received result becomes uncertain; restart does not silently repeat a paid call. |
| Queue | queue_start_operations/items, fence, pause receipts | The manifest freezes project_id, relative key, document_id, and revisions. NULL before first import is explicit. Retrying must not generate a different manifest. |
| Document plan/baseline | document_import_plans, document_baselines, document_id | Actor, hashes, recipe, revisions, and choices commit conditionally. An empty target does not authorize overwriting. |
| Export artifact | export_artifacts.document_id + hash/revisions/recipe | Immutable bytes and projection provenance; export does not create a second authoritative dialogue copy. |
| Account/session | translator_users, browser_sessions | Current role, activity, and stamp are checked for each operation. Global roles do not replace project ACL. |
| ACL/roles | translator_project_access and translator_user_project_roles, project_id | IDs only; grant removal does not depend on folder names. |
| Historical participant | package_people + package_attributions, project_id | Preserves authorship/assignment without creating accounts. Optional explicit mapped_user_id grants no access. Original labels survive re-export. |
| Historical vote | package_poll_votes, task_id + person_id | Counted alongside current votes without double-counting explicitly mapped accounts. |
| ZIP transfer | project_package_operations + project_package_parts | Owner, immutable intent, revision, and receipt. Import creates a new private project; deleting temporary bytes removes neither receipt nor project. |
| Portable plugin content | package_extension_payloads, project_id + plugin_id | Versioned envelope, composite ID maps, and durable publication plan. Missing plugins retain content as inactive data. |
| AI-attempt archive | package_ai_history, project_id + position | Optional read-only prompt/response evidence. It is not a job and cannot resume a paid request. |

## Receipts, snapshots, and locations

Edit/comment/task/chat/file-group/file-workflow/job/queue/attachment operations each have one current contract. Receipts retry the same actor command; they cannot bypass current permissions. Intent hash, operation ID, result, and timestamps survive migration; changing a projection does not invent a new command. `edit_outbox`, `chat_outbox`, and `event_deliveries` separate data commit from delivery. Retrying delivery does not create new history.

Private task/notification context_snapshot, job source_context, and cleanup storage_folder/file_key retain **immutable provenance**. They are not aliases for active relationships. Public target links require a current FK and ownership check. Available job details use job_id; administrators can also filter attempt history by project_id and historical file_key. Reading that history neither creates a document nor assigns results to it.

`translation_baselines` (project_id,file_key) and queue_adoption preserve explicit adoption of old progress. Before use, source hash, recipe hash, and approved entry pairs are checked. Mismatches block work pending review; releasing a baseline is explicit. See [Queue starts](QUEUE_STARTS.md).

Folders may appear in HTML-page URLs. Adapters use exact `at_location`; subsequent services accept IDs. Browser buttons retain the target from their rendered snapshot. A folder in a file label, ZIP name, or storage path does not become authority.

## Retained historical data

These tables are not the current editing model and have no runtime writers:

- `legacy_glossary_v3`, `legacy_translation_memory_v3`: exact copies from before language separation; no automatic merge into active TM.
- `translator_dialogue_files`, `translator_dialogues`, `translator_dialogue_history`: the earlier dialogue-parser model.
- `translator_editor_sync_meta`: earlier mtime/template_sig data; current import compares content and an explicit baseline.
- `translator_glossary`: input evidence for configuration adoption. Only explicit migration/import may read it; the active glossary uses v2.

`legacy_imports`, context_adoption/context_import_attempts, avatar_adoption/avatar_imports/avatar_import_events, and queue_adoption retain evidence of deliberate data transfer. Do not delete them as dead code. `projects.json`, old CSVs, and progress markers are also no longer writers after adoption. Changed evidence is not readopted on GET.

## File publication and recovery

ZIP import begins project creation, so no live catalog ID exists before commit. Import-intent version 1 binds the exact folder, upload receipt (account/token/ZIP hash/name), and directory identity. After commit, its receipt exists only in that project's row. A tombstone reserves the folder. This is neither a resolver for arbitrary existing projects nor a global API token. A retry without commit requires a matching directory and complete archive contents. See [Project imports](PROJECT_IMPORTS.md).

Withdrawing an existing project journals project_id, folder, and directory identity. Quarantine is removed only after reading the tombstone for the same ID. New files under the former name remain untouched. Backup normalizes state only in its own staging, consistent with its SQLite copy; it does not rewrite the source.

Backup manifests, import, and retirement reject duplicate JSON keys, including nested keys, and NaN/Infinity. Ambiguous evidence is neither adopted nor deleted. Backup/restore verifies hashes, complete file sets, and schema; restore publishes only a new directory. Older valid formats can be explicitly restored but gain no newer recovery privileges through fallback.

## Schema changes

V1–V31 form a one-time migration chain. Historical columns in migration code do not define the current API. A subsequent migration preserves IDs, content, authors, timestamps, receipts, and provenance; it checks FKs/integrity and rollback after process interruption. Unknown relationships are not repaired by guessing.

V31 restores three attachment query-clock triggers lost during the V29 rebuild. It increments the clock revision once so earlier pages cannot remain valid after unaccounted image changes. Rows and IDs in the other 68 tables remain unchanged; an unknown trigger under the same name blocks migration rather than being overwritten. Repair/rollback tests: [H04 results](H04_RESULTS.md). Upgrade and rollback require a complete backup with matching code. See [Operations](../OPERATIONS.md) and [Projects](PROJECTS.md).
