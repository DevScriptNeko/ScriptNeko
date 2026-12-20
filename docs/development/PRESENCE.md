# Presence and Socket.IO v1 delivery — M04ae

[Event/ACK schema](../../schemas/presence.events.schema.json), [ADR 0033](../adr/0033-presence-streams.md).

## Module boundaries

`services/presence.py` stores only current-connection state: session identity, project subscriptions, selection, and online status. It belongs to one runtime. `services/presence_policy.py` reads current identity/access through `PresenceWork`; the SQLite adapter does not persist presence. `adapters/presence_socket.py` registers transport and converts errors into explicit ACKs. The factory injects delivery to a specific SID, connection checks, and diagnostics. The service imports neither Flask, Socket.IO, nor SQLite.

A lock protects the registry. Permission reads/delivery run outside it. After a read, mutation rechecks session-object identity and connection state; an event pending during disconnect cannot recreate a subscription. Each connection allows at most 16 projects. Restart clears state, creates a new stream_id, and clients rebuild presence by reconnecting. Shutdown rejects new connections/commands, disconnects existing ones, and clears the registry.

Handshakes without browser sessions are rejected. Limits: 512 active connections and 16 per person. Commands share a participant token bucket across sessions of the same account: burst 40, refill ten/second. Invalid commands also consume budget before DB reads/publication. Disconnect retains the budget for 60 seconds, preventing reconnect from resetting it; at most 4096 budgets remain in memory. Exceeding limits returns `rate_limited` without changing state. Limits are process-local; public deployments still need reverse-proxy connection/traffic limits.

`adapters/engineio_security.py` also protects handshake/long polling before Socket.IO middleware, since Flask `before_request` does not handle these requests. It requires a signed session with CSRF/current identity, checks Origin, and requires HTTPS for accounts and password/link grants outside direct loopback. SID is bound to the initial session. Incomplete handshakes expire after ten seconds, cleaned by later requests, with limits of 512 globally/16 per person. Handshake attempts also have a bounded real-peer-IP limit: burst 64, refill two/second, at most 4096 budgets with 60-second TTL. Forwarded headers cannot create new budgets; clients behind one proxy peer share its budget, so larger deployments must tune infrastructure limits.

Transport accepts at most 64 KiB per message. Oversized bodies receive 413; malformed polling envelopes receive 400 and close without waiting for another poll. The current contract uses JSON and namespace `/`; binary Socket.IO events are unsupported. Files use HTTP multipart APIs. CONNECT/EVENT/ACK parameters, upgrade, and PONG replies to server ping remain standard Engine.IO/Socket.IO protocol behavior.

## Session and permissions

Handshake uses the browser session and Socket.IO origin policy. Neither auth nor command JSON grants a name, role, or identity. Accounts are checked at handshake, command, and delivery: activity, current password hash, role, and project membership. Password changes/deactivation also invalidate existing sockets. Withdrawn projects are unavailable.

Project policy, subscription, and delivery all use `project_id`. `broadcast`, `emit`, `emit_to_user`, `allows`, and chat-delivery filters accept neither folders nor `by_folder`; folders are adapter locations only. Global account status has a separate project-independent subscription.

Every project realtime hint (`entry_updated`, `attachment_changed`, task events, chat-group events) contains authoritative `project_id` added by transport. A socket may subscribe to several projects; clients accept hints only for the current ID and connected socket, never selecting a project from payload folders. DMs retain account-level visibility.

Anonymous guests require a browser session with CSRF and open guest editing; password-protected projects require a current stamp from [GuestEntry](GUEST_ENTRY.md). Active nonmember accounts may use the same grant for editor events, but gain no membership, project chat, or local-device permissions. Since K07d, grants use fresh `guest_project_grant_v1:{project_id}` keys. Former folder-based grants provide no access after upgrade; the gate must be explicitly unlocked again. Actor-identity namespace and participant IDs remain.

Connections retain their handshake credential snapshot. After changing accounts or obtaining a different HTTP grant, reconnect the socket; commands do not replace cookies. Since M04ai.2, logout revokes the account-session token in V13; its connections lose subsequent command/delivery permission. Other-device sessions remain valid. Database checks for password/activity/project-policy invalidation remain independent of the snapshot.

Participant IDs are `user:{id}` or `guest:{SHA256(CSRF)}`. The guest hash is a pseudonym, not an API credential. Guest names use `Guest-` plus six hash characters. Tab deduplication, self-selection, and wave targets use IDs, not names. With several tabs for one person, the newest accepted activity is displayed; disconnecting it restores the last remaining tab's selection.

## Commands

Every command has callback ACK `success:true` plus documented fields, or `success:false`, `code`, `error`. Codes: invalid, forbidden, not_found, conflict, disconnected, unavailable, rate_limited. They are event codes, not HTTP statuses. Unexpected failures use fixed messages without raw exceptions; logs contain `presence_command_unavailable` or `realtime_authorization_unavailable`. Extra command fields are rejected.

| Client event | Payload | Successful ACK |
|---|---|---|
| `presence.v1.join` | project_id | project_id, stream_id, subscription_id, participant_id, snapshot |
| `presence.v1.select` | project_id, subscription_id, selection_revision, document_id, entry_id | project_id, subscription_id, selection_revision |
| `presence.v1.wave` | project_id, subscription_id, to_participant_id | project_id, subscription_id, to_participant_id |
| `account.v1.subscribe` | empty object | user_id, stream_id, subscription_id |

Project/document/subscription IDs use 32 lowercase hexadecimal characters. Revision and entry_id are positive safe JavaScript integers; booleans are not numbers. Entry ID may be null for document-only selection. Document/entry must belong to the specified project and each other; arbitrary file paths are not accepted.

Join creates a new subscription and resets selection. Its ID is required in later commands. Selection revision must exceed the previous accepted number; checking/updating share the same lock. Old subscriptions and repeated/lower revisions return conflict without mutation. After reconnect, clients restore the current document/entry rather than relying on the previous SID.

An active account with project access may wave after joining. Accountless guests cannot wave or subscribe to account status. Targets must remain present/authorized; only their tabs in that project receive the event. There is no durable receipt or automatic retry: uncertain ACKs may mean the animation already arrived. Waving saves no chat message.

## Server events and client

`presence.v1.snapshot`: project_id, stream_id, recipient subscription_id, revision, users. Each user has participant_id, name, color, user_id, is_admin, file_key, document_id, entry_id. SID, cookies, password hashes, and private selection counters are never exposed. Public file_key supports tree rendering; commands use document identity. Revision is captured with the state copy before permission reads, so late publication cannot overwrite newer state.

`presence.v1.wave`: recipient project/stream/subscription identifiers, from_participant_id, from_name, to_participant_id. `account.v1.status`: user_id, online, revision, and account stream_id/subscription_id. Online status counts active authorized tabs; disconnecting one does not mark others offline.

`static/presence-client.js` validates ACKs/snapshot shapes before enabling selection. Pre-ACK snapshots are buffered by subscription, at most eight entries, then accepted only for the confirmed stream. Old generations, foreign IDs, invalid ACKs, and decreasing revisions are ignored. Callback timeout is five seconds; the host displays errors. Reconnect rebuilds state. Public menu/avatar/filter DOM contracts remain; unused global `GTR_PRESENCE_NAME` was removed. Custom clients should use participant_id from ACK.

## User menu and keyboard — R02/F33.1

Clickable avatars expose the full username as accessible name, a stable participant_id-based ID, and aria-controls/haspopup/expanded. Enter/Space opens an action popup with the same accessible name. Initial focus goes to Wave, Tab moves to chat, and Escape/waving returns to the avatar. Opening chat focuses its message field.

New presence snapshots preserve focus on surviving avatars even after DOM reconstruction. If the user already chose an action-popup button, updates do not move focus. The mobile coordinator also remembers popups opened from a drawer but mounted outside it; focus is restored only after inert is removed. Mobile Escape uses shared close logic that clears the menu target and aria-expanded. Desktop action popups are nonmodal.

`test_notifications_presence_ui.cjs` covers 390/1280 px, actual waves/DM opening, snapshots from a second session, and return after DOM updates. Related `test_file_workflow_ui.cjs` checks nested assignment focus. These are browser tests, not physical-phone or screen-reader acceptance.

## Publication within the host

The factory passes `runtime.presence.broadcast(project_id,event,data)`, `emit_to_user(user_id,event,data,project_id=...)`, and `is_online(user_id)` to edits, attachments, tasks, and chat. `emit` rechecks every recipient; editor events require subscriptions and private/project account events require the proper user ID/membership. Chat retains its additional `Chat.delivery_allowed`; presence does not replace group/DM ACL. There is no fallback to an unsecured global emit. These are not plugin SDK imports; web integrations use the versioned Socket.IO contract.

## Migration and limits

Removed: presence.py, realtime_access.py, LegacyWeb Socket.IO handlers, and old editor_presence_*, editor_wave, chat_join, presence_update, wave_received, user_status. No aliases remain. After process upgrade, refresh pages and migrate custom clients using the schema. Other edit/attachment/chat events retain their contracts and safe delivery. This migration added no DB changes; SQLite V12, SDK, and DOM versions were unchanged at that checkpoint.

Acceptance: test_presence_workflow.py (local/team, actual sockets), test_presence_client.cjs, test_notifications_presence_ui.cjs, and related security, bootstrap, shutdown, guest-entry, and chat tests. Presence is best-effort, without history/replay or cross-process infrastructure. Permission changes cannot withdraw packets already sent. High connection counts/slow databases need separate performance acceptance; tests do not simulate a large team.

## M04ai.2 — account-session revocation

Current PresencePolicy also checks account-session tokens in V13. Logout revokes that session for already-connected sockets; later commands/deliveries are rejected. The historical logout limitation is superseded by [Sessions](SESSIONS.md). Guests still use separate cookies/CSRF and project-password stamps.

## Translation hints

`translation_changed` uses the same Socket.IO connection and existing `presence.v1.join`. Payload is exactly `project_id`, `job_id`, `batch_id` (ID or null), and `area` (`logs` or `workspace`). It contains no text, prompts, responses, provider parameters, API keys, or error content. IDs signal a change; clients fetch authoritative state from existing GET APIs.

`Presence.translation_changed` restricts recipients to joined project sessions and rechecks current session/administrator role before every delivery. Ordinary members and guests, including edit-link holders, receive no such hints. Internal `emit` flag `guests=True` selects joined sessions; independent `admin=True` excludes all sessions without a current administrator role. Do not use ordinary `broadcast` for AI logs.

Services receive a `changed` port and call it only after their own transaction commits. `logs` denotes dispatch/received writes; `workspace` denotes creation, control, claim/recovery, batch application, completion/error, and compaction. Receipt replay, rollback, parse-only preview, raw-response-only saves, and empty queues do not publish. Atomic bulk pause/retention sends one hint per affected project. Batches publish their state change rather than one hint per dialogue. Delivery failures are safely logged without changing receipts, attempt states, or paid-retry policy.

Hints are best-effort: no durable queue/replay and no acknowledgement that results were saved. Clients coalesce short bursts, fetch state after current join/reconnect, and use less frequent fallback checks. There is no second socket channel or backend feed polling. Engine.IO may still use existing long polling; that is not periodic GET `/translation-batches`.
