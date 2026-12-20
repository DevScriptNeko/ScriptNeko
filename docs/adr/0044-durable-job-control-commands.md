# 0044 — Queue commands identify a job, revision and durable identity

Status: accepted, 29.09.2026, M05b.1a.

## Problem

Control by file key selected latest at write time. A delayed
retry could therefore change a newer job. The job ID alone does not protect against
another resume after a subsequent pause or a state cycle returning to queued.
HTTP, the trusted host and SDK must preserve the same stop semantics.

## Decision

A pause/resume/cancel command has revision and operation_id. Current
credentials, CAS, the state change and the receipt form one transaction. A trigger
increments the revision when state/cancel_requested changes, independently of
the runner, SDK or HTTP path. Control uses the shared change_job.
Reading latest only prepares a command; a write never selects latest.

The receipt survives restart and newer changes. Replay checks the current role,
actor and fingerprint, returning a historical ACK without repeating the effect.
The browser persists the command before sending it and, after an uncertain outcome,
allows only that command to be retried. A known rejection requires another read before a new command.

## Consequences

V14 adds a revision/trigger and a receipts table without rewriting payloads.
There is no automatic receipt deletion or promise of exactly-once provider cost.
Resuming uncertain/failed still requires confirmation. The next
creation/reset migration must bind import and the new job to a durable
command identity; the current receipt does not resolve that flow.

[Contract, examples, boundaries and migration](../development/JOB_CONTROLS.md).
