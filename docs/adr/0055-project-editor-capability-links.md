# ADR 0055: Revocable capabilities for project dialogue editing

Date: 2026-10-08. Status: accepted.

## Context

The project wizard needs anonymous editing by people with an explicit shared
link. Setting allow_guest_edit without a password would grant anyone who knows
the folder URL access. Password-only grant checks were duplicated across HTML,
HTTP repositories and live delivery, and disable/enable could restore old grants.

## Decision

Use one administrator lifecycle `/api/v1/projects/{project_id}/guest-link`
(GET/POST/DELETE), then exchange a strong bearer token through existing
`/guest-session`. Generate 32 random bytes, persist only SHA-256, retain a fresh
generation on rotation/revocation, and enforce a 7/30/90 day exclusive deadline.
There is no secondary URL/API, recoverable plaintext or secret operation receipt.
Issuance and exchange require TLS except direct loopback HTTP.

Carry the secret in `#token=...`. Always render the entry page, regardless of
current account/grant, so HTTP redirects never propagate the fragment. The first
blocking head script removes it before any other application/plugin script and
POSTs it once after the HTTP client is ready. POST ACK loss requires explicit
rotation using a current revision, rather than an automatic retry.

One services/guest_policy helper authorizes every HTML, HTTP and socket consumer.
Capability grants are editor-only: dialogue editing and associated resources,
with explicit export permission. They never grant project membership, AI,
administration, tasks, native/review/import/bulk/copy or glossary writes.
Current members keep their normal account authority. Socket delivery rechecks
policy and admits only editor events for capability recipients.

Actual password/allow_guest_edit changes rotate password policy generation and
revoke a link atomically. Download flags and identical desired-state retries do
not revoke. A new link closes an existing passwordless open-guest bypass.
Private metadata is sufficient; no DDL or adoption of historical grant cookies.

## Consequences

The shared URL can intentionally serve several visitors; it does not identify
each person. Possession of the link gives the documented limited capability
until expiration/revocation. Old cookies remain signed but lose current authority,
including already-open socket delivery. Already-authorized HTTP responses may
finish after a policy change; this does not authorize later commands.

Custom themes must keep the entry script first in head and provide access-status.
The canonical DOM contract and Neko are updated together. Existing password-only
tests seed the new project/generation stamp without runtime compatibility aliases.

See [GuestLinks contract](../development/GUEST_LINKS.md),
[OWASP URL token guidance](https://cheatsheetseries.owasp.org/cheatsheets/Forgot_Password_Cheat_Sheet.html#url-tokens)
and [OWASP Session Management](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html).
