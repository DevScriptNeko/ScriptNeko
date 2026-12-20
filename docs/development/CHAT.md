# Direct and group chat — M04ab

[OpenAPI](../../schemas/chat.openapi.json), [ADR 0030](../adr/0030-chat-commands.md). `services/chat.py` owns rules/commands; `ChatWork`/`ChatRepository` handle SQLite; `adapters/http/chat.py` transports session requests. Factory wiring uses existing presence. The editor uses v1 only. Plugin SDK exposes no private chat tables.

## Model and permissions

A DM is a global conversation between two accounts. The URL's project authorizes chat use but does not own DM history. Historical messages are not assigned to guessed projects. Groups belong to projects; membership/messages/read state retain existing IDs. Since K07d, groups use a project_id FK and expose only that project relationship, without project_folder/folder resolvers. Outbox also uses a project FK while retaining historical recipient, payload, and attempt state without cascading away intent.

Every request requires an active account and current project chat permission (`surface="chat"`). Editor-only guest links do not grant it, even if an account retains group membership after project revocation. `allow_chat=false` disables chat even for administrators, who may reenable it in project access settings. As before, signed-in nonmembers may use unlocked open/password guest entry; anonymous guests cannot chat.

DM recipients must be active administrators or participants of the specified project, and cannot be the sender. Groups require membership or administrator role. Group management is administrator-only; new memberships accept only active project accounts/administrators. Existing memberships may be retained/removed after deactivation/grant revocation, but cannot be re-added until permission returns. Forms include former members. Historical creators are automatically retained with disabled checkboxes.

Automatic delivery additionally requires current project grants or administrator role, active account/session, and enabled chat; group messages/creation/changes also require current membership. Administrators outside a group may deliberately open it but receive no background messages/counters. Group/membership removal events contain IDs only and may reach former members who still have project access. ACL is checked in the queue and before emission to every open socket.

## HTTP

Base: `/api/v1/projects/{project_id}/chat`. Numeric IDs must be positive safe JavaScript integers. Project IDs come from the catalog.

| Method/path | Input / result |
|---|---|
| GET `/contacts` | `users`: id, username, online, unread; `groups`: id, name, revision, unread — memberships only |
| GET `/groups` | Administrative list with members, revisions, group metadata |
| POST `/groups` | Exactly name, member_ids, operation_id; returns group_id, group, operation_id |
| PATCH `/groups/{id}` | name, member_ids, expected_revision, operation_id; returns creation-shaped result |
| DELETE `/groups/{id}` | expected_revision, operation_id; returns group_id, operation_id |
| GET `/{users\|groups}/{id}/messages` | messages, me, through_id, next_before; never marks read |
| POST `/{users\|groups}/{id}/messages` | body, operation_id; returns actual message and operation_id |
| PUT `/{users\|groups}/{id}/read-state` | Only through_id; returns that boundary |

All successes include success:true. Global GET `/api/v1/chat/unread` returns count: all account unread DMs and groups with current membership/access and enabled module. DMs count only for active accounts sharing at least one project with chat enabled for both. Historical conversations cannot bypass current module restrictions.

History defaults to the newest 100, at most 200 messages. Single query values limit/before_id are nonnegative decimal integers; limit must be at least one. before_id=0 selects newest; positive IDs are exclusive boundaries. Results are ascending by ID; next_before=null ends older history. New messages cannot shift an already-read page. Other query parameters are rejected. Contacts/group lists are not paginated in this contract.

through_id must exist in the conversation; zero is a no-op. PUT marks incoming messages through that ID, including older unloaded messages, excluding later arrivals; retry cannot reverse read state. GET/sending alone do not mark read. The client acknowledges rendered boundaries only with an open conversation and visible tab.

Body: nonempty Unicode, at most 2000 characters before trimming; group name at most 200; member_ids at most 500 distinct IDs, excluding booleans/strings. No silent truncation. Commands require exact fields, CSRF, and allowed origin. Errors: 400 contract; 401/403 account/access/role; 404 scope/resource/read boundary; 409 conflict (revision) or operation_conflict; 503 database.

## Transactions and retry

operation_id uses 16–128 `[A-Za-z0-9_-]` characters, generated once per intent. BEGIN IMMEDIATE covers authorization, revision checks, message or group/member changes, receipts, and events. Renaming/membership changes are atomic. Another write against stale revision returns 409: load the current group and let the user decide again, without automatically overwriting others' changes.

Receipts use actor/operation_id; fingerprints include project, command type, conversation, and normalized payload. Identical retry returns the original result without another write. Changed payload/scope returns 409. Acknowledgements are historical outcomes, not current group snapshots. Migration converts only project identity in historical group projections, preserving original names, members, author, dates, revision, actor/operation IDs, and fingerprint even for deleted groups.

Current authorization precedes replay. Send also verifies current recipients or group existence/membership. Delete can recover receipts after group removal but still requires administrator access to an active project. Receipts do not expire; manual cleanup must not delete them.

Editor example with explicit retry of the same object:

```js
const command = {body: 'Check dialogue 54.660', operation_id: scriptNekoApi.operationId()};
const path = `/chat/users/${recipientId}/messages`;
const result = await projectApi(path, 'POST', command);
// On uncertain outcome retain command; retry only when the user requests it.
// On success use result.message; mark the viewed message ID as the read boundary.
```

## Events and restart

V12 outbox records per-recipient chat_message, chat_group_message, chat_group_created, chat_group_renamed, and chat_group_removed intents. Post-commit drain() attempts delivery; the supervisor repeats it in its cycle. Batches contain at most 100 records; failures retry after at least 30 seconds. Diagnostic codes: chat_delivery_failed, chat_outbox_unavailable. Support reports expose only chat.pending_events/chat.delivery_errors.

Delivery is at least once, not exactly once: failure after emission but before persistence may duplicate events. Lost current access drops the intent without deleting history; regrant does not recreate old events. Disconnected sockets do not guarantee receipt; GET remains authoritative. Clients deduplicate/order by ID, reread history after reconnect, and retain drafts. Delayed group-change events trigger current reads.

## Client state and limits

`static/chat-command-client.js` retains unresolved commands in sessionStorage under BrowserScope.account (installation, account ID), key `scriptneko:chat-commands:v1:<JSON scope>`. Global DMs receive no artificial project scope. Group creation uses create-group:<project_id>; other slots are user:<id>, group:<id>, manage-group:<id>. Versioned records contain exactly version:1, scope, records. Each command contains complete path, method, body, without a transient waiting flag. The authorized original URL project remains part of HTTP intent because receipts fingerprint it. Moving projects preserves the same URL/payload/operation_id for unresolved global conversations.

Retry keeps original payload/ID and locks fields to avoid confusing new content with previous commands. No automatic resend occurs. Reload permits resuming sends/group changes; contacts also expose retry for deleting groups no longer visible. Commands must persist before transport. Failed persistence blocks network and retains exact intent in memory for explicit retry after storage recovers.

Validation covers full endpoint/slot agreement, method, exact body fields, IDs, revisions, members, Unicode, and limits. Foreign/corrupt/unknown records or concurrent writer changes block the client and preserve originals. Invalid ACKs and every rejection without a receipt, including 401/403/404/409/operation_conflict, retain commands: authorization occurs before receipt lookup, so later denial cannot resolve earlier intent. Explicit local discard requires successful persistence and confirmation that it cannot undo possible server effects; only then may a new intent be created. Loading current group data after conflict also requires that decision before removing the old command.

Failed local removal after ACK retains the command for retrieving the same receipt. New in-memory text cannot replace pending intent and is not deleted by late ACKs. Emoji respects locked fields. Historical `scriptneko-chat:<user>:<project>` stays untouched; it is never automatically imported/executed. Text recovery requires manually copying into a newly, deliberately sent draft. Closing tabs may lose sessionStorage; ordinary unsent drafts are memory-only. This is neither a durable offline mailbox nor an encrypted messenger.

Reads/acknowledgements bind to conversation/generation, preventing old responses from clearing new drafts. History pages/socket messages merge by ID. Thousand-member group load and power loss were not measured; physical phones and long background operation require separate acceptance.

### Conversation windows in V3

`static/editor-chat.js` owns one controller and a map keyed user:<id>/group:<id>. Each window owns draft/history/read generation and a serialized monotonic through_id, without another socket/command client. Contacts/group forms belong to #chat-widget; conversations to #chat-dock. Desktop displays up to three 320 × 420 px windows according to available width; others have restore buttons. Phones show one conversation while retaining other drafts.

Windows are nonmodal: no backdrop blur, editor blocking, or mobile-overlay ownership. Switching project tabs leaves them open. Minimizing/closing retains unsent drafts/unresolved commands. closeChat() closes contacts; closeActiveChat() closes the active conversation. Lost replies still require explicit identical-command retry per conversation. Minimized/hidden conversations are not marked read.

Contacts show a single-line latest-message preview. Contacts last_message contains ID, author, date, and plain excerpt up to 160 characters, or null for empty conversations. DMs stay private to their account pair; project lists include only available contacts/member groups. Preview reads never mark read. Query count remains constant at 1/50/500 groups. Authors' own messages enter neither their unread counters nor their outbox, and do not clear earlier genuinely unread incoming messages. The client knows account identity from mounting, ignores stale events when counting arrivals, and does not restore old badges after newer read acknowledgements.

Speaker icons in contacts/every window control one account preference, locally stored as chat-sound with installation/account scope. Sound defaults on, but Web Audio starts only after a real click/keyboard gesture in chat. A short tone is synthesized locally with no external file/resource. Own messages, duplicates, history, and reconnect replay are silent; simultaneous bursts produce one tone. Audio context closes when sound is disabled, ownership suspends, or the editor unmounts; reentry requires a fresh browser gesture.

Only the explicit idempotent [Collaboration demo seed](COLLABORATION_DEMO.md) creates local demonstration accounts/notifications; application startup never calls it.

## Keyboard and focus — R02/F32.1

Contacts have stable IDs by conversation kind/ID. Refresh retains focus on surviving contacts only while the user still focuses them; responses cannot steal focus from other controls. Enter/Space opens conversations. Escape closes only the focused conversation, or the contacts panel when used there. Chat windows do not trap Tab.

Opening focuses the message before loading history. Reconnect/late reads do not steal focus. Activating Send returns focus to the message before disabling the button, without later ACK focus changes. Group forms begin at name; pending commands keep fields locked. Drafts, read generations, and retry rules remain unchanged.

`test_collaboration_ui.cjs` covers 390/1280 px, groups/DMs, contact refresh, and controlled history/send/list delays. Real screen-reader/phone-keyboard acceptance is separate; browser-engine results are in [Progress](../implementation/PROGRESS.md).

## Migration

V11→V12 retains all five historical chat tables/data. It adds group revision=0, chat_operations, and indexed chat_outbox. Existing messages are neither migrated into the outbox nor resent. Upgrade uses whole-installation migration/backup; V11 rollback restores pre-migration backups rather than removing ledger/tables.

Removed without aliases: former `/editor/{folder}/api/chat/*`, global `/editor/api/chat/unread`, and db_mysql.chat_* read/write facades. Refresh tabs after upgrading the process. SDK/DOM versions are unchanged. Tests: test_chat.py (local/team), test_migrations.py, test_collaboration_http.py, test_project_features.py, test_collaboration_ui.cjs, and complete presence/access-policy regression.

Since M04ae, online status/delivery use instance-owned [Presence](PRESENCE.md). Account subscription uses account.v1.subscribe; account.v1.status updates include scope/revision. Chat.delivery_allowed still checks chat permissions; editor guest grants do not authorize groups. Group-management forms disable saving/deletion until current data/revision load. A delayed read cannot leave a misleading enabled Delete button whose click is ignored.
