# Batch replacement and source copying — M04n

Milestone2026-09-25. [OpenAPI](../../schemas/batch-edits.openapi.json),
[ADR](../adr/0024-bounded-batch-plans.md),[canonical writes](EDITS.md).

## Entry points and writer

`BatchEdits.preview(actor, project_id, kind, body)` builds plans;
`BatchEdits.apply(actor, project_id, kind, body, ip='')` applies explicit changes.
kind is replace/copy-source. Session/CSRF HTTP routes: POST project
/batch-edits/{kind}/preview and /apply under /api/v1/projects/{project_id}.
Both require current active admin, including local profile. Adapter supplies
actor/transport peer IP; body cannot select surface, actor, IP/project. Query/extra
fields rejected; catalog project ID, not folder/game name. At this migration,
SDK 1.1/themeAPI3/DOM1/DBV10 did not change.

BatchEdits compiles explicit Edit records/delegates to EditService with bulk/copy
surface; no second entry writer/receipt system. One transaction covers CAS, plugin
veto, history, TM, outbox/receipt. Any conflict rejects whole batch; status unchanged.

## Preview

Replace requires all 5 matching fields (Polish replacement is example data):

```json
{
  "find_text": "Hello",
  "replace_with_text": "Cześć",
  "case_sensitive": false,
  "whole_word": true,
  "use_regex": false
}
```

R02/F22 adds optional document_id/entry_status. Omitted means entire project/all
statuses; null/empty ID is not omission. Entry statuses: untranslated, translated,
edited, approved, not file statuses. Document ID1–128 characters/project-owned;
foreign/missing404. Other fields rejected; OpenAPI1.1.0, endpoint remainsv1.

Copy accepts only `{"only_empty": true}`; actual boolean, not0/1/string. Empty find
invalid; empty replacement deletes matches. Literal search escapes pattern and
whole_word adds word boundaries; regex ignores whole_word as before. Python re
semantics apply to case, Unicode, groups/replacement backreferences. Replacement
escapes/backreferences apply even with literal patterns; escape literal backslash.
Invalid replacement rejected even without matches.

Copy chooses nonempty sources, skips locks/source-equal targets; only_empty limits
empty/NULL targets. Replace includes changed locked entries/marks preview;
applying them423, never silently partial. Empty count0 plan valid; do not apply no changes.

Repository reads permissions, size/minimal columns in one transaction. Document/
status SQL filters apply before size preflight/text reads, not client-side plan
filtering. BLOB-byte preflight allows up to 4 bytes/character; actual Unicode lengths
checked afterward, so NUL cannot hide size/valid multibyte text keeps character
budget. Bounded regex process runs after transaction closes; service reauthorizes
before returning. Concurrent edits remain possible; plan revisions protect apply.

Response: success, project_id, kind, count, full edits and≤20 preview items. Edit example:

```json
{"id": 12, "document_id": "document-id", "expected_revision": 3, "new_text": "Cześć"}
```

Preview adds file_key, unit_id, old_text, is_locked; game key remains string. UI shows
≤160 old/new characters, but applies whole plan. Literal rendering.

## Apply and retry

```json
{
  "edits": [{"id": 12, "document_id": "document-id", "expected_revision": 3, "new_text": "Cześć"}],
  "operation_id": "unique-batch-operation-1234"
}
```

Each edit exactly4 fields. Entry ID positive≤2^63−1; revision0–2^63−2; document ID
1–128 characters. operation_id16–128[A-Za-z0-9_-], actor-unique. Duplicate entries,
wrong document/project, missing revisions/invalid Unicode rejected. Admin integrations
may prepare explicit plans; preview is not a signed bypass of current write rules.

Apply never recomputes regex/rereads whole project. Current access precedes
receipt, then CAS/target rules. Copy new_text must exactly equal expected-revision
source, checked **after** receipt lookup so later source change cannot block
acknowledgement of completed operation. Success: success, entries, operation_id, count.
Exact replay returns original, no extra history/TM. Same ID/different data409/
operation_conflict. Lost response/5xx: retry identical body/kind/project, no plan/
revision regeneration. Denial without receipt, including401/403/404/409, retains
original intent: current authorization denial cannot prove prior attempt did not
commit. New intent after conflict requires explicit local discard, current read,
new preview/approval. Discard must persist and acknowledge it does not undo server effects.

Errors:400 invalid including regex deadline;401/403 current admin/CSRF;
404 scoped target;409 conflict/operation_conflict;413 too_large;423 locked;
428 precondition;503 unavailable DB/worker. Conflict/locked include current;
SQL/DB paths never exposed.

## Work and memory bounds

- Snapshot≤100000 selected entries/8000000 source+target characters.
- Find1–2000 characters, replacement0–10000.
- Plan≤10000 changes,1000000 characters/target,8000000 total.
- Replace total transformed output≤8000000 characters.
- Regex process≤5 s including startup/computation/IPC,≤2 concurrent per host.
  No available slot503, explicit retry.

Bounds produce errors, not truncated lists. stdlib worker starts -I, accepts only
text/options via stdin, no runtime/DB imports; Windows no window. Timeout terminates/
waits child, not uncontrolled GIL-bound regex thread. No new library/separate service.
Output lengths checked incrementally. Backslash replacements also conservatively
precheck replacement length×(longest group+1)≤1000000 before expansion. May reject
a large backreference expression whose actual result is smaller, to prevent huge
single-match allocation.

## Client lifecycle and migration

editor-batch-edits.js is injected-state popup view; bootstrap retains DOM handlers.
batch-edit-client.js stores exact pending intent per installation/account-or-guest/
project/tab using BrowserScope.editor and scriptneko: batch-edits: v1:<JSON scope>.
Envelope exactly version 1, scope, records; kind record options, command:{edits,
operation_id}, preview. Validate full intent, document IDs, safe numbers/revisions,
options, uniqueness, Unicode/bounds, project/kind consistency. Store edits once plus
short preview. Reload restores retry/options, no automatic send. Changed options/
popup close invalidate unapproved preview; uncertain command must resolve before new plan.

Copy has separate Preview/Apply. Late results cannot navigate/regress revision/
erase newer draft. sessionStorage failure reports/blocks transport; intent remains
memory-only and manual retry first persists it. Foreign/damaged/concurrently changed
record remains untouched/blocks client, not empty. Failed clear after ACK retains
original command for receipt recovery. Invalid ACK IDs/content retain intent.
Old scriptneko-batch-edits:<user>:<project> never read/deleted/executed; historical
text may be explicitly copied into a new preview. Tab closure removes session;
this protects work, not backups, and large plans may exceed quota.

Removed editor bulk_replace, copy_source_to_target and dead facade, no aliases.
Use separate preview/apply, not dry_run. Apply accepts only explicit edits, not
search/old_text/embedded project_id. Compiled Edit fingerprints remain compatible
with stored bulk/copy receipts. Native/review/import retain distinct canonical
EditService surfaces. Tests: batch HTTP local/team, bounded replacement, client/UI;
[results/checkpoints/limits](../implementation/PROGRESS.md).

## Explicit UI scope — R02/F22

Neko selects whole project/imported document plus entry-status filter. Full path
appears below selector; long native-option labels shortened/numbered but number
is not ID. Editor navigation/search/queue filters do not scope replacement;
form says so. Default whole project/all statuses. Copy remains project-wide
only_empty, not inheriting replace filters.

Scope/status changes invalidate preview. User reviews/approves plan. Whole Word
disabled in regex because server ignores it. Invalid pattern/backreference/no
matches never leave Apply active. Empty replacement deletes occurrences;
locks/work limits/CAS unchanged. Lost-ACK retry retains document/status/exact
edits/operation_id; reload restores/locks controls until resolution. Missing
selected document never silently widens scope. Status change after preview raises
revision/conflicts whole apply, never selects fresh rows.

Optional theme controls: select#bulk-scope, select#bulk-status(empty=all),
#bulk-scope-note,#bulk-regex-note. Controller uses host getFiles, full document IDs/
pending state. Missing controls retains basic unfiltered project replacement;
no DOM version increase. Logic stays static, appearance Neko; labels never become
paths/IDs. Scope HTTP tests cover intersection/preflight/foreign ID/validation/
unchanged outside rows/status conflict. test_replace_scope_ui.cjs covers matching,
regex/empty/delete/navigation/scope/actual save/reload retry. Physical phones/
keyboard/maximal-load acceptance separate. [Evidence](../implementation/PROGRESS.md).
