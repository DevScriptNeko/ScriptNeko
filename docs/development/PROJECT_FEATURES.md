# Project feature settings

M04h. [OpenAPI](../../schemas/project-features.openapi.json).
`ProjectFeatures` administers three flags: `allow_chat` (default
true), `allow_user_uploads` (true), `stats_public` (false). Password, guests
and downloads belong to the separate [GuestAccess](GUEST_ACCESS_ADMIN.md).

## API contract

GET/PATCH `/api/v1/projects/{project_id}/features` requires a current session
of an active administrator. A project grant or unlocked guest access
is insufficient. PATCH requires CSRF/origin. Query parameters are rejected.
The ID comes from Projects API or editor bootstrap.

GET returns success, project_id, the three flags and revision. It returns no other
metadata, plugin data or password hash. PATCH requires **all three
booleans and revision**. It accepts no other fields, nulls, numbers or textual
booleans. Each flag changes independently of other features.

```js
const url = `/api/v1/projects/${projectId}/features`;
const current = await scriptNekoApi.request(url);
const saved = await scriptNekoApi.request(url, {
  method: 'PATCH', json: {
    revision: current.revision,
    allow_chat: current.allow_chat,
    allow_user_uploads: false,
    stats_public: current.stats_public
  }
});
```

Responses: 200 snapshot, 400 validation, 401 no session, 403 no permission
or invalid CSRF, 404 absent/retired project, 409 conflict, 503 database failure.
The shared gate invalidates sessions after account changes; such a session may receive 401.
The service checks current role/activity even for an unchanged retry.
A service error contains success:false, code and error; shared CSRF may omit code.

## Transaction and repeats

The existing ProjectsUnitOfWork begins a write transaction. Within it,
administrator authorization, current-snapshot read, comparison and a single metadata
patch/commit occur. A failure after SQL rolls back all flags. Other metadata comes
from the current record. No new tables or DDL; SQLite remains V7.

Revision is SHA-256 of the ID and three flag values, not the entire project. Changes
to notes, password or plugin settings do not conflict. Requesting an identical
state returns the current snapshot even with an old revision, allowing retry
after a lost acknowledgement. A different state with an old revision yields 409. This is value
idempotence, not a receipt, audit or change-order counter (ABA is possible).
There is no automatic conflict overwrite.

Shared `authorize_admin_project` is a service function also used by
GuestAccess. It depends on neither Flask/SQLite nor a client-supplied role.
Public service calls pass an explicit Actor and project ID.

## Feature enforcement

- Chat: disabling blocks a member's list, threads, sending and marking
  DMs read. Administrators retain existing access.
  RealtimeAccess checks current policy on each `chat_*` event delivery,
  including connections opened before the change; an absent folder cannot
  bypass this check. Presence/edit events still work.
  The `ProjectFeatures.chat_enabled(folder)` callback is an internal delivery-adapter
  read, not an alternative administration API.
- The group-message counter does not expose disabled-chat activity
  to a member. Reenabling restores history and unread messages.
  Messages are neither deleted nor automatically marked read.
  **DMs remain account-global**, without a project column: they remain
  in the global counter, and a conversation may be accessible through another permitted project.
  Separating the DM model belongs to a future chat migration, not this flag.
- Uploads: a member cannot submit a new attachment after disabling; an administrator
  retains upload capability. An anonymous guest cannot upload images even
  when enabled. Existing-image reads and administrative
  deletion retain their previous policy.
- Statistics: disabling public access blocks subsequent anonymous page
  and both statistics-API reads; granted members and administrators retain access.
  The flag grants neither editing permission nor access to other project modules.

Policy is checked at the request/delivery boundary. It does not revoke data already
received by a client or an upload that passed authorization before
the flag changed. We promise no atomic SQLite/network transaction.

## Panel and migration

loadProjectFeatures/saveProjectFeatures replace three separate read
controllers. Checkboxes are locked until read and during writes, including
after reopening the window. Generation ignores late responses; completion of an older window's
write refreshes the current one. Errors have explicit retry/reload status.
Retry sends an identical body; a conflict requires an explicit read and another
user decision. After error, checkboxes show the requested state but remain
locked. DOM handlers toggleStatsPublic/toggleUserUploads/toggleChatEnabled
remain; only their implementations changed. SDK and DOM 1 are unchanged.

Six GET/POST `/editor/{folder}/api/{chat_enabled|user_uploads|stats_public}` routes
and TemplateManager.set_allow_chat/set_allow_user_uploads/set_stats_public were removed.
There are no aliases or second write path. Fixtures and panel use the new service/API.
Server flag readers still support existing endpoints for the features themselves;
chat/uploads remain separate M04 scope. Statistics reads moved
in M04i to [ProjectStatistics/v1](STATISTICS.md).

Evidence: test_project_features.py (local/team, concurrent writes, rollback,
role/CSRF, real Socket.IO, uploads and history), test_project_features_ui.cjs
(390 px, retry/duplicate, late read/write, conflict), existing
statistics/collaboration/guest/security/presence modules. Results: [E11_RESULTS](E11_RESULTS.md).
