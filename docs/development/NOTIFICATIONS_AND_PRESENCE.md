# Notifications and editor presence

**Historical E11 document.** Current contracts superseding the entry points below:
[NOTIFICATIONS](NOTIFICATIONS.md) (M04x) and [PRESENCE](PRESENCE.md) (M04ae).
The old presence events listed below were removed without aliases.

## Notification panel

`static/editor-notifications.js` is a host module loaded by
`templates/runtime/editor_4.html`. The theme supplies the existing
`notif-dropdown`, `notif-list`, `notif-badge`, `notif-bell` and `notif-wrap` elements.
Do not copy this module into a theme. `ScriptNekoNotifications` accepts
DOM, an API client, translations, date formatting, messages and navigation functions.
`dialogue-editor.js` retains the existing global action functions:
loadNotifications/renderNotifList/toggleNotifDropdown/closeNotifDropdown/
openNotif/markAllNotifsRead. No DOM or SDK version bump.

Rows use `textContent` and listeners rather than constructing an `onclick` attribute
from JSON. An apostrophe in a message, account name or path does not change
the code executed on click. Rows support Enter/Space. Refresh attempts
to retain focus on the same notification ID.

A read has a request number and opening generation. Closing/reopening
invalidates the previous read. Successful marking as read invalidates
older reads so they cannot restore the unread counter. During a write, further
writes and refreshes are blocked; completion refreshes the counter. A read failure
shows a message and “Retry”; a write failure leaves the panel available for retry.

Clicking an unread row navigates only after a successful read-state PUT.
A late acknowledgement neither closes a newer panel nor switches dialogue
if the panel generation or editor navigation has changed. Mark-all also
closes the panel only after success. These writes can be repeated; they create no
additional notifications. After an uncertain mark-all outcome, the client
retains the original snapshot token for retry, including after list refresh
and reopening the panel. New notifications remain unread.

M04x replaces the old routes with GET `/api/v1/notifications`, PUT
`/api/v1/notifications/{id}/read-state` and PUT `/api/v1/notifications/read-state`.
Old endpoints were removed without aliases. Owner identity comes from the session.
Reads, counters and writes consider the current grant and account activity.
An administrator sees their own notifications from all active projects.
Revoking a grant hides notifications without deleting history.
A missing or inaccessible dialogue does not navigate to an arbitrary entry.

Notifications are fetched every 30 seconds, when the panel opens and after a
Socket.IO connection, including reconnect. No new push event was introduced. M04b
adds task_id for task-assignment notifications: clicking opens
task details, including without an entry or in another project (`?task=`). Historical
NULL values retain dialogue navigation. Task-window generation also invalidates
late read acknowledgements. [Task contract](TASKS.md).
List, counter and read boundary come from one DB transaction.
The list is limited to 30; it is not a full archive. Mark-all also covers
older entries available at read time, but excludes new notifications.
Token, access and retry details: [notification contract](NOTIFICATIONS.md).

## Presence and greetings

State lives in one instance's memory, keyed by SID. It is neither a durable activity
log nor a dialogue-reservation system. The server derives account/fixed guest names
from the session, not client-supplied `name` or `from_name`.
Old fields can remain in client messages; the server ignores them.

- `editor_presence_join`: checks identity/access and records the subscription.
- `editor_presence_file`: requires a subscription and a portable relative path.
  Metadata may reference a missing file. Selecting the same file again does not
  clear the current dialogue ID.
- `editor_presence_entry`: requires a positive integer ID of an existing
  dialogue in this project; its file is read from the DB. An unrelated project,
  bool, list or nonexistent ID is ignored.
- `editor_wave`: requires an authenticated, currently authorized subscriber
  and a recipient from this project's visible list. The sender is the session account.
  Success adds an optional `{success: true}` ACK; the client waits up to 5 seconds
  and does not show success after rejection/timeout. `wave_received` is unchanged.

After connect, the client waits for the join ACK and restores the latest current dialogue
(or only the file if no entry is loaded yet). Selections are not sent
before ACK. Connection generation invalidates an earlier session's ACK.
File/entry share an increasing `selection_revision`, compared under a lock
while changing SID state. An older or repeated number does not roll selection back,
even if concurrent handlers finish I/O in reverse order.
The field is optional for older clients; their unnumbered selections
retain old behavior without this ordering guarantee.
Disconnect clears local avatars, markers and presence menus;
the server removes the SID and sends a new list to remaining authorized clients.

`RealtimeAccess` applies the same current session/activity/access checks
to event recipients and the published presence list. The list sent
by `presence.broadcast(..., 'presence_update', ...)` is recalculated
from authorized subscriptions. Raw `presence.list_users()` retains
its internal contract; `authorized=True` filters it like broadcasts.
A snapshot copies state records under a lock and performs permission I/O outside it.
Under the same lock it assigns an increasing instance-wide `revision` number.
`presence_update` also contains `folder`. The client rejects older/repeated
numbers and another project; connect resets the receive number in case the
server restarted. Snapshot and selection numbering are independent orders.
The internal SID selection number is not published in user data.

Grant revocation blocks the next send/receive, and the person disappears from the next
presence_update. Revocation itself does not broadcast a separate avatar-removal event
to all idle tabs. It also cannot erase data already displayed
in the browser. Tabs of one account are still merged by name; they are not a separate
session list. Acceptance with a large team and network loss on a physical phone remains
a separate task. We claim neither multiple server instances nor a fixed disconnect
detection time—it depends on Socket.IO transport.

## Evidence

`test_notifications_presence_ui.cjs`: two separate browser contexts,
real admin/member sessions, comment → notification → exact dialogue,
keyboard, GET/read/read_all errors, retry, delays, duplicate write,
reconnect with a missed notification, wave, entry markers and revocation.
`test_presence_workflow.py`: local/team, name impersonation, unrelated dialogue,
invalid types/paths, repeated file selection, revocation and broadcast filtering.
Ordering tests send an older selection after a newer one, check snapshot
versions and deliver them to the client in reverse order, then
verify a fresh stream after reconnect.
Fixtures use a synthetic RelayFixture on 20136; they use neither the private
20133 instance, paid APIs nor a game. Results: E11_RESULTS.md.
