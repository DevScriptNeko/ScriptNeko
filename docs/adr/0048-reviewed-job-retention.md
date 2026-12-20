# ADR 0048: Confirmed compaction scope and durable receipt

Status: accepted, 29.09.2026, M05b.3b.

The old compactor selected terminal jobs again at apply time. The set could
grow since preview, and a lost ACK had no retry identity.
Authorization occurred outside the compaction transaction; HTTP contained SQL access.

We choose JobRetention with a credentials/persistence unit of work. A read
returns the first 1000 candidates, a cutoff and a hash of the displayed records.
The command supplies the same cutoff/hash and operation_id. A fixed cutoff
prevents elapsed time from expanding the set. CAS before writing detects
other changes in the batch. Compaction and the V18 receipt share one commit.
Replay checks the current actor and body hash before reading a new scope.

We do not store a separate durable preview: the public scope with CAS is sufficient
because there are no external effects or lengthy preparation. There is no
automatic retention or partial execution. A larger set requires
another preview and a separate command. The compactor does not decode prompts or
results; it uses durable batch counters.

Receipts and manifests remain without TTL. Deleting operation_id without changing
the retry contract is prohibited. Any future archival will be a separate
decision involving tombstones or a defined retry period. Compaction is logical;
it does not erase data from backups or SQLite/WAL pages.

Consequences: V18, a new body and preview endpoint, and removal of the old compactor
without an alias. No new runner or web panel. Counters, attempts,
history/TM, outbox, exports and all existing receipts are preserved.
The [contract](../development/JOB_RETENTION.md) defines errors and client migration.
