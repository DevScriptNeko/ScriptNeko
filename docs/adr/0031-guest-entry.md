# ADR 0031 — Separate guest entry from access settings

## Current reading — 2026-10-27

The verification and current-policy recheck boundary remains. The original
no-epoch and folder-cookie compatibility statements below describe M04ac.
Current grants use a project-ID namespace and current guest-policy generation;
editor capability links also have their own generation and expiry. Historical
folder cookies are not adopted. See [ADR 0055](0055-project-editor-capability-links.md).

- Status: accepted
- Date: 2026-09-26
- Scope: M04ac

## Context

Administrative flags/password had moved to GuestAccess/v1, but an editor
handler still unlocked sessions. The form used folder names rather than project
identity. Challenge, password and current-policy comparison rules were coupled
to Flask, making race tests difficult.

## Decision

GuestEntry owns short policy reads and verification through ports. The public
POST /api/v1/projects/{project_id}/guest-session adapter sets the grant cookie;
shared HTTP protection still requires CSRF/origin and limits attempts. Expensive
challenge/password verification happens outside the SQLite transaction. Project
and hash are rechecked afterwards. The cookie binds only the hash actually
verified; a concurrent password change must not substitute its new hash.
Callers still check current policy.

No sign-in receipts or automatic retries are introduced. Repeating the operation
requires current challenges/password. Passwords/tokens are not durable browser
drafts. The HTML page keeps its folder URL but provides projectId to the client.
A signed-in account without membership can use guest entry without changing
role. The old POST is removed after caller migration, without an alias.

## Consequences

No DB migration or session rewrite is required; the cookie name remains for
existing HTTP/socket readers. Policy may change after verification: the old
stamp does not authorize a new hash. No grant TTL or epoch is introduced;
re-enabling access with the same hash retains the old semantics. Rate limiting
remains process-local. A real CAPTCHA-provider integration requires separate
acceptance. [Contract](../development/GUEST_ENTRY.md).
