# Personal notifications

M04x, 25 September 2026. [OpenAPI](../../schemas/notifications.openapi.json), [ADR 0026](../adr/0026-notification-read-snapshots.md).

## Ownership and access

`Notifications` manages reads and read state for the caller's own account. It requires a current active user, loaded from the database in the same unit of work as notifications. HTTP passes only the session ID, without client-declared roles/recipients. Guests have no access. Administrators also see and mark only their own notifications.

Visible entries belong to projects with existing metadata: all such projects for administrators, and currently granted projects for other accounts. Grant revocation/project withdrawal hide history without deleting it. Old `unit_id='chat'` entries remain excluded from the bell. Empty/NULL unit_id does not exclude an otherwise valid notification. Unread means is_read=0. Marking is monotonic: the API cannot revert notifications to unread.

Existing comment/task transactions still own creation. This service adds no second creation endpoint. After a successful task or mention-comment commit, it publishes a private account-refresh hint. Marking read also refreshes the account's other open sessions. Chat and its counter remain separate. V45 adds only `(user_id, created_at DESC, id DESC)` to avoid sorting an account's entire history during pagination. It changes no data, tables, or read state.

## HTTP

`GET /api/v1/notifications` returns:

```text
{success: true, notifications: [...], unread: number, snapshot: token, next_cursor: token_or_null}
```

The first page contains at most ten visible entries, deterministically ordered by created_at DESC, id DESC. `GET /api/v1/notifications?cursor=next_cursor` reads ten more. `next_cursor: null` marks the end. The counter covers every visible unread entry, including those outside the list. List, counter, project scope, and ID boundary come from one read transaction.

The only parameter is opaque `cursor`, at most 2048 characters, without duplicates. It binds the account, current access scope, first-page ID boundary, and last (created_at,id) pair. Keyset pagination avoids offset shifts; the ID boundary excludes new entries even when backdated. Changed access scope returns 409 and the client begins a fresh read. Cursor and snapshot have distinct closed shapes; they are not interchangeable and grant no authority.

Rows contain `project_id`, current `project_label`, nullable live `document_id`/`entry_id`/`task_id`, derived `file_key`/`unit_id`, `target_kind`, `target_available`, and nullable `editor_url` from the current location. The API returns neither user_id nor private snapshots.

`PUT /api/v1/notifications/{notification_id}/read-state` with `{"read":true}` marks one visible entry owned by the caller. Positive IDs must be safe JavaScript integers, up to 2^53−1. Unknown, foreign, hidden, or historical chat IDs return 404. Re-marking a read entry returns 200.

`PUT /api/v1/notifications/read-state` with `{"snapshot":"token from GET"}` marks every visible entry existing at that read, including unloaded pages and entries older than the ten displayed. It excludes later arrivals. It accepts no separate through_id, user_id, or arbitrary client filter.

Both commands return `{"success":true}`. They create no receipt or historical response: identical retries converge, while permissions always remain current. Validation, ownership, and writes share one BEGIN IMMEDIATE transaction. A commit failure rolls back everything.

A session, CSRF, and an allowed origin are required. Errors: 400 for payload/token/query; 401 for no active account; 403 for CSRF/origin; 404 for unavailable entries; 409 for access scope changed since the read; 503 for an unavailable database. Errors disclose no paths or raw exceptions. Responses use Cache-Control: no-store.

## Signed read boundary

The opaque token is at most 2048 characters. The adapter signs the account, highest visible notification ID, and SHA-256 of visible project scope/role. It uses installation SECRET_KEY, separate salt notifications-read-v1, and HMAC-SHA256. It contains no notification content. It is not an access token: current session/authorization are still required.

IDs use existing AUTOINCREMENT, so new entries exceed the signed boundary. Retry does not regenerate it. A changed set of visible projects or role returns 409 before any write. This also protects older previously hidden entries from newly granted projects. An ordinary new notification does not change scope or block retry.

The token has no expiry: it continues to denote only its old boundary under the same current account scope. Rotating the installation key invalidates its signature and requires a new read. Returning to the same scope does not create a separate permission generation. Renaming a project or editing dialogue text does not invalidate the token because ownership/scope are unchanged.

## Live updates and infinite scroll

The existing Socket.IO owner subscribes to the account through `account.v1.subscribe`. `notifications.v1.changed` contains only `{user_id, revision, stream_id, subscription_id}`. The server rechecks account activity before sending and delivers only to current subscriptions for that recipient. It contains no content, project, or other recipients' data. Missing subscriptions, foreign accounts, anonymous guests, and disabled accounts receive nothing. It is not a command endpoint.

The client accepts only its current stream/subscription, own account, and increasing revision. After subscription acknowledgement it rereads state to close the race between the first GET and connection. Reconnect/resume also reconcile state. Events are hints; data still comes from authorized GET. Notifications have no periodic polling. A 100 ms delay coalesces bursts; events arriving during reads/writes wait until completion. Transport unavailability does not change a committed mutation's result.

The panel initially shows ten entries; scrolling to the end loads ten more. A button below the list also supports keyboard access to older entries. Only one read runs at a time. An older-page error retains the list and offers retry; 409/invalid cursor starts a new permission read. Live updates reconcile the complete already-open page range while retaining the visible row and focus, so revoked content is not kept as hidden copies. A stale response after close/reopen cannot replace the new panel. Loading history marks nothing read and does not expand a read-all intent.

## Client and retry

`editor-notifications.js` owns one panel state, read generation, write lock, last snapshot, and separate unresolved mark-all intent. Older reads cannot roll back a newer counter. A late acknowledgement cannot close a new panel or navigate after the current entry changes.

After a lost response, 5xx, or malformed acknowledgement, the intent retains the exact token. The button explicitly offers retrying the previous marking operation. Refresh or close/reopen does not expand that intent to new entries. There is no automatic retry. After acknowledgement, another click is a new command from the current snapshot. After a known 400/409 rejection, the client reloads data; marking again requires another click.

An unresolved intent lives in tab memory, not durable storage. Full tab reload starts a fresh read; clicking afterward is a new intent. Writes are not replayed in the background. An invalid initial read disables mark-all until a valid snapshot is obtained.

Text stays literal, and click/keyboard navigation preserves quoted filenames. Copying the DOM structure into a plugin is not a public API: integrations use the HTTP contract or their own public SDK services.

## K07d — target and historical evidence

V29 relates projects by FK. Task notifications target only `task_id`; their current document/entry is derived from the task during reads. Entry notifications have live `document_id`/`entry_id`. These nullable FKs become NULL when targets are deleted. Task relationships are not duplicated in a second FK set, avoiding deletion-order conflicts when an entry is removed.

Private `context_snapshot` retains original IDs, folder/file/unit, and `task_id`; its closed keys match the task's plus `task_id`. It is immutable evidence, not a current target. Original IDs, message/sender/is_read/timestamps, and high-water remain intact.

`target_kind` is immutable. A deleted task remains kind `task`; it does not become entry navigation even if the former entry survives. An unreachable target returns `target_available: false`, NULL live IDs/labels, and NULL editor_url. Its notification stays visible and can be marked read while current project permission remains. Historical kind `chat` remains excluded from the bell. No lookup uses historical unit_id.

The client compares project_id; switching projects uses current authorized editor_url. Former folders are not routing keys. Renaming a folder does not change the signed read-all token's scope, which already uses project IDs.

## Migration and tests

### Opening a task (R02/F31.1)

A task notification is created when a task is assigned to a specific person other than its author. Assignment to everyone and discussion replies do not create separate bell entries. Opening a task fetches its current replies. Notification read state is distinct from server-side task read state.

Click/Enter/Space first marks the notification read. Only PUT acknowledgement allows opening the task; a late acknowledgement does not navigate after panel/dialogue/task changes. The current project opens a popup; another project navigates to `/editor/{folder}/?task={id}`. This also works without a dialogue entry or files; reloading the address reopens the task. The folder is encoded and notification text stays literal.

Denied notification access blocks marking/navigation. If the task itself was deleted, its earlier notification can remain: clicking marks it read and displays an error while loading empty details. It neither reverts notification read state nor recreates the task. A cancelled details read after another task opens is not an error and must not show a message over the new form; its draft stays intact.

`test_task_notifications_ui.cjs`: real create/reply/read-state, current/other empty project, dialogue context, keyboard, mobile light/dark, reload, delete/revoke, and delayed notification PUT, task GET, and task-read PUT responses. This is Windows browser acceptance, not a physical-phone test.

### HTTP migration

Removed without aliases: `/editor/api/notifications`, `/editor/api/notifications/{id}/read`, `/editor/api/notifications/read_all`. Consumers use GET/PUT v1. The replaced DB section was removed: create_notification (only a former fixture), get/count_unread/mark/read_all, and its filter. Tables/history remain. Refresh browser tabs after upgrading the host. SDK/theme DOM contract versions are unchanged.

`test_notifications.py`: real HTTP/SQLite local/team, ten items and full counter, gap/duplicate-free pagination, foreign/tampered cursors, concurrent insert, new arrival/retry, grant/revoke/retire, foreign IDs, guests/inactive accounts/CSRF, rollback, forged tokens, Unicode, and schema. `test_notifications_presence_ui.cjs`: real comments/mentions, literal text, navigation, failures, delayed responses, lost/malformed mark-all acknowledgements, retry after reopening, and blocking after an invalid read. Detailed acceptance/environment limits: [Progress](../implementation/PROGRESS.md).

`test_notification_pages_ui.cjs`: 36 real comment notifications, initial ten and subsequent pages, desktop/mobile 390 and both themes, new entries with closed/open panels, delayed older pages after close/reopen, uncertain read-all, and subsequent arrivals. `test_editor_realtime.cjs` checks subscription ownership, monotonic revisions, reconnect, and stale callbacks. `test_presence_workflow.py` checks private delivery to both owner sessions, exclusion of other accounts, and no event after account disabling.

`test_migrations.py -k v45`: complete adoption of a synthetic V44 database, all rows retained in every table when adding the index, query plan without temporary history sorting, and a second startup with no data/DDL changes.
