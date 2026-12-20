# ADR 0005 — Conditional dialogue writes and durable events

## Current reading — 2026-10-27

`EditService` still requires an explicit actor, resource identity, expected
revision and operation ID, with durable replay/conflict rules. Schema V3 and V10
below identify historical milestones; they do not state the current schema
version or the complete set of current editing surfaces. The current entry
contract is documented in [EDITS](../development/EDITS.md).

Status: accepted, E04, 11.09.2026.

## Context

Web, review, native and AI clients had different DB/output writes, policies and
history. Two clients could overwrite each other without notice. A network
response could be lost after commit, and retrying duplicated effects. An empty
target was sometimes restored from a file.

## Decision

Every active write uses EditService with an explicit actor, resource IDs,
expected revision and operation ID. The SQLite UoW serializes validation and
the entry, revision, history, TM, outbox and acknowledgement writes. Changing
one target during a batch rejects the entire batch. The service checks locks
and ACLs. Clients retain drafts and require explicit conflict resolution.

The DB is the source of truth. Output is an atomically replaced compatibility
projection. Importing an existing key reports differences without overwriting
the DB. Plugin validators run before commit; observers run afterwards. A retried
request receives its original result. A redelivered event retains its event ID
and requires an idempotent receiver.

## Alternatives and consequences

Timestamps as revisions, last-write-wins and separate native/AI saves were
rejected. A SQLite+file+external-plugin transaction cannot be promised because
there is no shared coordinator. The outbox permits export recovery after a
failure without undoing work.

Old clients must send a revision and operation ID; otherwise HTTP returns 428.
Schema V3 does not change existing content. Operations have durable receipts
and a growing outbox; retention, receiver-specific retries and durable jobs
belong to E06. The first dispatcher preserves order, so a failed export delays
subsequent ones. A DB TM generation independently tracks cache freshness. One
host process with many clients is supported. E07 will build SDK host services
on this service without exposing the raw DB to plugins.

Contract and examples: [EDITS](../development/EDITS.md). Evidence:
[E04_RESULTS](../development/E04_RESULTS.md).


## M04m update — 25.09.2026

Single browser/status/lock writes use one v1 PATCH entry point addressed by
three resource IDs. A thin adapter resolves session/CSRF and audit peer; surface
is not a client parameter. The service still compiles the same Edit and
fingerprint, allowing an earlier committed operation to be acknowledged without
repeating effects. The three replaced routes and facades were removed after
all callers migrated, with no aliases.

The current role required by the changes is also checked before replay. Clients
retain the original intent until resolution; a new Socket.IO state does not
replace the expected revision of a pending attempt. This applies to translations
and metadata. No second writer service or data migration was added; the schema
remains V10. Native/review/bulk retain their existing entry points for later
migration batches.
