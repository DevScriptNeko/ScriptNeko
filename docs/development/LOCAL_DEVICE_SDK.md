# Local Device API 2

`scriptneko.sdk.local_device.LocalDeviceClient(base_url, project_id, token, timeout=3)`
is the public local-device translation-read client. `translate(text)` queries
existing hook lookup; it does not request AI translation. No match/connection
failure returns the original. Text is limited to 10000 characters.

URL must be `http://127.0.0.1:<port>` or `http://[::1]:<port>`, without userinfo,
path, query or fragment. Project must be a canonical catalog ID (32 lowercase
hex UUID characters). Transport ignores environment proxies/redirects; token
appears only in Authorization. Text goes in POST JSON body, not URL/access logs.
First translate performs GET /api/v1/local-device/projects/{project_id}/hook/handshake,
then POST /api/v1/local-device/projects/{project_id}/hook/translate. Browser
pairing supplies ID; handshake must confirm that exact ID. Explicit
X-ScriptNeko-Device-API:2 is mandatory, including hooks; missing/other versions
are rejected. Client records no text/exceptions. Failure clears connection
state/returns original; next attempt rediscovers the same ID. Constructor makes
no network request. Old GET/POST /editor/{folder}/api/hook_translate is removed
without alias: **download selfbuild.py again after updating the host**.
[Contract, matching rules, limits](HOOK_LOOKUP.md).

After local sign-in, a project-authorized user pairs via POST
`/api/v1/projects/{project_id}/local-devices/credentials` with `{"scope":"hook"}`,
session and CSRF. Cache-Control: no-store response includes token, expires_in
and ready hook_client. `scope=native` retains native-overlay behavior without
generating Luna code. Never issue credentials over a public tunnel.

`luna_source(base_url, project_id, token)` embeds this same client class into
standalone selfbuild.py with class TS. Luna needs no installed host package.
Editor downloads the implementation from host instead of retaining another
Python client in JS templates. Generated files contain a device credential:
never commit/share them as public examples.

Validity:30 days, specific user/project/scope/generation. Account changes,
membership revocation or DELETE /api/v1/projects/{project_id}/local-devices/credentials
revoke access. Host requires direct loopback/rejects proxy headers. Renewal
requires a new editor download. This contract exposes no arbitrary HTTP/SQL
or privileges to the game process's administrator. E09 covers remaining native UI adapters.

## Native-overlay writes — M04p

NativeTransport uses PATCH /api/v1/local-device/projects/{project_id}/documents/{document_id}/entries/{entry_id},
scope=native and mandatory X-ScriptNeko-Device-API:2. Cookie or scope=hook cannot
authorize writes. Old POST native_overlay/save is removed; restart clients after
upgrade. M04q also moves [handshake/state/events](NATIVE_READS.md) to versioned
v1 with mandatory header. M04 s puts hooks/SDK behind the same version/access
boundaries with scope=hook. K03 changes token/client constructor to project_id;
LocalDeviceClient.translate signature stays unchanged.
[Full contract, limits, draft migration](NATIVE_EDITS.md).

Full credential issuance/revocation/process startup:[DEVICE_CONNECTIONS](DEVICE_CONNECTIONS.md).

## K03 update

Old tokens/folder handshakes are retired. Redownload selfbuild.py/BAT and restart
native after upgrading. CLI uses `--project-id <ID>`, no --folder alias.
Installation configuration atomically upgrades0/1→2, removing old token
generations without changing SECRET_KEY, accounts, projects or drafts. Tokens
cannot be rewritten in-game; issue them anew from an authorized browser session.

local-device-v2 claims: user_id/project_id/scope/stamp/generation. Separate signing
salt; validator rejects v1 tokens/project alias. Reusing a folder name for another
project never transfers credentials. Preferences/drafts retain
server_id/project_id/actor_id identity; port/name changes or new tokens do not
move them into another directory. No SQLite migration. Back up code/data before
deployment; K03 tests do not migrate the private installation.
