# Secure links to the project editor

[OpenAPI](../../schemas/guest-link.openapi.json), [guest entry](GUEST_ENTRY.md), [password and download policy](GUEST_ACCESS_ADMIN.md).

A link grants a limited ability to edit dialogues in one project without an account. It creates neither membership nor a role, and does not enable `allow_guest_edit`. `secrets.token_urlsafe(32)` supplies 256 bits of randomness; the server stores only the secret's SHA-256, a random generation, and an expiry. Invited people can share the link until it expires or is revoked. This is deliberately a shared capability, not an identity for an individual guest.

## One API contract

Administrators use `/api/v1/projects/{project_id}/guest-link`:

- GET: `success`, `project_id`, `enabled`, `expires_at`, `revision`. Never the token/hash.
- POST: exactly `{revision, expires_in_days:7|30|90}`. The UI defaults to 30 days. After project finalization, it creates/rotates the link and returns its status, `token`, and `entry_path`.
- DELETE: exactly `{revision}`. It removes the hash/expiry and retains a new generation.

`expires_at` is ISO8601 UTC with `Z`, or null. An expired link has `enabled:false` but retains its expiry until revoked. Closing access in the wizard should also revoke such a record. `revision` is a 64-character fingerprint of the complete current guest policy without disclosing private fields. Revocation and rotation retain a new generation, preventing an older request from before creation/revocation from restoring access (ABA).

POST is permitted only for finalized projects; drafts return 409. GET/DELETE also work for drafts. Every operation checks the active administrator's current database role. Mutations require the same origin and CSRF; the 4096-byte body limit is set before JSON parsing.

Issuing and exchanging the plaintext secret require HTTPS. The only exception is direct loopback HTTP: a local host and loopback peer without proxy headers, including in the team profile. `TrustedProxyScheme` accepts only explicitly configured peers. HTTPS response cookies are always Secure/HttpOnly/SameSite=Lax, even if the installation also allows local HTTP.

There is deliberately no durable secret receipt. After a lost acknowledgement, the client reads GET and offers **explicit rotation**, creating a new link with the current revision. It does not automatically retry POST, recover the previous token, or store it in the wizard draft, localStorage/sessionStorage, logs, or configuration.

## Fragment and session exchange

The client builds `origin + entry_path + '#token=' + token`. `entry_path` is `/editor/<encoded-current-folder>/access?project_id=<id>`; the ID is canonical and the folder remains the page location. The server verifies their agreement. The secret never enters the query, path, `next`, or Referrer.

`/access` **always renders a landing page**, including for members, administrators, and visitors with a current guest cookie. An HTTP redirect would transfer the fragment to the next URL before JavaScript runs. The first blocking script in head is the host's `editor-access.js`: a private closure reads a valid fragment and `history.replaceState` removes it immediately. Only then do the theme, challenge, and shared HTTP client run. If stripping fails, navigation switches to a clean URL without exchanging the secret.

Once the DOM is ready, the client calls the existing POST `/api/v1/projects/{project_id}/guest-session` with exactly `{token}`. Shared CSRF/origin checks and a limit of 20 attempts per transport IP in 60 seconds apply across all project IDs. The full body limit is 327680 bytes before JSON; token mode requires exactly 43 `[A-Za-z0-9_-]` characters.

A strong token does not invoke external CAPTCHA or password verification; separate `{password, challenge_tokens?}` mode retains its existing challenge gate. Success contains only `success:true, project_id` and a signed session cookie. The cookie does not contain the token. The client clears its token after one attempt; an error requires reopening the complete link. There is no automatic retry.

Opening a new link on the same page may be hash-only navigation. The head listener also strips that fragment and consumes the event containing newURL. An explicitly supplied replacement has navigation priority; its exchange waits for the earlier POST to finish so a late Set-Cookie/acknowledgement cannot override the new grant. The landing page uses `Cache-Control:no-store` and `Referrer-Policy:no-referrer`.

## Current policy across all channels

`services/guest_policy.py` is the shared HTML, HTTP, and Socket.IO boundary. A link grant carries `link:<generation>`; every operation and live delivery checks the current generation and `now < expires_at`. Expired or malformed links cannot open access without a token. Rotation, revocation, and project withdrawal also cut off existing cookies/sockets. An HTTP response authorized and started before a policy change is not guaranteed to be interrupted.

The link permits dialogue reads/edits, their comments, history, attachments, translation-memory reads, and editor context. It blocks tasks and chat, including for signed-in accounts without project membership; administration, settings, AI, native/review/bulk/copy, import, and independent glossary/memory writes are also blocked. Automatic TM recording after an allowed dialogue edit belongs to the same editing service. Export requires explicit `download_allow_guest=true`. Sockets deliver only editor events `entry_updated` and `attachment_changed`, plus presence/selection, without task/admin hints.

Editor bootstrap publishes one `guestLinkOnly: boolean`: a nonmember whose current access comes from the link. It does not change the actual account's `isLoggedIn`, identifier, or roles. The presenter restricts navigation to the editor and read-only glossary, normalizing unavailable tabs and task links to the editor. `TasksPorts.canAccess()` disables task reads/actions; `GlossaryPorts.canWrite()` blocks term management but retains reading, searching, and sorting. Project AI, Luna, chat, and notifications do not start reads in this view. These are presentation restrictions; HTTP and Socket.IO authorization remain the security boundary.

Creating a link disables the earlier passwordless open-guest bypass. An existing project password remains a separate feature. A real password or `allow_guest_edit` change revokes the link and rotates the password-policy generation. Changes only to download flags preserve the link. Saving identical state again is a no-op and does not sign guests out a second time.

Internal `_guest_link` and `_guest_policy_generation` metadata are private; no public project projection may serialize them. There is no DDL, parallel API, or adoption of historical cookies.

## Verification and design basis

`test_guest_link.py` and `test_guest_link_policy.py` use isolated local/team applications with actual databases, CSRF, cookies, and sockets. They cover TTL, roles/isolation, rotation/ABA, hash-only storage, strict bodies, fragment landing, HTTPS/direct-loopback, revocation after grant issuance, and export protection. `test_guest_entry.py` and `test_guest_access.py` protect the existing password flow. Tests do not contact Cloudflare, VNDB, or AI.

Randomness, storage, and expiry rules apply [OWASP URL token guidance](https://cheatsheetseries.owasp.org/cheatsheets/Forgot_Password_Cheat_Sheet.html#url-tokens); transport, cookies, and session invalidation follow [OWASP Session Management](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html). These principles are applied to a shared capability, not a password-reset mechanism.
