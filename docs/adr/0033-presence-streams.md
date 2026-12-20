# ADR 0033 — Instance-owned presence and versioned Socket.IO streams

## Current reading — 2026-10-27

Instance ownership, revisioned subscriptions and current delivery authorization
remain. The original logout limitation below was superseded by
[ADR 0039](0039-revocable-browser-sessions.md). `PresencePolicy` now checks the
durable account-session registry on use, so logout revocation also rejects a
copied account cookie or an existing socket snapshot. Guest grants retain their
separate current-policy checks.

Status: accepted, 26.09.2026. Scope: M04ae.

## Problem

Presence, online state and delivery were split across global facades, Runtime
SimpleNamespace and LegacyWeb handlers. Clients accepted any join callback as
success. Selection allowed a missing version, while deduplication and greetings
identified people by name. Delivery interpreted signed-in accounts using guest
grants differently from HTTP.

## Decision

Use one in-memory Presence service per runtime, current-permission policy over
a read-only repository and a Socket.IO adapter. Credentials snapshot the session
at handshake; name/role come from the DB, not client-supplied identity. Delivery,
connection-check and diagnostic ports are injected. I/O and permission checks
stay outside the state lock; after I/O, mutation rechecks the session object
so it cannot restore a disconnected SID.

Commands are versioned, with explicit ACKs, project/document IDs and mandatory
increasing selection_revision. Separate runtime stream_id and join
subscription_id reject old generations. Snapshot revision is assigned while
copying state. Deduplication by participant_id selects the latest activity among
remaining tabs. Greetings go only to the selected participant.

A current guest stamp supports editor events even for an account without a
membership grant. It does not extend chat, online-account or device permissions.
Old names and facades are removed together with migration of the client and
publishing modules. No durable presence queue, new table or broker is added.

## Consequences

Clients need updating and reload; old events have no aliases. Reconnect restores
presence without replaying historical greetings. Cookie changes require a new
handshake. Cookie logout alone does not globally revoke every already-open
connection; current DB ACLs and password fingerprints still protect each use.
State, contract, tests and performance boundaries are described in
[PRESENCE](../development/PRESENCE.md).
