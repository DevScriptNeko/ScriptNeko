# Review comments and history

M04d + R02/F12.1 + K07b, 02.10.2026. [OpenAPI 2.0.0](../../schemas/review-discussion.openapi.json),
[ADR 0017](../adr/0017-review-discussion.md).

## Public contract

Base URL: `/api/v1/projects/{project_id}/documents/{document_id}/entries/{entry_id}/review`.
IDs come from records read by review; folder names, file paths
and external `unit_id` values are not request identifiers. All operations
check that the entry belongs to the specified document/project.

- `GET /comments`: `{success:true, comments:[{id,comment_text,created_at,username,can_delete}],total,limit,offset}`.
  A bounded page of the entry's review comments, ascending by date then ID.
- `POST /comments`: exactly `{text,operation_id}`. Literal Unicode,
  1–10000 characters before trimming surrounding whitespace, nonempty content;
  unpaired surrogates are rejected. Token: 16–128 characters from `[A-Za-z0-9_-]`.
  Result `{success:true,comment_id,operation_id}`.
- `DELETE /comments/{comment_id}`: no body/query; result `{success:true}`.
- `GET /history`: `{success:true,history:[{id,old_text,new_text,edited_at,ip_address,username}]}`.
  Latest 20 translation changes, descending by date then ID.

Only comments GET supports the query parameters below. Dates (including NULL) and nullable author/IP remain
compatible with historical SQLite records. Comments neither execute HTML,
process mentions nor send notifications.

### Comment pages

- `limit`: default 50, range 1–100. The web client uses 20.
- `offset`: default `last` or a nonnegative signed64 number. `last` means
  the last page's start; larger offsets are clamped there.
  An empty list has total/offset 0. After deleting the last page, reads return
  to the previous page rather than displaying an empty page of an existing thread.
- `around`: positive signed64 comment ID; mutually exclusive with explicit offset.
  Selects the page containing the record by date/ID, not ID alone.
  A deleted comment or one belonging to another entry/document/dialogue yields 404.
- Query numbers are ASCII digit strings. Unknown, repeated,
  fractional, negative or out-of-range parameters yield 400. POST/DELETE/history still
  reject all query parameters.

`total` covers the whole thread, not records on the page. Authorization,
entry/anchor ownership, total and page come from one read
transaction. ID breaks date ties; historical NULL precedes dates.
Successive requests are not a durable snapshot—deletion/appending can
shift offsets. There is no full-GET alias. The existing file_key/unit_id index
bounds SQL scope; response limits are not a large-installation benchmark.

```js
const base = `/api/v1/projects/${row.project_id}/documents/${row.document_id}/entries/${row.entry_id}/review`;
const operation = {text: draft, operation_id: scriptNekoApi.operationId()};
const saved = await scriptNekoApi.request(base + '/comments', {json: operation});
// After a lost response, retry identical operation without a new token.
const page = await scriptNekoApi.request(base + '/comments?limit=20&around=' + saved.comment_id);
// 404 after receipt may mean deletion; refresh the current page instead of recreating content.
await scriptNekoApi.request(base + '/comments/' + saved.comment_id, {method: 'DELETE'});
```

This is a host API for an authenticated browser. Extensions still use
the public SDK and declared permissions, not private tables/globals.

## Permissions and transactions

ReviewDiscussion checks current active user and membership
or administrator role on every operation, including replay. The editor's guest
gate does not expose review. An existing comment can be deleted by its author or
an administrator. `can_delete` is a UI hint, not write authorization.
A comment in another entry/document yields 404; another author's comment in the same entry
yields 403. A deleted account's author is NULL—an administrator then deletes it.

Work composes EditsRepository authorization, ReviewRepository and CommentReceipts
on one connection. Reads use read-only transactions; mutations use
`BEGIN IMMEDIATE` and explicit commit. Comment/receipt are created atomically;
INSERT/receipt/commit failure leaves no partial operation. DELETE also
rolls back on pre-commit failure. The adapter maps SQLite to 503 without exposing
database paths. Existing transport checks session, CSRF and origin.

400: invalid input; 401: no authorized session; 403: active account lacks permission
or CSRF/origin failure; 404: unknown/retired project or wrong
document/entry/comment; 409: token collision; 503: unavailable database.

## Retry

A creation receipt is bound to actor/token. Its fingerprint contains
`review` namespace, project/document/entry IDs and trimmed content.
Shared `comment_operations` also prevents reuse of the same actor
token in dialogue comments. Concurrent replay creates
one record and returns the same ID. Replay after comment deletion returns the old ID
but never restores content; the result acknowledges creation,
while GET checks current existence.

DELETE needs no token: IDs use AUTOINCREMENT and are not reused.
An absent comment succeeds after project/entry reauthorization.
It neither exposes the former owner nor restores other records. Revoked
membership blocks retry despite previous success.

## Data ownership and migration

SQLite V27 replaces encoded `folder/plik` with required `document_id`
referencing the document FK. A review comment has `kind='review'`, external `unit_id`
and NULL `entry_id`. An editor comment has `kind='editor'` and an `entry_id` FK,
with document/unit fields NULL. CHECK enforces kind separation;
reads, page anchors and DELETE compare kind, document ID and unit.
Migrated IDs, content, dates and authors remain unchanged. Unknown exact
location or orphaned sentinel blocks migration without guessing UUIDs.

Review history uses `translator_edit_history(document_id,unit_id)`
to preserve pre-canonical-model entries. EditsRepository writes it
in the same edit transaction, only when target_text changes.
It is not merged with `translator_editor_history`, which would duplicate newer events.
Historical records without a current canonical entry remain in the database;
the API does not guess their identity. An external key recurring in the
same document inherits its old history—the model does not version
source-unit identity. Changing folder/document path does not
transfer history to another document created at the old location.
`comment_operations` and fingerprints stay unchanged; acknowledging
a deleted comment still returns its ID without recreating the record.

`/history/{key}`, GET/POST `/comments/{key}`, POST
`/comments/delete/{id}` and four legacy_web handlers were removed without aliases. Removed
db_mysql facades: save_edit, get_unit_history, add_comment, get_comments,
get_comment, delete_comment and unused dlg_add_comment (which called
a removed facade). Other historical dlg_* tables/functions were untouched.
Delete access checking no longer uses global db.get_comment.

## Frontend and theme authors

Home/translator pages remain administrative; member API access to
review adds no new interface navigation.
Both Neko review pages contain `review-discussion.html`, explicitly listed
in template.json. The panel uses the theme palette and works on mobile/light/dark.
The review-section controller in `static/script.js` has its own closure and belongs
to the host. Advanced features passes the whole canonical-ID record when
selecting a row and resets the view when opening/closing a file.

Draft, creation token, error and write lock are separate per entry.
Returning to an entry or reopening the popup restores the draft in the same
tab. Late reads and another entry's write response do not replace
the current form. Refresh has its own request counter; read failures
are visible with retry. Double submit is blocked; after response loss,
an identical draft uses the same token. Changing content begins a new
operation, so refresh comments before changing an uncertain draft.

R02/F12.1: first opening shows the newest page. First/
previous/next/last buttons retain keyboard focus; refreshing an older page
does not move to the end. After DELETE, offset is clamped to the new last
page and focus returns to an available button unless the user moved it.
After POST/retry the client selects `around` the saved ID. If the comment was
already deleted, 404 triggers one newest-page read and an explicit message;
it is not a new write attempt. That read's failure remains visible with retry.
Late POST/DELETE from an earlier opening of A does not change the page
selected after A→B→A. In-flight write/draft state is shared for
the same entry, so the form stays locked until POST finishes.

Navigation is created at existing review-comments without a new required
theme element. Comment content has bounded height and keyboard
scrolling; literal text is built through textContent.
R02/F12.2: at width ≤640 px or height ≤500 px, Neko scrolls
the whole review popup instead of separate table/discussion panels. The sticky
header retains save/close access; a long comment still has
bounded height and its own scrolling. Desktop layout remains split.
This is tab memory, without durable drafts/tokens after reload. No realtime;
history remains limited to 20. Physical phones and onscreen keyboards
still need acceptance beyond viewport emulation.
The panel is an optional DOM 1 addition without script-list/order changes.
An old theme without the panel runs without exceptions but does not show it; authors can
include Neko's partial or supply its controls. Details:
[APPEARANCE](../APPEARANCE.md).

## Evidence

`test_review_discussion.py`: local/team, historical data, no GET mutation,
document/project scope, author/admin/guest/retirement/disabled, retry/collisions,
concurrent creation, DELETE, rollback, CSRF/origin, Unicode, OpenAPI and old routes
returning 404. `test_review_discussion_ui.cjs`: both pages mobile/light/dark,
literal content and canonical-edit history, lost creation/DELETE
acknowledgements, per-entry drafts, late reads, errors/retry and close/return.
Results/limitations: [E11_RESULTS](E11_RESULTS.md).

R02/F12.1: `test_review_comment_pages.py` local/team—205 large comments,
pages/around/global total, NULL/ties, delete rights, namespace isolation,
validation/guest/revocation, clamp and snapshot during concurrent DELETE.
`test_review_comment_pages_ui.cjs`: both pages, 320/844 light/dark, keyboard,
203 comments/global total, deleting the last page, retry after lost
ACK/thread growth/record deletion, drafts, late GET and A→B→A after POST.
Three-engine results and exact scope: [PROGRESS](../implementation/PROGRESS.md).
