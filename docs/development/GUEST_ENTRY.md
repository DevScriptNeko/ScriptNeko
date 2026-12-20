# Guest entry — M04ac

[OpenAPI](../../schemas/guest-entry.openapi.json),[ADR0031](../adr/0031-guest-entry.md).
GuestEntry verifies password/link and chooses gate-page behavior. Uses existing
project repository/UoW, injected password/challenge ports, no Flask/Werkzeug/SQLite/
plugin-manager imports. Factory binds ports; HTTP: adapters/http/guest_entry.py;
form: static/editor-access.js. Administrative [GuestAccess](GUEST_ACCESS_ADMIN.md)
/guest-access remains separate. Capability-link [GuestLinks](GUEST_LINKS.md)
has separate administrator lifecycle but shares exchange endpoint/policy.

## HTTP contract

`POST /api/v1/projects/{project_id}/guest-session` accepts:

```json
{"password":"project password","challenge_tokens":{"plugin-id":"challenge token"}}
```

Disjoint alternative: exact token object containing43 URL-safe characters. It
cannot combine password/challenge; requires HTTPS/direct-loopback HTTP, checks
current hash/generation/TTL without external challenge. Either body≤327680 bytes
before JSON parsing.

password: string1–1024 Unicode characters, no trim/truncation. Optional
challenge_tokens defaults empty object,≤32 keys, each 1–128 characters, string
values≤8192; valid Unicode required throughout. Unknown fields/query/lists,
booleans-as-text/lone surrogates rejected.

200 exactly `{"success":true,"project_id":"..."}` plus signed session grant cookie.
No hash/stamp/password/tokens returned. Password mode needs live project, guest
editing enabled, password configured. Link mode independent of flag. Open-guest
mode is separate and cannot bypass expired links.

Anonymous/account sessions allowed; current form cookie/CSRF, X-CSRF-Token, same
origin required before invoking plugins/password. Shared endpoint/IP limit:
20 attempts/60 s across all projects, in-memory per process, restart resets.
Cookies HttpOnly/SameSite=Lax, always Secure on HTTPS including explicitly trusted
proxy. Responses Cache-Control: no-store/X-Request-ID.

| HTTP | Meaning |
|---|---|
|400|Bad JSON/type/Unicode/bounds/query|
|401|Wrong password/stale account session|
|403|Closed gate/challenge refusal/CSRF/origin|
|404|Missing/retired project|
|409|Password changed during verification|
|413|Preparser body limit|
|429|Attempt limit; explicit retry after wait|
|503|Verification/DB unavailable|

Errors: success: false, error, service code; shared CSRF/limiter may omit code.
No raw exceptions/secrets. Unexpected verifier errors log fixed
guest_verification_unavailable; plugin manager retains safe diagnostics/fail-closed
challenge behavior.

## Verification and races

1. Validate body/read project/policy in short transaction.
2. After closing it, run all enabled challenges, then password against captured
  hash. Challenge must return literal True. IP is same transport peer as account
  login; arbitrary forwarding/CF headers cannot establish identity. Explicit
  host-proxy configuration is separate.
3. Reread project: still active, gate/password enabled, hash identical to verified
  one. Changed hash409, disabled403, retired404, none grants access.
4. Adapter stores password_stamp(project_id, metadata), fingerprinting project,
  **verified** hash/policy generation, in guest_project_grant_v1:{project_id} via
  guest_grant_key. Internal state, not API. HTTP/HTML/Socket.IO use only this
  namespace; old guest_unlocked_* is neither read nor adopted, even folder=foreign ID.

No transaction spans crypto/challenge network. Policy may change after final
read/before response, leaving old stamp cookie, never access to new policy. Every
project read/write/socket delivery checks current flags/generation/hash/link
expiry. Tests rotate after service return/before adapter session write.

Actual password/allow_guest_edit change rotates generation/revokes link; disable-
enable with same password never restores old cookies. Same state no-op; download
flags retain grants. No historical hash-only stamp adoption.

## Page and client

Public /editor/{folder}/access resolves exact folder→active ID for service.
Service selects password/editor/login. HTTP always renders landing without
redirect, including member/admin/unlocked; first head script clears fragment before
other scripts then allows navigation. Bootstrap: folder, projectId, destination,
safe passwordAvailable/linkAvailable. Form uses projectId API and navigates only
after correct acknowledgement. Account without membership may enter as guest,
without new membership/role. Normal member/admin skips password form.

Submit locks during verification. Error, incomplete ACK or wrong project_id retains
form/password, allows explicit retry, emits scriptneko: challenge-reset. No automatic
retry. Password/tokens never in localStorage/sessionStorage/receipts/logs; reload
clears fields. No operation_id/durable receipt; each retry checks current password/
challenge, one-use token may need refresh. Uncertain response may have an unreceived
cookie; HTTP200 alone is not success, same-origin client also checks project_id.

Neko label for=password-input and form aria-labelledby expose field/project.
Login link tabindex0 supports Windows WebKit ordinary Tab order, no positive
indices. Enter from input retains focus on refusal. Button submission moves focus
to form tabindex=-1 before disabling; on failure returns button only if focus
still there. User Tab/login/challenge focus moves outrank late replies. Challenge-
reset handlers also win; if plugin moves focus, host does not steal it. Theme
authors retain control IDs/label/form names; programmatic tabindex does not add
ordinary Tab stop. Success navigates; denial remains role=alert.

## Migration and development

Old editor guest_login removed without alias; form, limiter, policy list, fixtures
use new route. Current cookie readers/history/settings unchanged; at milestone
SQLiteV12/SDK/DOM versions unchanged. Refresh open forms after host update.
M04ae presence accepts account-without-membership guest grants only in editor.
Socket handshake captures cookie; HTTP unlock needs new connection/stamp, created
naturally by opening editor page. Challenge plugins implement public auth_challenge
[SDK](PLUGIN_SDK.md), never receive project password/tables. Custom clients use
public projectId/CSRF, shared HTTP, success/project_id checks; never reconstruct stamps/cookies.

Tests: test_guest_entry.py local/team, scope, ports outside transactions, challenge/IP,
races/errors, CSRF/origin/limiter, account/socket; guest-access/policy/security/plugin
tests and actual-session mobile/theme UI, retry/double submit, lost/malformed ACK,
late rotation. R02/F26.1 adds390/1280 px field names/autofocus, Enter wrong/right,
Tab/Shift+Tab, duplicate locking, pending/refusal focus, no login-link focus theft.
Controlled delayed refusal tests transport; other scenarios use real password/
rotation/backend. Actual CAPTCHA, physical keyboard/long load remain separate;
no external challenge calls. [Selections/results](../implementation/PROGRESS.md).
