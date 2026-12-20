# Dialogue comments, mentions and history

M04a + R02/F29.1 + K06c + K07b, 2 October 2026. [OpenAPI 3.0.0](../../schemas/dialogue-discussion.openapi.json), [ADR 0014](../adr/0014-dialogue-discussion.md). This covers the dialogue editor; review comments and task replies are separate resources.

## Requests

Prefix: `/api/v1/projects/{project_id}`. Project ID is the stable catalogue ID; entry ID is its DB number, not the game's dialogue key or filename. Editor bootstrap supplies PROJECT_ID to authorized members/guests too.

| Method/resource | Response/access |
|---|---|
| GET `/entries/{entry_id}/comments` | `{success:true,comments:[...],total,latest_id,limit,offset}`; member, administrator or authorized guest |
| POST `/entries/{entry_id}/comments` | `{text,operation_id}` → `{success:true,comment_id,operation_id}`; same access plus CSRF/origin |
| GET `/entries/{entry_id}/history` | `{success:true,history:[...]}`; same access |
| GET `/activity?limit=30&offset=0` | `{success:true,edits:[...],total}`; administrator only |

Every read/write rechecks active account, project access and entry ownership. Guest access checks current allow_guest_edit and password hash against the signed-session unlock stamp. Password rotation/disabling guests also blocks replay of old operations. An active account without membership can use enabled/unlocked guest access; disabled accounts cannot bypass their status this way.

Anonymous guests may comment with NULL author, shown as `?`, but cannot send mention notifications. Accounts can notify current active members/administrators. `@all` selects that set; `@username` matches case-insensitively. Existing `@(\w+)` grammar remains, so names with other characters do not gain new mention syntax. Sender is excluded; repeated recipient mentions create one notification per comment.

## Writes and retry

Text is 1–10,000 characters, not whitespace-only. Trim surrounding whitespace; enforce the limit before trimming too. `operation_id` is 16–128 ASCII letters/digits/`_`/`-`, generated before submission and retained until resolution.

```js
const body = {text: draft, operation_id: scriptNekoApi.operationId()};
const url = `/api/v1/projects/${projectId}/entries/${entryId}/comments`;
const result = await scriptNekoApi.request(url, {method: 'POST', json: body});
// After an uncertain response, explicitly retry the identical body with the same ID.
```

DialogueDiscussion owns a UOW: authorization/comment/notifications/receipt share one SQLite transaction. Any failure, including commit, rolls everything back. Receipt binds actor/operation_id; fingerprint includes project/entry/trimmed text. Identical retry returns original comment_id without notifying again; different data under the same ID returns 409. Permissions/entry are checked before receipt. Concurrent copies create one comment. Equal text across different operations is not deduplicated: a deliberate new ID creates a new comment.

UI blocks concurrent submission for the entry. Errors retain text/token; editing text starts a new operation. Token lives in tab memory, not localStorage. Reload loses it: after uncertain results, first read comments. No durable comment draft/browser-restart retry is promised. Draft text is per-dialogue in tab memory. Opening generation, separate from request generation, protects A→B→A: an old POST cannot clear the new A form. POST/retry success fetches `around=comment_id`, even after the thread grows across pages. Late reads cannot replace another entry; read errors offer manual retry.

## Reads and errors

Comments sort ascending created_at, id; historical NULL times sort as empty before others. Reads are always bounded:

- `limit`: default 50, range 1–100; UI uses 20.
- `offset`: default `last`, otherwise nonnegative signed64 integer. `last` selects the final page start; oversized offsets clamp there. Empty collection offset is 0.
- `around`: positive signed64 comment ID, mutually exclusive with explicit offset. Selects the page containing that comment in time/ID order. Missing/other-dialogue/review comment returns 404.
- Numeric query values are ASCII digit strings. Unknown/repeated/negative/fractional/out-of-range parameters return 400.

`total`/`latest_id` (MAX ID or 0) describe the whole dialogue, regardless of page. ACL/entry/anchor/metadata/page share one read transaction. Separate requests are not one snapshot; concurrent appends shift offsets. No full-GET alias exists. Existing file_key/unit_id index bounds SQL scope; response limits do not claim large-single-thread scale, which was not benchmarked.

Entry history returns latest 20 by edited_at, id descending, keeping existing fields including IP address. Project activity merges comments/edits, sorted event_at, kind, id descending; positive limit capped at 200, offset 0–2147483647. Total/page share one read transaction, not cross-page snapshot; appends may shift offsets.

UI starts on the last page with first/previous/next/last/refresh controls. Refreshing an older page retains offset; last mode follows thread end. Counter shows global total. Neko bounds long content height with keyboard scrolling. Controls augment existing comments-list without a new theme ID. Text stays escaped. `#number` still searches dialogue key within current file, then ordinal; it is not a DB ID.

## Local read state

Dialogue-comment read state stays in browser, without device synchronization. `comment-read-store.js` uses `browser-scope.js`: installation, account/guest session, project ID. Key `scriptneko:comment-reads:v1:` + scope JSON + `[document_id, entry_id]` JSON contains exactly `{version:1,scope:[...],document_id,entry_id,seen_id}`. Accounts use localStorage; guests use tab sessionStorage. Folder/account/guest display names are not identity.

Clicking the tab acknowledges highest ID in the observed whole-thread snapshot, even on an older page. Clicking before GET completes waits for snapshot. Refresh of an open tab does not automatically acknowledge new comments. Pending acknowledgement binds entry/snapshot ID; its result cannot alter another dialogue's badge.

Web Locks serialize monotonic maximum across account tabs. Failed writes, absent locks, damaged/foreign records are not success: badge remains unread and marking reports error. Former `editor_comments_seen_id_{folder}_{entry_id}` and timestamp markers `editor_comments_seen_{folder}_{entry_id}` are neither read nor reassigned to current owner; retain as historical data. Ordinary tab opening establishes new state. API 3.0.0 removes `latest_created_at`, previously used only for adoption; comment dates remain.

Errors: 400 validation; 401 unavailable session/guest; 403 logged-in authorization or CSRF/origin; 404 unknown/cross-project target; 409 changed data under reused token; 503 DB. No SQLite exception text returns. Host body limit remains. No automatic retry. Notifications remain durable records read by their existing module; M04a introduced no Socket.IO event/public plugin hook.

## Ownership and migration

- `services/dialogue_discussion.py`: rules, mentions, validation, retry.
- `services/discussion_pages.py`: neutral paging validation also used by Tasks, without service-to-service dependency.
- `adapters/persistence/dialogue_discussion.py`: SQL/UOW, reusing EditsRepository entry authorization.
- `adapters/http/dialogue_discussion.py`: JSON; shared `project_session.py` maps session/errors (extracted M04b).
- Factory composes runtime.discussion; core imports no Flask/SQLite/runtime.

V27 editor comments use `kind='editor'` and required entry FK. Their document_id/unit_id are NULL: document/project derive through entry FK. Review comments use `kind='review'`, document/external-unit key, no entry_id. Migration preserves IDs/content/dates/authors, recognizes former sentinel before exact-location mapping. Missing targets block migration; comments cannot synthesize documents/entries. Activity joins editor history/comments through entry/document/project IDs without merging history tables. Notifications retained resolved folder labels until K07d.

V6 introduced comment_operations; V27 keeps receipts/fingerprints unchanged. No automatic retention: receipts belong in backup. No comment FK is deliberate: historical deletion must not unlock a token/recreate an old operation. Replay proves earlier write, not eternal record existence.

Removed without aliases: GET/POST `/editor/{folder}/api/comments/{entry_id}`, `/api/history/{entry_id}` and `/api/recent_edits` under the same editor prefix. Corresponding db_mysql editor_* functions/editor_bp mention dispatch were removed. Active UI/tests migrated. External integrations must use new routes/operation_id. No native/bundled-plugin consumers were found; SDK/theme DOM versions stayed unchanged.

R02/F29.1 changed read contract to OpenAPI 2.0.0 under the same v1 route. External clients must handle pages/global metadata rather than count returned rows. That milestone added no DB tables/migration (then V19); later K06c advances to the 3.0.0 contract above.

Before deployment, stop server, take consistent backup and test migration on a copy per [OPERATIONS](../OPERATIONS.md). V5 code refuses V6. Downgrade restores matching code/all data, never manually removes ledger rows. This milestone did not migrate the private DB.

## Evidence and remaining scope

`test_dialogue_discussion.py`: real local/team HTTP/SQLite sessions, concurrent retry, collisions, rollback after notification/before commit, ACL/cross-entry, guests/password rotation, schema, removed 404 s. `test_migrations.py`: V5→V6, DDL failure/retry/comment preservation/downgrade refusal/V5 backup. `test_history_info_ui.cjs`: lost response, duplicate submit, read errors, navigation/feed. `test_comment_pages.py`: bounds/around/global metadata/validation/current ACL/guests/review isolation/concurrent-write snapshot, local/team.

`test_comment_pages_ui.cjs`: 203 long comments, 320/844 light/dark, keyboard/literal links/old timestamp markers/global unread on older pages/drafts/503 retry/late GET/POST/A→B→A/lost ACK after growth. Chromium/Firefox/WebKit on Windows are not physical-phone acceptance. [Results](../implementation/PROGRESS.md), historical [E11_RESULTS](E11_RESULTS.md). [TASKS](TASKS.md) and [REVIEW_DISCUSSION](REVIEW_DISCUSSION.md) are separate contracts. Physical-phone/full E10/E11.1 acceptance remained open at this checkpoint.
