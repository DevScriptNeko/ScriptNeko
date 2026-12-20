# 0038 — Conditional replacement of own credentials

Status: accepted, 26.09.2026, M04ai.1.

## Context

The old `/me` and `/me/password` entry points combined the session, DB helpers and password changes.
The migration must preserve the feature without aliases or overwriting a concurrent
administrator reset. Hashing costs should not block the SQLite writer.
A write acknowledgement can be lost, and a response can arrive after another login.

## Decision

We introduce [SelfAccount](../development/SELF_ACCOUNT.md) with a private
credential port. We fetch the state in a short transaction, verify and hash
outside the store, then authorize again and write conditionally in a writer
transaction. The target always comes from the current session. GET returns an allowlist without
hashes, project lists or ACL sentinels.

Success requires a new login but does not emit `Set-Cookie`. The existing
hash-based marker rejects all old credentials on the next
authorization. We do not store passwords in receipts or retry operations
automatically. An account read and a deliberate login with the new
password resolve an uncertain outcome. Bodies and attempts are bounded before expensive operations.

## Consequences

Two concurrent changes have one winner. A reset/deactivation before the
publication transaction blocks the stale intent. An independent reset after commit
can replace the password again according to write order.
We do not change the database schema or the algorithm for existing passwords.
We remove the old endpoints and helpers; integration authors must migrate to v1.

This is neither a new session store nor a solution to all cookie races.
Login/logout, plugin challenges and their lifecycle belong to M04ai.2.
