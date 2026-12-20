# 0052 — Current collaboration target and historical context

Date: 03.10.2026. Status: accepted. Scope: K07d / SQLite V29.

## Context

Tasks, notifications, chat groups and images used the folder as a relation.
Historical targets could be absent. A task notification with its own copy
of the document/entry FK is also vulnerable to FK action-order conflicts when
an entry is deleted. An image-publication journal must know the original I/O path.

## Decision

The project is selected exclusively by an ID with an FK. A task has nullable document/entry FKs
and an immutable, private `context_snapshot` in closed version 1.
Deleting the target detaches the FKs, preserving metadata, revision and snapshot.

A `task` notification points only to the task; its public document
and entry come from the current task. An `entry` notification points to the document
and entry. The kind is immutable. A deleted task does not become a dialogue
notification. An unreachable target exposes neither historical IDs nor URLs in the API.

Chat groups and outbox reference the project through an FK. DMs remain account-level.
A project transport event contains project_id; the client filters it
by the current project. A guest grant has a fresh ID-based namespace;
old folder-based cookies are not adopted.

An active image references a document and matching entry. A pending reservation must have
an existing target. Completed receipts and cleanup retain the historical target and
immutable `storage_folder`. Retry checks current authorization before
reading the receipt and recovers the stored result before reading a deleted target.

Task CREATE requires command_version 2 and IDs. We neither reverse nor
recalculate old fingerprints. Other receipts retain their bytes; V29
changes only the location field in the historical public chat-group projection,
preserving ID, revision, other values and fingerprint.

## Effects and migration

V1–V28 are frozen. V29 rebuilds known tables in an isolated
runner transaction. Preflight rejects ambiguous relations and extensions to dependent
DDL; it neither creates identities for historical gaps nor performs I/O.
Unknown independent data is preserved. Sequences and evidence have
hash invariants and rollback, crash/retry and independent-backup tests.

There is no second writer or folder/ID resolver. We rejected copying
the task relation into notifications; a real DELETE test showed that such
duplication can block deletion because of FK action ordering.
