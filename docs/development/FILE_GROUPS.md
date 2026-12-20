# Editor file groups

A group is a stored ordered document list within one project. Public file_keys
is the sole relative-key input/projection. Storage uses project_id and
(group_id, position, document_id) membership, no second JSON copy. Groups neither
move files nor change access, and are not user/chat groups.

## APIv1

Base:`/api/v1/projects/{project_id}/file-groups`.
[OpenAPI](../../schemas/file-groups.openapi.json),[ADR](../adr/0021-file-groups.md).
Projects API supplies identity; host session supplies actor. No folder, user_id,
roles in payload/query. Every query parameter rejected; writes need CSRF.

| Method | JSON input | HTTP200 |
|---|---|---|
|GET base|none|success, groups|
|POST base|name, file_keys, operation_id|success, group_id, group|
|PUT base+/{group_id}|POST fields+revision|success, group_id, group|
|DELETE base+/{group_id}|revision, operation_id|success, group_id|

Group: id, group_name, file_keys, sort_order, revision. List order: sort_order, name
COLLATE NOCASE, ID. New revision0; each accepted PUT increments1 even for identical
values, except exact operation replay. PUT preserves ID/sort_order; no separate
API write for sorting.

Host JavaScript creation example:

```javascript
const result = await window.scriptNekoApi.result(
  `/api/v1/projects/${encodeURIComponent(projectId)}/file-groups`,
  {method: 'POST', json: {
    name: 'Chapter 1', file_keys: ['chapter/intro.json'],
    operation_id: scriptNekoOperationId()
  }}
);
```

All operation fields required; unknown fields invalid. Trimmed UTF-8 name1–255
characters, no NUL. file_keys≤10000 strings, each 1–1024-character slash-separated
relative path: no empty segments,./.., backslash, colon, NUL or invalid Unicode.
Count applies before deduplication; order retained/duplicates removed; empty groups
allowed. Files need not exist; forms retain missing/unsynchronized keys and
opening them has separate access checks. New commands register unknown exact
keys in same project/transaction; GET/receipt replay never register documents.
New-key NFC/casefold collision with another document is rejected, not silently
mapped/renamed. Historical migration requires existing unambiguous document maps,
retaining positions/old duplicates without guessing names.

revision: nonnegative integer, not boolean,≤2^63−2. Group ID: positive integer≤2^63−1.
Names unique per existing case-sensitive SQLite index. POST never upserts by name.

## Authorization, atomicity, retry

Reads require active admin, member or current unlocked guest grant. Inactive/
missing authenticated accounts cannot fall through to guest. Writes require
active admin. Guest password rotation/membership revocation applies next read.

FileGroups receives explicit Actor, project_id, FileGroupsWork factory, no Flask/
global runtime. Repository uses UoW connection without committing/closing itself.
ACL/groups read in one snapshot. BEGIN IMMEDIATE covers current project/actor,
receipt, revision, data/receipt write; exceptions roll back everything. Foreign group
IDs cannot mutate other projects.

operation_id16–128 ASCII[A-Za-z0-9_-], generated once per intent. Save exact payload/
ID for lost-response retry. Actor/operation ID identifies file-group receipt;
fingerprint binds project/group/action/normalized data. Exact replay returns
original result even after later modification/deletion, without recreating/deleting
newer state. Receipt is historical acknowledgement; GET for current state.
Different fingerprint produces operation_conflict409.

Current authorization precedes replay; replay precedes live-group lookup/document
registration. Revoked role/activity/retired project blocks even old results.
New operation on deleted group404; accepted DELETE replay succeeds. PUT/DELETE
CAS checks revision;409 requires reread/explicit user resolution.

| Status | Meaning |
|---|---|
|400|invalid type/field/ID/revision/operation_id/query|
|401|No admitted guest access/expired session|
|403|No current admin/member permission, inactive account, CSRF|
|404|Missing project/group in project|
|409|conflict revision/name; operation_conflict reused ID|
|503|Unavailable DB/stopping request admission|

Error: success: false, error, usually code; shared session/CSRF/shutdown gates may omit
code. SQLite details remain private.

## Form and tree

Panel/sidebar use v1 only. Uncertain saves retain draft; unchanged retry uses same
ID, changed input creates new intent. Form blocks concurrent clicks. Error refresh
explicitly discards draft/reads current data; conflicts never silently rebase revision.
Close/reopen/cancel ends form draft/retry but cannot undo an already-sent write.
Generations protect new form from old read/write replies. Sidebar rejects older
snapshots/preserves expansions. textContent/listeners render literal names/paths,
no injected HTML/handlers. Host fills optional old-compatible theme form IDs;
the recorded DOM contract remained1.

## Data, migration, integration boundaries

V8 originally added revision0/file_group_operations without rewriting names, IDs,
sort_order/lists. Its historical read tolerated malformed JSON as empty and skipped
nonstrings without repair writes; current ID-based relational membership is described
above. Downgrade requires matching code/DB backup per [migration procedure](DATA_AND_MIGRATIONS.md).

Receipt has no group FK/automatic retention: deleting a group cannot unlock old
intent. Original results remain and storage grows with accepted writes. Retention
changes need explicit retry-guarantee changes; never clear receipts during deletion.
No realtime events/public plugin capability; other windows see changes on refresh.
Host service access never authorizes plugin SQL.

Removed four /editor/{folder}/api/groups[/{id}] routes and
db_mysql.editor_list_groups/editor_save_group/editor_delete_group facades.
Integrations use project ID, complete fields, revision/operation_id. Old create_only/
POST upsert unsupported, no aliases. Tests: test_file_groups_http.py(local/team,
ACL, guest stamp, CAS, races, receipts, rollback, OpenAPI), V7→V8 migrations and frontend
file-group scenarios(mobile/themes, literal/missing paths, lost response, conflict,
form generations).
