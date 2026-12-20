# Native overlay reads — M04q

NativeTransport and the server use only the following entry points for discovery,
state and events. [OpenAPI](../../schemas/native-reads.openapi.json),
[writes](NATIVE_EDITS.md), [client and drafts](NATIVE_CLIENT.md).

## Discovery and access

`GET /api/v1/local-device/projects/{project_id}/native/handshake`

Every request includes the headers `Authorization: Bearer <credential>` and
`X-ScriptNeko-Device-API: 2`. The server resolves the ID from the project catalog,
checks a scope=native credential for that ID and returns:

```json
{"success":true,"api_version":2,"server_id":"UUID","project_id":"UUID","actor_id":1,"project_name":"Island"}
```

The CLI and NativeTransport receive project_id. The handshake confirms the same ID;
a mismatch aborts the connection. project_name is presentation-only.
A handshake error clears the previous connection state. Preferences and single-instance
ownership still depend on server/project/actor, not port or folder name.

The shared `adapters/http/local_device.py` adapter handles reads/writes: local
profile, direct loopback, no forwarding, explicit version, and current token,
account and project grant. A browser session neither authorizes nor replaces
the device actor. A cookie with an old auth_stamp does not block another account's bearer.
An unknown project and lack of access return the same 401. Other errors: 400 for
version/query, 403 for profile/connection, 503 for shutdown or SQLite failure.
Database details are not returned. Unknown and repeated query parameters are rejected.

## Dialogue state

`GET /api/v1/local-device/projects/{project_id}/native/state[?index=0]`

Returns success, entry, index, live_index, total and spelling. Entry contains id, project_id,
document_id, revision, is_locked (0/1), file_key, unit_order, speaker,
source_text, target_text and target_locale. This is a canonical repository entry;
we do not reconstruct document IDs from filenames. A cache-referenced entry that is missing
produces 404 without substituting old text.

`spelling` contains `enabled`, `language`, `revision`, `dictionaries_generation`.
These are the account's current [SpellingSettings/v1](../../schemas/spelling-settings.openapi.json) settings,
read only after credential and project authorization. An empty language means
the current project's target language. NativeTransport validates the entire snapshot,
and the renderer compares it before changing the checker. Text data is sent
neither to the settings service nor an external proofreader.

The set and order of items still come from the hook's translated pairs,
excluding empty targets and targets equal to the source. Bootstrap injects the ID
snapshot and live index into NativeReads under the cache lock. The service imports neither
matcher, Flask nor SQLite. The game-matching algorithm is unchanged.

An absent index or nonnumeric text selects the live index, or zero if none exists.
A number is clamped to existing items. An empty set returns entry=null,
index=-1, live_index=-1, total=0. NativeTransport rejects invalid navigation types,
unrelated project_id, invalid ID/revision and missing text fields before
the response reaches the controller.

## Stream and reconnection

`GET /api/v1/local-device/projects/{project_id}/native/events`

Content-Type: text/event-stream; Cache-Control: no-store (shared HTTP filter);
X-Accel-Buffering: no. The stream starts with `retry: 1500`, then
`data: <version>`. Subsequent changes send only an invalidation counter,
while an idle connection receives a keepalive comment every 12 seconds.

A spelling-preference change invalidates state for all projects of that account.
A change to installed Windows dictionaries invalidates state for all accounts.
The same stream handles both cases; there is no separate preference polling.

The counter is neither a durable entry revision nor an event ID. There is no replay or
Last-Event-ID. Every connection, including reconnection, immediately requires a state read.
This also exposes changes made while disconnected. The counter snapshot
is taken before the first emission to avoid losing a change between
refresh and the start of the condition wait.

Before every emission, including the initial event and heartbeat, the host rechecks
the project, profile, token and current permissions. Revocation ends the stream before
the next frame; when idle, the next heartbeat detects it (within 12 s).
Runtime shutdown wakes the condition. A database failure after headers are sent closes
the stream instead of appending an error JSON object.

Transport requires HTTP 200 and text/event-stream and rejects invalid counters.
Read timeout is 20 s; line limit is 64 KiB. It uses neither proxies nor
redirects. Stream closure starts fallback: first poll after 800 ms,
reconnect after 1500 ms, normal polling every 2 s. Another disconnection does not create
a second reconnect timer. The controller receives callbacks through the UI queue;
window closure still does not wait for network operations.

## Migration and verification

`/editor/{folder}/api/native_overlay/handshake`, `/state` and `/events` were removed.
No aliases remain. Restart the native process after a host update. Local Device
K03 requires device API 2 and a v2 token; draft files retain their location.
[Reconnection instructions](LOCAL_DEVICE_SDK.md).
Pairing/launch moved to [M04r](DEVICE_CONNECTIONS.md), and hook/SDK to
[M04s](HOOK_LOOKUP.md). HookLookup owns the index, locks and live state;
NativeEvents owns the condition/counters and no longer depends on editor_bp.
Both objects belong to runtime; shutdown still wakes streams. The old guard was removed.

`test_native_reads` checks real HTTP/SSE, changes during a connection,
revocation, rejection of reconnect with an old token, resume with a new token,
shutdown, heartbeat, a grant revoked before the first event, the OpenAPI contract,
navigation and client validation. Dependent tests cover writes/retry, HTTP security,
lifecycle, preferences and real Tk/GDI on Windows. Results are in
[PROGRESS](../implementation/PROGRESS.md); game and clean Windows/Linux installation
remain separate E10/E11 acceptance checks.
