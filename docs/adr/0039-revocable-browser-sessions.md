# 0039 — Durable account session revocation

Status: accepted, 27.09.2026, M04ai.2.

## Context

A signed cookie with a password marker detects password changes, but merely deleting
the cookie on logout does not revoke a copy or a Socket.IO snapshot. A delayed
Set-Cookie from a read or logout can overwrite a later login.

## Decision

We add a minimal account browser-session registry in SQLite V13. The cookie
receives a random token; the DB stores its hash and current validity. The signed
cookie still carries the data needed by existing adapters, but HTTP and
PresencePolicy require a registry entry and an active account/marker.
We do not move all Flask sessions or guest grants into the new store.

Login verifies the plugin challenge and password outside the transaction, then publishes the session
after checking credentials again. The form-key hash is unique;
concurrent successful logins using the same form have one winner.
Login rotates the cookie/CSRF; logout idempotently revokes the token without Set-Cookie.
We do not store secrets in receipts or retry login automatically.

A trigger durably revokes sessions on deactivation or a hash change, regardless
of the write adapter. An own-password change also checks the session at publication.
Expired entries are cleaned up on login; validity is fixed at 7 days.

## Consequences and boundaries

A cookie copied before logout and existing sockets lose access. Delayed
401 reads and logout do not delete the new cookie. We do not arbitrate
Set-Cookie between independent concurrent forms; however, a revoked token cannot
be revived by delivery of an old response. The client checks session state
before navigation. Device bearers and guest grants retain their own lifecycle.

Every account authorization requires a DB read. The upgrade requires old clients
to log in again; the old API has no aliases. Migration, errors,
themes and lost-response details: [Sessions](../development/SESSIONS.md).
