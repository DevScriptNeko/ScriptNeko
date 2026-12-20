# File assignments and workflow stages

FileWorkflow explicitly receives Actor/project_id/document_id/FileWorkflowWork factory. HTTP v1 maps current session to actor. Repository executes SQL on UOW connection, without its own commit/close. Status/assignment key is document_id FK; folder/relative key are not physical metadata columns. [OpenAPI](../../schemas/file-workflow.openapi.json), [ADR 0022](../adr/0022-file-workflow.md).

One BEGIN IMMEDIATE covers current ACL/actor role/receipt/revision/current stage/assignee eligibility/metadata/shared revision/receipt. Any exception rolls everything back. GET reads ACL/state/people in one SQLite snapshot.

## Ranks

A nonempty project-rank list replaces global ranks. Empty inherits global; both absent defaults to translator. Multiple ranks allow the highest permitted write stage. Administrator may write any stage. Current guests have translator level. Revocation/deactivation blocks the next command. If guest access remains enabled, an account without grant can enter as guest; its other global/project ranks do not apply.

| Rank | Highest writable entry/file stage |
|---|---|
| translator | translated |
| proofreader | edited |
| editor / administrator | approved |

Earlier stages are also allowed. File stage is separate metadata: it changes neither entry status/text/revision. approved maps compatibility status=complete; other stages map incomplete.

Administrator-only assignment organizes work, granting neither project access nor exclusive editing. Assignee must be active with explicit project grant, even if administrator:

| Current file stage | Required next-person rank |
|---|---|
| untranslated | translator |
| translated | proofreader |
| edited | editor |
| approved | any active granted account |

A granted administrator qualifies for every stage. Others need the exact required effective rank; a higher rank alone does not substitute for lower assignment eligibility. Stage/grant changes retain historical assignment without conferring rights; next assignment rechecks. Administrator may always unassign within an existing project.

## API v1 and file identity

Base `/api/v1/projects/{project_id}`; session actor, CSRF for writes. Query/extra JSON fields unsupported.

| Method/path | Input | HTTP 200 |
|---|---|---|
| GET `/workflow/members` | none | success, users |
| POST `/workflow/resolve` | file_key | success, workflow, users |
| GET `/documents/{document_id}/workflow` | none | success, workflow, users |
| PATCH `/documents/{document_id}/workflow` | status **or** user_id, revision, operation_id | success, workflow |

workflow contains document_id/file_key/pipeline_status/assigned_to/revision; assigned_to is null or user_id/username. users includes ID/name/account role/is_active/raw roles/inherited effective_roles, including inactive accounts. Menu filters inactivity/rank; write revalidates. Other editor people consumers (filters/chat UI) reuse this list.

[FileCatalog](FILE_CATALOG.md) includes document_id (null before registration)/workflow_revision while remaining read-only. A registered document survives missing disk source with its metadata. IDs cannot cross project boundaries.

For source without ID, resolve checks current ACL, scans outside SQLite, then rechecks ACL/recipe configuration inside transaction. Only a key returned by the catalogue's scanner receives identity. No parsing/content import. Existing identity remains; unique project/file_key makes concurrent/repeated resolve idempotent. Known IDs need no disk rescan. No receipt: resolve establishes identity only, without workflow changes.

Resolve key: 1–1,024 valid UTF-8 Unicode characters, relative `/` path. Reject empty segments, `.`/`..`, backslash, colon/NUL; DocumentsRepository also validates registration. Windows input is not normalized into another key. Unknown source without existing document returns 404, never arbitrary orphan metadata. Scan/DB are not atomic: source may disappear after scan; identity registration does not open/edit content.

Host status-write example:

```javascript
const body = {
  status: 'translated',
  revision: workflow.revision,
  operation_id: scriptNekoOperationId()
};
const result = await window.scriptNekoApi.result(
  `/api/v1/projects/${encodeURIComponent(projectId)}/documents/${encodeURIComponent(workflow.document_id)}/workflow`,
  {method: 'PATCH', json: body}
);
// Retain body with the same operation_id if the response is lost.
```

user_id is positive integer through 2^63−1; explicit null unassigns. Never send status and user_id together. revision is integer 0–2^63−2, not boolean/string/omitted. operation_id: 16–128 ASCII `[A-Za-z0-9_-]`, once per intent.

## Shared revision and retry

Status/assignment share document revision. Either write invalidates the other's old form. Every accepted new command increments by one, even for same value; dialogue data remains. Reads/operation replay do not increment.

Fingerprint covers project/document/full command excluding operation_id. Receipt key is actor/operation_id in workflow namespace. Identical replay returns original result without mutating SQL; changed data yields operation_conflict.

Replay first checks current access/rank for requested operation, then receipt before current document. Guest rotation/rank/activity removal/project retirement also apply. Receipt is historical and may show old assignment/status; it cannot restore removed assignments and does not re-evaluate historical assignee as a new write. GET retrieves current state. New assignment validates assignee in the same transaction as revision/stage.

| HTTP | Meaning |
|---|---|
| 400 | invalid fields/types/revision/operation_id/key/query |
| 401 | absent current project/guest grant, expired session |
| 403 | CSRF/current ACL/rank/activity/assignee qualification; role_forbidden for stage limit |
| 404 | unknown project/document in project or source |
| 409 | conflict: revision/source configuration; operation_conflict: changed command under same ID |
| 503 | unavailable DB/scan or draining server |

Errors include success: false/error; shared session/CSRF/draining gates may omit code. DB/path details stay private.

## UI and integration update

Assignment menu fetches file state/people together, never combines stale stage/new people. Error retains menu/intent; retrying same person keeps operation_id/revision. Reload fetches fresh snapshot/discards old intent. Closing ends local retry but cannot undo submitted request. Generation protects later menus from stale response.

R02/F20.1 trigger is a button with full-key accessible name, aria-controls/expanded. Neko exposes it without hover. Tab/Enter/Space opens/selects/unassigns; Escape closes on desktop/mobile. Focus returns to same-file trigger after post-write list refresh. Opening another file's menu does not change edited dialogue. If trigger disappears, mobile coordinator focuses available drawer control.

Status intent is per file. Same-value retry retains lost-ACK payload; different value creates new intent. Conflict requires explicit workflow refresh, never automatic new revision beneath old command. Catalogue refresh updates active metadata; in-flight write keeps its snapshot. Writes/reload block duplicate clicks. Late results cannot change a new file/navigate dialogue. Advance still applies entry status and moves only after success.

Removed without aliases: file_status/pipeline_status/assign/project_users routes under `/editor/{folder}/api/`; five db_mysql facades editor_set_file_status/set_file_pipeline_status/assign_file/unassign_file/get_project_users_with_roles; unused PIPELINE_STATUSES. Chat backend uses project repository for peers, retaining activity/admin filtering and chat permissions. Historical/orphan metadata test seeder is not an app/public-SDK entry.

## Migration and boundaries

V9 adds document_workflow_revisions/file_workflow_operations. Historical state reads revision 0 until first write; empty/NULL pipeline reads untranslated without GET repair. IDs/status/assignments/authors/times/orphan metadata remain. Receipts have neither document FK nor TTL, preventing old operations from reexecuting after deletion. Store grows with accepted operations; retention requires separate retry contract. Downgrade restores matching code/DB: [procedure](DATA_AND_MIGRATIONS.md).

SDK/DOM unchanged; no public plugin capability/realtime workflow event. Other windows refresh to read changes. Physical devices are separate scope. R02/F20.1 validates assignment/status/advance/retry in three Windows engines, 11 scenarios each; not iOS Safari/real team/sustained-load acceptance.

Evidence: test_file_workflow_http.py (local/team/ranks/grants/rotation/resolve/CAS/concurrency/rollback/retry/OpenAPI); test_migrations.py (V8→V9/interrupted DDL/backup/downgrade refusal); test_file_catalog.py (read-only GET); test_file_workflow_ui.cjs (mobile/conflicts/lost response/generations); literal-file test_frontend_ui.cjs scenario.
