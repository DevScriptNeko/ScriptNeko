# Guest access — F26 contract

Guest access works for unauthenticated sessions and accounts without membership
grants. It is project-specific, not server-wide. Same policy in local/team.
Tests use real sessions, password hashes, DB/exporter in temporary apps, not public tunnels.

## Policy and password

Administrator sets `allow_guest_edit`, optional password and separate
`download_allow_guest`. Setting a nonempty password enables guests. Clearing
password while enabled opens access without password; it does not disable guests.
Disabling blocks subsequent requests. Re-enabling with the same hash does not
restore old grants; actual enabled-flag changes rotate policy generation.
Since M04g, setting the same password retains its hash so retry does not log
guests out again. A different password creates a new hash/requires login.
Disabling/enabling alone does not rotate password. Administration uses
[GuestAccess/v1](GUEST_ACCESS_ADMIN.md); old settings GET/POST removed without aliases.

`POST /api/v1/projects/{project_id}/guest-session` accepts password-string JSON
or exactly `{token}` for a [guest link](GUEST_LINKS.md). Password challenge rules
below do not describe token exchange. Old guest_login removed without alias.
[Full entry contract, limits, ports](GUEST_ENTRY.md). Optional challenge_tokens is
a string-valued object following security-plugin protocol. Shared CSRF, origin
and login limits from http_security.py apply. Challenge verification precedes
password checking and must not move solely into UI.

Success contains success: true/matching project_id. Errors have success: false/error:

| Status | Meaning |
|---|---|
|400|Invalid JSON/password/token types|
|401|Incorrect password|
|403|Guests disabled, no password gate, rejected challenge or shared CSRF/origin denial|
|404|Missing/retired project|
|409|Access policy changed during password verification|
|429|Shared login-attempt limit|
|503|Verifier/database unavailable|

Earlier some failures returned200/success: false. Integrations must inspect
HTTP status/JSON; shared client does. No DB schema change. Password grant binds
project ID, hash, generation. Session password_stamp() is SHA-256 of project ID,
**actually verified password hash**, policy generation. After verification server
rechecks policy, but stores only the original grant even if another change follows.
Checking old password can never grant new-password access. Reads check current
hash; translation writes recheck inside canonical edit transaction.

This neither interrupts already-started ZIP transfers nor cancels every
parallel browser operation. Authorized reads may finish after policy changes.
No cross-tab coordination of all concurrent logins was added.

## Form and editor

Guest links independently provide a256-bit fragment secret, DB hash/TTL/generation
and editor-only access. They do not enable allow_guest_edit. Actual password/
enabled changes revoke links; download-flag changes retain them. First head script
removes fragment before other scripts and exchanges token through guest-session.
/access uses no HTTP redirect carrying that fragment.

Host static/editor-access.js enforces one submission, including repeated form
events. Errors are literal alert text; denial/network failures restore the original
button label/reset challenge while preserving entered password. Success stays
locked through navigation; folder URL encoded. Runtime includes i18n.js for the
then-added PL/EN messages; form/field IDs retain theme contract.

Autosave after revocation shows error/retains draft rather than navigating away
from user text. Existing draft mechanisms own recovery. downloadEditorFiles
permits one ZIP download with 120 s limit (M04f,[PROJECT_EXPORTS](PROJECT_EXPORTS.md)).
Server denials display JSON error;404 without message means no files. Other
network/protocol errors differ. Redirects rejected; valid application/zip required
before browser file creation. Client does not parse archive. Server always
checks access; an old visible button grants none. Reload updates button visibility.

## Acceptance

test_guest_access.py: local/team, actual passwords, rotation during verification,
types, project isolation, passwordless access, save, ZIP contents, disabled denials.
test_guest_access_ui.cjs: separate390 px guest context, wrong/right password, autosave,
download, rotation, draft after revoke, failure retry, duplicate submit/download, bad MIME.
Shared HTTP-security/plugin tests cover CSRF, login limits, challenge ordering;
fixtures offline. [E11 results](E11_RESULTS.md). Physical iOS/Android keyboard,
phone-system file save, real challenge and large exports remain separate;
small-viewport Chromium does not replace them.
