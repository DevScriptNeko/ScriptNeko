# Native writes by ID — M04p

The native overlay saves translations through a dedicated device HTTP adapter,
`EditService.update_native` and the shared EditService transaction. It uses neither
the browser session nor its endpoint. [OpenAPI](../../schemas/native-edits.openapi.json),
[controller and lifecycle](NATIVE_CLIENT.md), [credentials](LOCAL_DEVICE_SDK.md).

## Request

`PATCH /api/v1/local-device/projects/{project_id}/documents/{document_id}/entries/{entry_id}`

Headers: `Authorization: Bearer <credential>`, `X-ScriptNeko-Device-API: 2`,
`Content-Type: application/json`. Body:

```json
{
  "target_text": "New translation",
  "expected_revision": 7,
  "operation_id": "native-example-operation-0001"
}
```

The actor comes exclusively from the verified scope=native credential. The server
sets surface=native and the direct transport IP. Cookies, body, folder name
and X-Forwarded-For cannot replace the author or resource. The body has exactly
three fields; query parameters, source/status/lock and unrelated metadata are rejected. An empty target
deliberately clears the translation. Revision and ID have the same numeric constraints
as [EDITS](EDITS.md); text must be valid Unicode up to one million characters; operation_id:
16–128 characters from A–Z/a–z/0–9/_/-. A missing or invalid revision produces 428.

The endpoint works only in the local profile, directly through loopback and without
forwarding headers. The team profile rejects it even from a local address.
NativeTransport accepts only HTTP with numeric loopback and an
explicit port, without userinfo/query; it uses neither environment proxies nor redirects.
The credential never enters URLs, preferences or process arguments.

A v2 token binds the account, project_id, scope, expiry, password fingerprint
and revocation generation. The adapter checks the exact route ID against the token.
EditService also checks the current account and project grant
in the transaction before receipt replay. We do not broaden token permissions.

The adapter has an explicit local-device policy. The general HTTP filter skips
browser sessions and CSRF for this policy but still rejects cross-origin requests and invalid JSON.
The adapter always checks loopback, version, scope and current permissions—the mere
presence of the policy marker does not mean authentication. An expired cookie belonging to another
user neither replaces nor blocks a valid bearer. The adapter checks the server's
shutdown state. Bootstrap injects credential and loopback functions;
services/desktop layers import neither Flask nor legacy modules.

## Result, conflict and retry

200 returns `{success:true, operation_id, entries:[entry]}`. The entry,
revision, history, TM, outbox and receipt are written atomically. This acknowledges the DB;
exports/events may await later delivery. A plugin veto or
receipt-write error rolls everything back.

Repeating the exact intent with the same operation_id returns the original result,
even after a newer edit. A changed intent using an existing ID: 409 operation_conflict.
Stale revision: 409 conflict with current; lock: 423 with current; unrelated document/entry:
404; invalid contract: 400/428; token: 401; loopback/team/origin: 403; database: 503.
Service responses contain code; shared JSON/origin middleware may return
only success/error. SQLite details are not exposed.

NativeTransport.save checks operation_id, entry count, project/document/id,
revision and the receipt's exact target. An unrelated or invalid current does not enter
the resolution window. 5xx, broken connections and invalid responses remain
uncertain attempts. The current JSON response limit is 2 MiB, with a 2 s timeout; a very large
entry exceeding that limit requires the web editor. A response-receive error
must not be treated as evidence that the server saved nothing.

## Drafts and identity

The handshake retains server_id/project_id/actor_id. State now also supplies
each entry's project_id/document_id from the canonical repository. We do not infer
them from file_key. An entry removed from the cache source is not replaced with
an old copy. Reads still show the hook's translated-pair set; M04p changes neither
game matching nor the dialogue list.

DraftStore.begin persists the command with id/project_id/document_id, content,
expected_revision and operation_id. These are local data; transport maps them
to the body and URL above. A trusted old draft from a file scoped by
server/project/actor receives missing IDs from authenticated state on
resume. It retains sent text, revision and operation_id even if
the user continued typing. The EditService fingerprint does not change, so an old
write can be acknowledged through the new endpoint without duplicating history.
A mismatching existing identity stops the write; local text remains.

Drafts deliberately imported from old folder-only files remain
unverified. None of their old requests can bypass explicit comparison with
the server. Only a user decision removes that marker and prepares a new
operation on the selected revision. We do not reconstruct another actor's identity from a folder name.

Newer state does not replace local text but retains remote for comparison.
When an uncertain command exists, the client first recovers its receipt; an event
or read of its own write before ACK does not prevent retry. A definitive conflict
removes the old command and preserves the draft; operation_conflict does not silently assign a new ID.
A late receipt does not roll back the revision or newer remote. Acknowledging
older text leaves a subsequently typed draft for the next autosave.

Close still persists the draft/command, cancels timers and destroys the window without waiting
for the network. Callbacks to a closed controller are ignored; the next start can
acknowledge the operation using its stored ID.

## Migration and tests

POST `/editor/{folder}/api/native_overlay/save` and Editing.request were removed;
active translation writes now use explicit command services. Historical
import/export tests were moved to update_entry. An old native process must restart
after an application update—there is no old-write alias. SQLite V10, SDK 1.1;
K03 requires pairing again and Local Device API 2; old tokens do not work. The new endpoint requires the API 2 header;
native reads after M04q and the hook after M04s also require an explicit version.

Handshake/state/events moved in [M04q](NATIVE_READS.md), launch and pairing
in [M04r](DEVICE_CONNECTIONS.md). The hook and its SDK moved in
[M04s](HOOK_LOOKUP.md); the old guard was removed and matcher/cache extracted into services.

Tests: test_native_edits_http, test_native_commands (including real HTTP lost
ACK/reload/retry), test_native_client, test_overlay_close and Windows
integration in test_native_overlay_theme. Dependencies: test_http_security,
test_edits_http, test_entry_edits_http and test_document_transfers. Current results
are in [PROGRESS](../implementation/PROGRESS.md); a real game and clean
Windows/Linux installation remain separate E10/E11 acceptance checks.
