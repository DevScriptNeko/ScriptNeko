# ADR 0007: Local queue and explicit provider uncertainty

Status: accepted, E06, 12.09.2026.

## Context

A status dictionary and `.progress` written after API calls could not distinguish
failure before a response from failure after saving a result. Automatic restart
could repeat a paid request. One outbox observer blocked the remaining effects.

## Decision

Job/Batch/Attempt are SQLite records. A bounded executor processes one batch
under an atomically granted lease; the supervisor is a runtime resource. Retain
the prepared request and revisions, separating durable dispatch, received result
and the EditService transaction. Snapshots do not copy provider secrets. Source,
recipe or provider-code changes stop work instead of changing it during execution.

Interruption before a durable result means `uncertain`; incurring the cost again
requires informed confirmation. Retained results are applied with their original
revisions and operation ID. Exactly-once execution cannot be promised for an
external API.

The outbox has per-receiver acknowledgements/backoff and an event-ID idempotency
contract. Acknowledging an event is not another edit. The UI reconstructs state
from the DB; a missing socket does not mean status is lost. A future E07 receiver
will replace direct Discord delivery.

## Consequences

No broker or separate database server is required. Data-dir still has one process
owner. Claiming is safe across concurrent threads, but does not promise
multiprocess file export. A trusted plugin may exceed its timeout; the host does
not kill arbitrary Python code. A lease revokes an old worker's write authority,
and shutdown does not destroy that worker's resources.

Snapshots contain content, so reads are controlled and retention is explicit.
Payloads of terminal jobs can be compacted without deleting history. The full
artifact/backup policy remains E10. Contracts, transitions and limitations:
[JOBS](../development/JOBS.md).
