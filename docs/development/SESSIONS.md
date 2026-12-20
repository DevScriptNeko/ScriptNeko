# Browser sessions — M04ai.2

`Sessions` owns login, current-identity reads and session
revocation. It receives Unit of Work, a password verifier, marker function,
plugin-challenge verifier, dummy hash for nonexistent usernames
and a clock. The service imports neither Flask nor SQLite. The private adapter stores
only the random session token's hash, account ID, password marker, expiry,
revocation flag and one-time form-key hash.

## HTTP contract and themes

Machine-readable contract: [sessions.openapi.json](../../schemas/sessions.openapi.json).

| Entry point | Behavior |
|---|---|
| GET `/login?next=/editor/Example/` | Theme view with plugin challenge, fresh CSRF in cookie/meta and local navigation target |
| GET `/api/v1/session` | `{authenticated,user}`; user is null or `{id,username,role}` |
| POST `/api/v1/session/login` | Exact fields `username`, `password`, `challenges`, optional `next`; success `{success:true,redirect}` |
| POST `/api/v1/session/logout` | Empty JSON `{}`; success `{success:true,redirect:"/login"}` |

Mutations require a cookie, `X-CSRF-Token` and the same origin. The body limit
is 32 KiB before shared parsing. Trimmed username: 1–100
characters; password: 1–1024, untrimmed, valid Unicode. Challenges form a map
of at most 16 keys up to 100 characters and text values up to 4096 characters.
Login has a process-local limit of 20 attempts/minute per connection address. Proxy headers
do not select another limiter address or identity.

## Browser transport

The login form, login and access using an account cookie require
HTTPS or a direct loopback connection (`127.0.0.1`, `localhost`,
`::1`) without intermediary headers. Plain LAN HTTP does not support accounts.
This also covers creating/resetting accounts and changing an own password,
plugin settings/API keys, and guest password/link grants.
Socket.IO uses the same boundary. Unprotected transport yields
403 with `code: secure_transport_required` before exposing the form
or executing the operation. `X-Forwarded-Proto: https` alone from a remote
untrusted address does not grant access.

An HTTPS scheme from a reverse proxy is accepted only for a configured
trusted peer. The proxy must reject or overwrite headers supplied by
an external client and terminate TLS. Configuration trusts neither forwarded Host
nor forwarded identity/IP. Anonymous public data and direct
local HTTP remain available according to each resource's own policy.

A new HTTPS login sets `Secure`, `HttpOnly`, `SameSite=Lax` cookies.
After switching an installation from old HTTP to TLS, log out and
back in. Application rejection of an HTTP request cannot undo transmission
of a historical cookie previously issued without Secure;
credentials potentially exposed through old HTTP must be changed.
This transport-policy change does not rewrite passwords/hashes.

Invalid data/query yields 400; invalid credentials 401; CSRF/origin or
challenge 403; an authenticated session or consumed form 409; oversized body 413;
attempt limit 429; execution failure 503. Store/plugin errors do not reach
the client; the log contains only a fixed code. `code` is optional for shared
middleware errors. All dynamic responses have no-store.

`next` accepts only a local path beginning with a single `/`, without
backslashes/control characters, up to 2048 characters. Invalid `next` selects the default
administrator dashboard or My projects. It does not authorize the target.

Themes use shared `session-client.js`, loaded through
`@host/appearance_assets.html`. Forms have `data-session-command="login"`
or `"logout"`, POST method and a new `action`. Login uses username,
password, optional next and `challenge_<plugin_id>` fields. The client collects
challenges into a map, prevents double submit, shows errors with textContent,
clears passwords and stores no secrets in URLs/storage. After login acknowledgement
it checks current state before navigation. External themes must migrate
their forms; there is no alias for the old mutation.

## Lifecycle and concurrency

Challenge and password checks occur outside the store transaction. A nonexistent
username also verifies the dummy hash. Before publishing a new
session, the writer transaction rechecks account activity, role and hash.
A unique form-CSRF hash permits one successful login from the same
form, including across threads/processes. The loser receives 409. No password
is stored in a receipt. Success rotates cookie/CSRF;
guest grants do not transfer to a new account identity. Merely displaying
a form to an unauthenticated guest preserves their project grants.

A session lasts at most 7 days; reads do not extend expiry. The registry
works after restart with the same database and signing key. Expired entries are
cleaned on successful login. Revoked entries remain until expiry
to preserve form-key single use.

Logout revokes **that specific token** in the DB and emits no Set-Cookie. It can be
repeated with the same cookie/CSRF. Delayed logout does not delete a later
login's cookie. A read with an invalid session removes identity only for the request
and sends no cookie deletion. Session status then returns anonymous; protected
APIs return 401. Deliberately visiting `/login` creates a fresh form.

HTTP and Socket.IO check registry, current account and password marker; an already
authorized read/command may finish. Own-password changes
recheck session revocation in the publication transaction. The V13 trigger
revokes all account sessions on hash change or deactivation;
reactivation does not restore those cookies. Logout does not revoke other devices
or local-device bearers. Bearers retain their separate scope/stamp contract.
Project guests remain separate signed sessions without the account registry.

We do not promise response ordering between independent login forms.
The browser applies Set-Cookie in delivery order; a delayed response
can replace a newer form's cookie. **A revoked token cannot regain
access**, and the client checks current state before navigation. Do not
automatically resend passwords after error, timeout or lost ACK. A state GET
or another `/login` visit determines whether the cookie arrived. If commit
succeeded but the cookie was lost, a fresh form allows deliberate new
login; the undelivered token expires. Do not repeat a consumed form.

## Migration

SQLite V12 → V13 adds `browser_sessions`, indexes and a trigger. It rewrites
neither accounts, hashes nor projects. Old account cookies without a registry entry
receive no alias/adoption—login is required again. Migration is transactional
and append-only; an older application rejects a newer ledger. Downgrade
requires restoring a pre-migration backup, not deleting the ledger entry.

POST `/login` (405), `/logout` (404), LegacyWeb login/logout,
login_user/logout_user and verify_user helper were removed. GET `/login` remains the current
view, with Jinja endpoint `sessions_v1.login_page`. Guest/login challenges
use the instance PluginManager. Account bootstrap remains
in bootstrap/lifecycle; it neither creates sessions nor resets existing passwords.

Tests: `test_sessions.py`, `test_migrations.py`, `test_sessions_ui.cjs`,
SelfAccount/security/presence and full regression in
[PROGRESS](../implementation/PROGRESS.md). Physical devices, multiday
load and a distributed limiter need separate acceptance.

## View identity — M06.2a

`auth.current_user()` uses `g.auth_user` set by current-request session
verification. If that step has not run, it calls
`Sessions.current(session)`, checking token, password marker, account activity
and session revocation. user_id/user_role in a cookie alone are not identity.
Missing user_id returns None, including after clearing the session in the same request.
There is neither cross-request account caching nor an ID-only db_mysql read.

`db_mysql.get_user_by_id` was removed. Security code uses the credential
repository in an explicit transaction; views use verified sessions, while account APIs
still return only public Accounts fields. Test seeds have
a separate `credential_user` helper in test_plugin_app; it is not a host API.


## View access — M06.2b

After session verification, `access_policy.member_access(folder)` reads the current
grant through the application instance's ProjectsRepository; administrators retain
full access. Grants are not cached between requests. Editor views
and project plugin actions use it. Opening an editor as a guest grants no membership;
after membership revocation, global account roles grant no project permissions.

Editor context reads effective roles from EditsRepository: project roles
take precedence over global roles. The same resolver applies to writes.
Repositories are an internal storage boundary, not a public plugin API.
Extension authors should use the SDK and declared action policy.
There is no longer a project_access_required decorator or membership/entry/
effective-role helpers in db_mysql. Do not add a new data route to access_policy's
HTML branch: it needs its own resource authorization in a service.
