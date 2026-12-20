# File list and entry location

M04e, 25 September 2026. [OpenAPI](../../schemas/file-catalog.openapi.json), [ADR 0018](../adr/0018-file-catalog.md).

## HTTP contract

`GET /api/v1/projects/{project_id}/files` returns `{success:true,project_id,files}`. File fields: file_key/entry_count/translated_count/synced/missing/status/pipeline_status/assigned_to/has_attachment/document_id/workflow_revision. Since M04k, unregistered sources may have null ID and revision 0. Known documents use shared status/assignment revision. [Resolve/writes](FILE_WORKFLOW.md) never happen automatically during catalogue GET. assigned_to is NULL or `{user_id,username}`. Filenames are relative project keys, not host paths; configuration metadata is excluded.

Existing semantics remain:

- Sorted disk files matching assigned recipe extensions come first, even before DB import.
- Sorted registered documents absent from scan follow with missing: true, including after extension-assignment changes.
- synced means canonical entries exist, not disk equality.
- translated_count counts nonempty targets different from source regardless of workflow; NULL source retains prior SQL semantics.
- Missing metadata defaults to incomplete/untranslated/no assignment/no attachment. Empty documents remain after source disappears, preserving ID and synced: false.
- Found files explicitly have missing: false.
- Assignment reflects stored record even after assignee deactivation/grant loss. FileWorkflow validates eligibility for new writes.

`GET /api/v1/projects/{project_id}/entries/{entry_id}/location` returns `{success:true,project_id,document_id,file_key,entry_id,unit_id}`. Entry must belong to current project/canonical document; location works without disk source. No source/target content returns. entry_id is positive signed64 integer, not external unit_id.

Both GETs reject query parameters. Stable project ID comes from bootstrap/Projects API, not a body folder/alternate scope.

```js
const root = `/api/v1/projects/${projectId}`;
const inventory = await scriptNekoApi.request(root + '/files');
const target = await scriptNekoApi.request(root + `/entries/${entryId}/location`);
// Pass target.file_key and target.entry_id to editor navigation.
```

Errors: 400 invalid input, 401 no authorized session, 403 current account rights, 404 unknown/retired project or foreign entry, 409 recipe assignment changed during scan, 503 disk/DB. Errors are not empty lists; reads may be retried. Neither operation triggers translation/import/export/migration.

## Authorization and consistency

FileCatalog requires current active administrator/member or current editor guest grant. Password rotation/guest disable/grant removal apply without restart. Access is checked before scan and again before final DB read; unauthorized requests never scan. Location lookup checks project/entry in one read transaction.

Filesystem scan holds no SQLite transaction. Afterward service reloads project, compares folder/recipe assignment, then reads counters/status/assignment/attachment presence in one transaction. DB snapshot is consistent; filesystem is outside it. Files created/deleted after traversal appear on next refresh. Recipe-content changes during scan are not versioned snapshots: scan uses objects loaded initially; final comparison checks assigned names.

Repository builds keys from document/attachment identities and merges in one query. Entries/status/assignment join through document_id, documents scope through project_id. Until K07d attachments retained exact-location join restricted to selected project folder. Service/repository use neither global db_mysql nor Flask. Existing idx_attach_file(project_folder, file_key) supports attachment presence without per-file full scans/new index migration. This is query-structure verification, not benchmarking.

## Disk sources

ProjectSources uses shared project_files extracted from editor_bp; other synchronization consumers use the same function. Scan skips output/output2/__pycache__/.git/msg and is_project_metadata. Extension matching is case-insensitive. No valid assigned recipes gives empty disk scan while canonical documents remain. Missing project directory also retains DB rows.

Content is not parsed: empty/invalid JSON still appears. Directory symlinks/junctions are skipped. A matching linked/unsafe file or directory-read failure returns 503 without partial list/path disclosure. Filesystem permission errors never mean no files. This does not protect against malicious concurrent path replacement between check/use.

DashboardFiles intentionally stays separate: different skip rules, recipe matching and parsed status/progress would change editor behavior/cost. ConfigurationFiles reads project settings, not inventory. There is no cache/pagination; full listing can be slow on large projects but holds no DB lock while scanning. Recipes reload as before.

## Frontend and migration

Tree/groups/post-sync refresh/queue exit use projectApi('/files'). Tasks use new location path; notifications with resolved file_key/entry_id retain navigation. No plugin API/SDK change; theme factories/test fixtures use v1.

loadFiles accepts newest read only. Failure preserves tree/form and shows #file-list-status with retry. Startup never treats failed/stale reads as an empty project. If background sync superseded startup, startup rereads before file selection. Initial retry restores selected/last file; successful background sync can resume startup. Manual retry during sync cannot start twice. Failed post-sync refresh does not reload current translation. Host adds status alongside #file-list; DOM 1 unchanged.

R02/F18.1 gives rows button role/tabindex/full-key accessible name/aria-pressed immediately, without mobile enhancer. Stable row IDs preserve focus after replacement, like assignment IDs. Refresh restores only the control focused at render. Retry moves focus to durable named status before disabling; background reads also preserve removed-button focus. Late responses cannot steal focus. Mobile selection closes drawer/returns to trigger; desktop keeps row focus. Background sync never closes drawer.

Removed without aliases: GET /editor/{folder}/api/files, /api/entry/{entry_id}, their handlers and db_mysql editor_list_files/editor_files_with_attachments/editor_list_file_statuses/get_file_pipeline_statuses/get_file_assignments. editor_get_entry had other consumers and awaited migration. Original milestone kept V7 without DDL/data rewrites. Tests alone read unimported-file metadata directly in fixtures rather than preserving production facades.

## Evidence and limits

test_file_catalog.py local/team covers merge/status/assignment, no mutation/parsing, missing sources, scoped lookup, grant/password rotation during scan, no SQLite lock, recipe changes/retirement/safe errors/validation/schema. test_file_catalog_ui.cjs covers startup/refresh errors/retry/late responses/task-entry navigation. R02/F18.1 adds 390/1280 keyboard row focus/refresh/Enter/Space/sync/repeated failure/success/focus changes while pending. Assignment-row dependency runs in Chromium/Firefox/WebKit; PROGRESS records results. Guest/role/workflow/frontend tests migrated with consumers. [E11_RESULTS](E11_RESULTS.md) records historical results. These are not full-private-project performance or physical-phone acceptance.
