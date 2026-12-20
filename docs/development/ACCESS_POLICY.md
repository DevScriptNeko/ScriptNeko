# Access, sessions and local integrations — E01

Implementation checkpoint: 11 September 2026, one web process and local SQLite. E02 separates startup; E03 separates services and repositories. Python/JS plugins and Jinja themes are trusted installation code without a sandbox. Later contracts linked below supersede the corresponding milestone details.

## Actor matrix

| Operation | Anonymous | Unlocked-project guest | Project member | Administrator |
|---|---|---|---|---|
| Login, theme/plugin assets | yes | yes | yes | yes |
| Editor, dialogue, TM, comments, project tasks | no | according to project options | yes | yes |
| Public statistics | only when enabled for project | yes | yes | yes |
| Former files/review/history/glossary API | no | no | own project | all projects |
| File export | no | `download_allow_guest` | `download_allow_user` | yes |
| Chat | no | no | account and permitted peer/group | yes |
| Project creation/deletion, configuration, batch AI, logs | no | no | no | yes |
| Issue/revoke local credential | no | no | own project and direct loopback | direct loopback |
| Hook/native API | valid appropriately scoped credential and direct loopback | same | same | same |

A secure [guest link](GUEST_LINKS.md) grants less than the older password guest: dialogue editor and its assets/comments/history only, without tasks, glossary writes, AI or administration. Export still requires `download_allow_guest`. All channels use `services/guest_policy.py`, checking the current generation and exclusive deadline. A folder URL alone grants nothing. A member account retains its ordinary permissions.

Entry locking, task administration, downloads and chat options remain checked by their endpoints. Not every editor action is available to guests. Direct messaging retains its historical account-pair model, without separate project history; E03 subsequently refines ownership.

`access_policy.guard` protects former routes before execution. A new endpoint needs explicit classification or a policy decorator in a supported blueprint; unclassified routes are rejected. The decorator does not replace action/object authorization. The project in the URL takes precedence over JSON. Entry, task or group IDs cannot grant access to another project. Deleting an old comment requires both membership and ownership/administrator permission.

Project events use `runtime.presence.broadcast`; account delivery uses `runtime.presence.emit_to_user(..., folder=folder)`. Never emit project content directly through global `socketio.emit`. Delivery rechecks account activity, password fingerprint, role and membership. Editor events reach only tabs subscribed to that project. Changing the guest password invalidates earlier unlocks. Historical notifications also filter ACL.

Since M04ae, `services/presence_policy.py` owns delivery policy, without the realtime_access facade. An account without membership but with a current guest grant receives editor events, not project chat or OS access. Handshake captures the cookie snapshot; changing account/grant requires reconnect. Commands, ACKs, identifiers and limits: [PRESENCE](PRESENCE.md).

## Web requests and sessions

- POST/PUT/PATCH/DELETE require `X-CSRF-Token` or form field `csrf_token`. The session/meta `csrf-token` supplies it, including before login.
- Shared `@host/appearance_assets.html` loads `static/request-security.js`. Its `scriptNekoApi` adds the header for same-origin requests and fills POST forms; it does not replace global `fetch`. Custom fetch/XMLHttpRequest or `form.submit()` must supply the token.
- Each resource adapter validates its own selectors/paths. The global guard does not infer a project from body/query `folder` or `key`.
- Callback order is body limits → transport/identity/origin/CSRF → `access_policy.guard` → `http_security.install_body_validation` → adapter. JSON decoding follows cheap gates. JSON takes CSRF from the header; form fallback applies only to non-JSON requests with an existing nonce.
- An adapter decoding a large administrator-only body uses `@authorizes_before_body` from `adapters/http/projects.py`. It commits to calling current service authorization **before** `get_json`, stream reads or `request.form/files`, then validating command shape. The marker grants no permission and does not duplicate administrator rules. Recipe command/preview/inspect/decode use the same `service.authorize` as execution; the shared callback does not read their body.
- `project_session` has the same marker: mutations check minimum current project read access through `FileCatalog.authorize` before JSON shape. Each service retains its specific operation rules. `guest_entry`, which establishes the grant, instead has a bounded TLS/CSRF/rate-limited public entry. Scoped local-device adapters verify the bearer before reading commands. None derives project identity from unverified JSON: URL ID governs.
- An Origin, when present, must match request host and scheme. `Sec-Fetch-Site: cross-site` is rejected. CSRF does not replace ACL.
- Cookies are HttpOnly, SameSite=Lax; account sessions last seven days. Secure is installation-configurable because the default loopback profile uses HTTP.
- Every request reloads current account status/role. Password changes or deactivation invalidate old sessions/device credentials. Logout durably revokes the session and removes its browser cookie. Current contract: [SESSIONS](SESSIONS.md).
- Login and guest-password entry are limited to 20 attempts/minute per transport peer and endpoint, within one process. Users behind one proxy share this limit.

Configuration responses expose only [GLOBAL_SETTINGS](GLOBAL_SETTINGS.md) allowlisted fields; writes reject unknown fields. Passwords/keys never return. Plugin API reports whether provider secrets are configured. `MYSQL_PASSWORD` is unsupported: storage is SQLite. Never add a secret to the public allowlist.

## Files and ZIP

Use `project_storage.project_path(projects_root, folder, relative_path)` and `within` under an already selected root. The resolver rejects absolute paths, `..`, NTFS alternate streams, reserved Windows names, symlinks and junctions. Do not authorize using `str.startswith`. Validate new folder names before `secure_filename`; an empty result must not fall back to the raw name. Existing valid Unicode names work.

HTTP body limit: 64 MiB. ZIP limits: 5,000 members and 512 MiB total expanded data, checked during reads too. Validate the entire path list before writing. Reject linked, encrypted or duplicate-name ZIP entries. Import uses staging; publication/recovery: [PROJECT_IMPORTS](PROJECT_IMPORTS.md). This resolver does not protect against concurrent filesystem manipulation by a malicious local process.

## Network profile

Default `SERVER_HOST=127.0.0.1`. LAN requires an explicit local config.json change and restart; server exposure had separate E10 acceptance. Cloudflare Quick Tunnel still targets the local server; Turnstile is a separate login-protection plugin.

`TRUSTED_PROXY_NETWORKS` defaults to `127.0.0.1/32` and `::1/128`. From those peers, only `X-Forwarded-Proto` with http/https is accepted so HTTPS tunnel forms have a correct Origin. Forwarding headers do not establish host or client identity. Logged addresses identify transport peers. Dedicated HTTPS installations may set `SESSION_COOKIE_SECURE=true`; do not enable it for sessions requiring plain local HTTP.

Local API rejects every supported forwarding header, even from loopback. It requires loopback plus host localhost/127.0.0.1/::1. A tunnel cannot launch local processes or use hook/native API.

## Device credential lifecycle

1. A locally logged-in member/administrator obtains launcher/snippet through POST `/api/v1/projects/{project_id}/local-devices/credentials`, JSON `{"scope":"hook"}`, `{"scope":"native"}` or `{"scope":"luna-launch"}`, with CSRF. The reusable `luna-launch` capability authorizes browser connection intent only, through the local session-protected validation endpoint; exact scope checks reject it at hook/native APIs. Direct native launch uses POST `/api/v1/projects/{project_id}/local-devices/native-launch`; the host issues the token internally and passes it to its child.
2. Response returns token and `expires_in` (30 days). Send only `Authorization: Bearer …`, never a URL token.
3. Native receives `SCRIPTNEKO_DEVICE_TOKEN` in its process environment. Downloaded BAT/selfbuild.py contain a credential: never publish or commit them. They are excluded from source packages.
4. `Disconnect local integrations` DELETEs that endpoint, revoking all that account's hook/native/luna-launch tokens for the project. Revocation generation persists in configuration across restart.
5. Expiry occurs after 30 days, password change, deactivation, membership removal or revocation. SSE also rechecks on heartbeat (up to 12 seconds). Download a new file or reopen native. Logout alone does not revoke device credentials; use the separate control.

## Updating an existing installation

The following records E01 upgrade behavior, not the current first-run wizard. For current setup/reset commands, use [OPERATIONS](../OPERATIONS.md).

- E01 added no DB schema change; existing accounts/passwords remained.
- Older cookies required login again after restart. An empty/known default SECRET_KEY was replaced with a persisted random key; valid secrets remained. Unreadable configuration blocks startup rather than overwriting data.
- Old ADMIN_PASSWORD is removed at startup and no longer sets account passwords. Existing administrators use their DB password.
- The historical new-installation command was `uv run --locked python tools/bootstrap_admin.py --username admin`, then `uv run --locked python app.py`. Password entry was interactive twice, minimum 12 characters; an existing administrator prevented reset.
- Redownload selfbuild.py/native launchers. Old files without credentials receive 401. Pairing needs a local project account; guest password alone is insufficient.
- This implementation session did not restart the active server or migrate private configuration. Behavior changes started after restart.

Pairing/process launch require browser session, CSRF and current grant, never a bearer alone. [M04r contract](DEVICE_CONNECTIONS.md) uses one runtime DeviceCredentials owner.

Since M04 s, hook/native use only local-device v1 adapters marked device_endpoint, with server-selected current scope. Root local_devices.py, LOCAL_API and the hook's default header version were removed. [Hook lookup/selfbuild migration](HOOK_LOOKUP.md).

## M04ac — public project gateway

GuestEntry/v1 is a public session transport with explicit policy: CSRF/origin/rate limits precede challenge/password, the project is reloaded after verification, and the cookie binds the checked hash. Public entry does not bypass mutation protection. A logged-in account without a grant can enter under the same rules, gaining neither membership nor native rights. Former guest_login was removed. [GUEST_ENTRY](GUEST_ENTRY.md).

## M04ad — local browser window

OverlayWindows/v1 requires an account, current membership/administrator and direct_loopback in local profile. A guest-editing grant alone is insufficient, even for an account. Registration binds user_id, CSRF session and project_id; another session cannot take ownership. CSRF/origin remain mandatory. Commands accept neither HWND/PID nor arbitrary titles. Current ACL is checked outside the transaction before OS work; a later ACL change cannot undo an already started Windows operation. [Ownership and limits](OVERLAY_WINDOWS.md).
