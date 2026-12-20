# Dialogue writes — E04 contract

E04 write contract; K06d client/K07b relationship updates, 2 October 2026. V27 binds entries to documents by FK, with explicit history/comment relationships in [identity map](PROJECT_ID_RELATIONS.md). Public host services: [PLUGIN_SDK](PLUGIN_SDK.md). Rules depend on neither Flask, Tk, provider nor HTTP path. [ADR 0005](../adr/0005-conditional-edits.md).

## Invocation and identity

`scriptneko.services.edits.EditService.apply(actor, edits, operation_id, surface='editor', ip='')` accepts 1–10,000 Edit objects: project_id/document_id/integer entry_id/integer expected_revision>=0/changes. Project/document IDs come from E03 catalogue; game keys such as `54.660` remain text. One entry appears at most once per operation.

Receipt/current entry has exactly 16 fields: id/unit_id/source_text/target_text/speaker/unit_order/last_edited_by/last_modified/is_locked/last_edited_ip/lock_note/entry_status/revision/project_id/document_id/file_key. Public projection excludes storage folder. Private event snapshot retains folder from authorized project. V27 converts historical envelopes using their original contents, never current entry revisions/values. Operation ID/fingerprint/delivery state remain, so lost-ACK retry returns the same result.

Example using read entry DTO and injected edits service:

```python
from uuid import uuid4
from scriptneko.services.edits import Actor, Edit

command = Edit(entry['project_id'], entry['document_id'], entry['id'],
               entry['revision'], {'target_text': 'New translation'})
operation_id = uuid4().hex  # retain with command until a response is received
receipt = edits.apply(Actor(user_id=authenticated_user_id), [command], operation_id)
```

Trusted adapter establishes actor, never client JSON. Browser uses refreshed session/CSRF; native uses scoped user token; guest has session identity/unlock stamp. Service rechecks active account/ACL/guest settings **inside transaction**, including replay. Revoked access cannot recover an old private receipt.

Allowed changes: target_text/lock_note strings up to one million characters; is_locked boolean; entry_status untranslated/translated/edited/approved. Only administrator changes lock/note. Even administrators cannot save locked text: separately unlock first, receiving a new revision. Project role limits status. Text changes do not automatically change status. bulk/copy/ai require administrator; native/review require authorized account; editor/import retain explicitly enabled guest policy.

E05 adds source_text only for administrator import surface, with old/new-source history. Applying changed source sets untranslated. Null/empty targets differ. TM is language-pair-scoped. Import plan/export provenance: [FORMATS](FORMATS.md).

## Transaction, conflicts and retry

SQLite UOW begins BEGIN IMMEDIATE, checks every target/revision/policy/validator before editing, then atomically commits:

1. Current entry and revision+1 for actual changes.
2. Entry history: previous/new text, actor/IP/revision/operation ID/changes.
3. Historical review projection when text changes.
4. TM/generation and durable outbox event.
5. Operation fingerprint/full-result receipt.

No content/metadata change produces receipt without revision/history/event/TM usage. Any failure rolls back batch. Empty target is intentional. TM excludes empty pairs/source copies; clearing removes old pair only if no other entry supports it. Old manually added TM retains contract. Cache generation is checked in DB, so observer delay cannot preserve stale suggestions.

operation_id: 16–128 `[A-Za-z0-9_-]`, actor-scoped unique. Identical requests return **original** receipt even after later entry changes, without duplicate history/TM. Changed content/surface under same ID yields operation_conflict. Timeout/lost ACK retries exact request/ID. After ACK, new content requires new ID/revision. Never fetch a fresh revision and silently rebase an old draft.

| EditError.code | HTTP adapters | Response |
|---|---|---|
| invalid | 400 | Correct input/validator failure. |
| forbidden | 401 guest / 403 account in v1 | Revoked/insufficient access. |
| role_forbidden | 403 | Current rank cannot execute/replay command. |
| not_found | 404 | Target absent from selected project/document. |
| conflict | 409 | current carries latest entry; retain draft and offer version choice. |
| operation_conflict | 409 | Reused ID with changed request; do not alter uncertain retry. |
| locked | 423 | Retain draft; unlock required. |
| precondition | 428 | Missing revision/plan; old client must refresh UI. |

Unexpected transaction errors propagate as failures. Success: `{success:true, entries:[full DTOs], operation_id}`. HTTP error: `{success:false, error, code}`, plus current for conflict/lock. SQLite maps to safe 503/unavailable without SQL disclosure. Revisions, not timestamps, order client responses/events.

## Hooks and post-commit export

Every channel calls editor.before_save. Payload retains old fields and adds project/document ID/surface/operation ID/expected_revision/changes. Validator receives a copy; PluginError rejects whole operation. It must be fast, without external effects or recursive DB writes while transaction is open. Rollback/retry means invocation is not exactly once.

editor.after_save also receives event_id/revision/saved entry. DB receipt exists before callback. E06 dispatcher isolates/records after-plugin failures without rolling back entry. Observer is not validator; plugin API version never changes silently.

Dispatcher sends presence/native refresh, hook and output projection immediately after commit, then every two seconds while Runtime runs. Dispatcher/export failure retains pending event/increments attempts. Restart retries outbox; edit receipt still means success. Delivery is **at least once**: crash between callback and delivered mark can repeat it. Side-effecting receivers must deduplicate event_id.

R02/F18.4 records delivery ACKs in groups of up to 25 events per receiver. Callbacks stay outside DB transactions; group results commit afterward. Crash/ACK-commit failure may repeat up to 25 completed callbacks for that receiver; earlier acknowledged groups/other receivers do not repeat. Errors/backoff remain per event. Edit/history/TM/receipt atomicity is unaffected; operations are never split across commits.

Since 1 October 2026, export receiver also groups same-document events within a group, rendering once for selected entry IDs. No cross-file/project merging or event-payload changes. Other receivers, including plugins, still get individual ordered events. This is internal adapter optimization, not SDK change.

Composition explicitly registers `Editing.batch_receivers()['export']` as EditExporter.receive_many. It receives at most 25 events and returns set/frozenset of acknowledged IDs. Missing IDs retry; invalid result/exception acknowledges none. No fallback to individual calls, which could duplicate completed effects. Callback runs outside dispatcher transaction; exporter also closes grouping read before render.

Document failure retains its events without blocking other files/realtime/plugins. Within failed document group, no partial output publishes. Import/metadata-only changes need no render. ACK/backoff persists per event. Failure after output publication retries bounded group without new translation/history/edit transaction. Artifact identifies content plus revision provenance: same projection replays, but different provenance scope can create a distinct artifact with identical bytes. Tests: test_export_batches.py/test_edit_service.py/test_jobs.py.

E06 adds event_deliveries per editor/export/plugin with ACK/backoff. One receiver/document cannot block others. Repeated events do not add history; UI reads current revision; identical export reuses content-addressed artifact. No network/API exactly-once or multi-web-process/data-dir promise. Controlled debug/retention: [JOBS](JOBS.md).

Exporter reads current entries, merges selected keys into existing output or reconstructs absent output from DB, writes temporary then os.replace. Source/other output values remain. Missing source means DB-only document. Format/write failure preserves previous output. This compatibility projection is distinct from E05's complete format/revision-artifact contract.

## Adapters and compatibility

| Channel | Input | Protection |
|---|---|---|
| Web/standalone/Document PiP/status/lock | PATCH `/api/v1/projects/{project_id}/documents/{document_id}/entries/{entry_id}` | changes/expected_revision/operation_id/session/CSRF |
| Native | PATCH `/api/v1/local-device/projects/{project_id}/documents/{document_id}/entries/{entry_id}` | target_text/expected_revision/operation_id/native bearer/loopback/API 1; [contract](NATIVE_EDITS.md) |
| Review | POST `/api/v1/projects/{project_id}/documents/{document_id}/review-edits` | target-only batch/revisions/operation/session/current ACL/CSRF; [contract](REVIEW_EDITS.md) |
| Bulk/copy source | POST v1 projects/{id}/batch-edits/{replace, copy-source}/{preview, apply} | explicit plan/current administrator ACL/CAS/receipt; [contract](BATCH_EDITS.md) |
| AI | POST v1 projects/{id}/translation-jobs then durable runner | pre-provider snapshot/atomic batch apply; [contract](JOB_SUBMISSIONS.md) |
| Import/sync | Editing.import_units(actor, folder, file_key, units) | new sources/initial targets in one transaction; targets through EditService |

M04m removes former save/lock/entry_status POSTs under /editor/{folder}/api and editor_save/editor_toggle_lock/editor_set_entry_status facades, without aliases. M04n moves bulk/copy to BatchEdits; M04o moves review/removes /review/save; M04p moves native to device v1/removes former save/final Editing.request facade. Historical dlg_* tables remain, without migration/deletion; they are not active editor transport.

Import never refills empty target automatically. Existing keys preserve DB/output and return differences as conflicts. Source mismatch stops AI before provider. Missing keys are not deleted. Complete source-change/missing-key review and import baseline belong to E05. Intentional initial targets follow same policy/validators/history/TM; new source-only units start revision 0.

AI applies only against revisions read **before** provider request. Concurrent manual edits reject entire batch. Export failure after commit reports “Translation saved in database; output export is pending retry” and creates no .done. Progress retains committed IDs; resume retries export without model calls for those IDs. Since E06, durable job owns progress; .progress/.done were transitional read-compatibility evidence, later removed from runtime reads by queue migration. Uncertain cost needs explicit confirmation: [JOBS](JOBS.md).

## Drafts and UI

Web state is per entry/user/project/tab in sessionStorage. Pending request/ID survives reload; newer typing waits for prior ACK. Conflict shows both texts and three explicit choices: own text/server/return to edit. Native atomically writes .drafts.json beside device settings and closes without network wait; reopening offers resume. Review keeps separate drafts/per-unit revisions. Neko owns dialog styling; host owns controllers.

Browser storage can fail/be disabled/exceed quota, falling back to tab memory. Closing tab removes sessionStorage. This protects work, not project backup. Native drafts contain translated content and follow local-directory access rights like installation settings.

Editor-opened standalone web keeps separate draft/pending-request copy in parent-tab session. Close/reopen recovers while parent remains, without replacing main-editor draft. Recovery/no-opener conditions: [OVERLAY_WINDOWS](OVERLAY_WINDOWS.md#editing-and-drafts-in-the-web-overlay).

## Migration and evidence

V3 adds existing-entry revision=0, nullable new-history fields, edit_operations/edit_outbox/TM generations. Text/old history/status/output unchanged. Ledger rejects old application against new schema. Restore matching code/data; backup/copied trial: [PROJECTS](PROJECTS.md).

Executable examples: tests/test_edit_service.py (no Flask), tests/test_edits_http.py (all channels/fake AI/output), tests/test_edit_drafts.cjs, tests/test_overlay_close.py, tests/test_edit_conflicts_ui.cjs. [E04_RESULTS](E04_RESULTS.md) records outcomes/limits.

## Single v1 command — M04m

[OpenAPI](../../schemas/entry-edits.openapi.json) specifies actual PATCH. Read IDs/revision from [DialogueQueries](DIALOGUE_QUERIES.md); game key stays text.

```json
{
  "changes": {"target_text": "New translation", "entry_status": "translated"},
  "expected_revision": 3,
  "operation_id": "unique-operation-1234"
}
```

Requires application/json/current session/X-CSRF-Token. No query/extra fields. changes has at least one target_text/entry_status/is_locked/lock_note. Actor/IP/surface cannot be supplied. Server stores transport-peer IP, ignoring client X-Forwarded-For. source_text belongs to reviewed import.

EditService.update_entry(actor, project_id, document_id, entry_id, body, ip='') validates and delegates one Edit to existing transaction. Project/document IDs: 1–128 characters; entry_id: 1–2^63−1; expected_revision: 0–2^63−2, boolean excluded. Valid Unicode, no lone surrogates. JS does not send unsafe integer IDs. Missing/invalid revision: 428; other invalid fields: 400. Multiple fields share atomic revision.

Before receipt lookup, service checks current account/access/guest grant/rank for requested changes. Demotion denies replay of old status/lock commands. Historical receipt must never roll back newer client revision.

static/entry-edit-client.js owns host transport. Translation uses EditDrafts/DialogueController. Status/lock have separate pending commands per entry/type/user/project/tab. Lost ACK retains original changes/revision/operation_id; same action or Retry confirms that attempt; a different intent waits. Reload does not auto-save in background. A definitive conflict permits an explicit new command against loaded state. Recovery message remains visible with collapsed mobile options.

Existing session draft obtains absent project_id/document_id from read entry while retaining original text/revision/operation_id. Compatible fingerprint lets former-transport writes recover original receipt without duplicate history/TM. Receiving own Socket.IO event before lost HTTP ACK cannot block recovery. Later typing stays a separate draft. Keepalive only below 60,000 UTF-8 request bytes; larger drafts stay in session memory for retry.

Tests: tests/test_entry_edits_http.py local/team; tests/test_entry_edit_client.cjs commands/drafts; tests/test_edit_conflicts_ui.cjs lost responses/reload/late locks/two-client conflicts. [PROGRESS](../implementation/PROGRESS.md); current [SDK](PLUGIN_SDK.md)/DOM 1 are independent.

A verified conflict with valid current retains draft/remote but removes rejected request. Later flush/unload waits for explicit user choice rather than retrying rejected revision. Timeout/5xx instead preserves uncertain ID. Late local conflict cannot reopen an already resolved version. HTTP 409 alone does not prove rejection. test_edit_drafts/two-editor test cover reopen/reload/explicit fresh-revision save.

## Browser receipt validation — K06d

edit-receipts.js serves translation/status/lock/review. ACK must match original operation_id and exact unique entry set: project/document/entry IDs/requested values/safe revision equal to base (legal no-op) or base+1. Historical receipt cannot lower newer known revision. SQLite 0/1 represents lock boolean; null/empty lock_note both mean absent note for legal no-op.

401/403/404/role_forbidden/operation_conflict/unknown refusal preserve original command: authorization precedes receipt lookup, so denial after lost ACK cannot resolve earlier commit. Incomplete/foreign/damaged receipt also stays uncertain. Only valid conflict/current or locked/current after receipt lookup releases command to explicit resolution. current identity/revision are validated.

Removing command/resolving conflict first persists new journal, then changes client state. Quota failure during cleanup preserves operation_id/newer draft in memory and preceding durable record. After storage recovery, replay original command without second commit.

## Conflict dialog — R02/F21.1

Accessible name derives from heading; initial focus is Return to editing. Escape/that control close without draft changes and restore translation focus. Explicit server-version load also returns there. Restoration applies only to still-active entry; waiting writes cannot later steal other focus. CAS/receipt rules unchanged. [Review](REVIEW_EDITS.md) keeps its underlying view open when Escape closes conflict.

test_edit_conflicts_ui.cjs covers keyboard resolution in both views at 390/1280, alongside retry/reload/late ACK/two-client conflict. [Engine results/limits](../implementation/PROGRESS.md).
