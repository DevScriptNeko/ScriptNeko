# ADR 0028 — Attachment-operation recovery

Status: accepted, 25.09.2026, M04z.

## Problem

The old upload wrote a file before INSERT without an operation receipt. Retry
could create duplicates. Delete ignored unlink failure, while a failed commit
could leave metadata without a file. SQLite and the filesystem share no
transaction; deleting a file after an exception cannot resolve an uncertain
commit.

## Decision

V11 adds durable command reservations/receipts and a cleanup queue. Reservations
commit before write I/O. The fingerprint binds actor, operation_id, command
type, project/dialogue and image bytes. File publication and the later metadata
commit happen under a SQLite lock. The buffer is limited to 8 MiB and read from
the stream before taking the lock.

Failure leaves a known file without a visible record. Retry completes publication,
or a worker expires an unfinished reservation after 24 hours and cleans up its
files. Images are not deleted after uncertain commits. Logical deletion, receipt
and cleanup intent are atomic in the DB; a trigger also covers cascading entry
deletion. Receipts are not deleted with resources, and unknown files are not
scanned.

## Consequences

DB+filesystem atomicity is not claimed. Logical deletion may precede physical
deletion; the support report exposes queue/errors. Bounded I/O under the lock
may delay other writes but serializes retry/expiry/publication. A versioned
store with lease/fencing can be designed separately for greater scale.

Refresh events are retained for delivery and may be duplicated; recipients still
undergo current authorization. Clients retain unresolved Blobs and IDs in tab
memory without automatic upload or fictitious durability after reload.
[Contract and boundaries](../development/ATTACHMENTS.md).
