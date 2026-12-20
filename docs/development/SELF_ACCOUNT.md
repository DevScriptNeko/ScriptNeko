# Own account — M04ai.1

`SelfAccount` receives a Unit of Work factory, password verifier/hasher and
credential-marker function from the composition root. The service imports neither HTTP,
SQLite nor global runtime. The credential repository is a private service
port; plugins do not receive hash access. Public contract:
[OpenAPI](../../schemas/self-account.openapi.json).

## Reads and writes

- GET `/api/v1/account` returns only `id`, `username`, `role` of the current
  active account. It requires a session cookie with the current password marker.
- POST `/api/v1/account/password` accepts exactly `current_password`
  and `new_password`. It requires the same session, valid origin and CSRF.
  It cannot target another user.
- A successful write returns `{"success":true,"requires_login":true}`. The user
  logs in again. Reads and successful writes do not emit `Set-Cookie`.
- Available projects come from paginated
  [Projects API](PROJECTS.md), not a `projects` field or `__all__` marker.

The current password has 1–1024 characters, the new one 15–1024, like the existing accounts API.
Both must be valid Unicode text; neither is trimmed nor normalized.
The whole body is limited to 16 KiB before middleware JSON parsing.
Unsupported fields/query or invalid types yield 400. A missing/expired session
yields 401; invalid current password/CSRF/origin 403; oversized body 413; attempt limit
429; execution failure 503 without store details or secrets.
Responses have `Cache-Control: no-store`. Error `code` is optional
because shared HTTP protection returns `success:false,error`.

The 20-attempts/minute limit applies to client address + endpoint + account before
password verification. It is process-local, not distributed.
Account reads remain available after the password-change limit is exhausted.

## Races and lost responses

Fetching private credentials ends its transaction before verification and
hashing. Saving begins a new `BEGIN IMMEDIATE` transaction, rechecks
account, activity and marker, then performs a conditional UPDATE by
ID and previous hash. A concurrent administrator reset or deactivation
that wins before this transaction blocks the write. Of two changes based on
the same credentials, at most one can succeed. Even an invalid
current password does not conceal access revocation during verification.

The new hash invalidates old cookies, device tokens and authorization of subsequent
Socket.IO events. It does not cancel an already-authorized read. There is no new
domain event containing the password; consumers check the existing marker.
A successful response neither removes nor creates a cookie: delayed
delivery should not overwrite a later login.

**Do not automatically retry POST or store passwords in drafts, localStorage,
URLs or logs.** After a lost response or 503, commit may have succeeded.
Check account GET; 401 means login is required. Try the new password
in the login form. If the session remains valid, the user may deliberately
try again. There is no receipt or idempotency key storing
a secret. A change with the new password equal to the old one also rotates hash/marker.

Example using the existing browser client:

```js
const result = await scriptNekoApi.request('/api/v1/account/password', {
    method: 'POST', json: {current_password: current, new_password: replacement}
});
// On success show the login form. Never retry from catch.
```

## Migration and boundaries

GET `/me`, POST `/me/password` and unused DB helpers `get_user_projects`
and `update_user_password` were removed without aliases. At M04ai.1 the application had no
self-service password form; that stage moved the public API and its
tests/integrations. The form was added later in R02/F13, described below.
M04ai.1 did not change schema V12. M04ai.2 adds V13 and
[Sessions/v1](SESSIONS.md): logout revokes a token in the DB, and own-password changes
also check its validity in the publication transaction. Accounts are not
rewritten. Cookie-ordering boundaries are described in the session contract.

Tests: `test_self_account.py` (local/team, CAS, access revocation, rollback,
lost commit acknowledgement, body/CSRF, rate limit, socket/bearer and schema)
and `test_self_account_ui.cjs` (real login form and new API client).
Acceptance results are in the [ledger](../implementation/PROGRESS.md).


## Product form — R02/F13

`static/self-account.js`, included through shared appearance_assets bootstrap,
handles `data-account-open` buttons. Neko offers them in the dashboard,
translator, editor's signed-in-user menu and My projects page.
Guests receive no button; the API independently requires a full-account session.
There is one controller and one on-demand native `dialog`, without copies
of logic in templates. `.self-account-dialog` presentation belongs to the theme.

Opening reads the current account; saving stays disabled until a valid read.
Fields have labels and current-password/new-password autocomplete; a hidden
username field helps password managers. The new password must be repeated.
Passwords are not trimmed. Browser validation helps the user; the server
remains the source of validation/authorization. Interface text: EN/PL/KO.

Passwords are cleared immediately after submission, including rejection, and on closure.
They enter neither localStorage/sessionStorage/drafts/URLs. Save button/fields
are locked during the command; reopening does not remove that lock.
A late response from an earlier opening does not populate a new form.
Successful acknowledgement shows a `/login` link, without extra logout,
cookie writes or forced navigation that could interrupt editor work.

After an uncertain write (network/timeout/5xx/invalid acknowledgement), only
account GET is performed. 401 advises login with the new password; an active session
allows deliberately entering passwords again. A failed check blocks saving
and provides a button retrying only GET. POST is never retried automatically.
A successful read with another ID requires login again. Closing the window neither
cancels nor undoes a submitted command. Session boundaries above remain.

Form tests: `test_self_account_form_ui.cjs`—entry points, mobile,
light/dark, keyboard/focus, guest, real change/login, invalid password,
mismatching confirmation, lost ACK, unconfirmed commit, unavailable GET,
close/reopen during a write and no secrets in browser stores.
This does not replace acceptance with a physical keyboard or external password manager.
Results and regression scope are recorded at the end of [PROGRESS](../implementation/PROGRESS.md).
