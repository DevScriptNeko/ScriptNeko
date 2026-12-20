# ADR 0046: Atomic pause of the reviewed queue scope

Status: accepted, 29.09.2026, M05b.2a.

## Problem

Legacy `/stop` performed a separate transaction for each latest job.
An error after the first change left the queue partially paused.
A repeated request selected the scope again and could therefore pause new jobs.
The client did not check response status, and polling unlocked the button.

## Decision

A scope read returns a hash of candidate ID/control_revision values. The new POST
checks this hash in the same transaction as all pauses and the V16 receipt.
Authorization belongs to the service; transport uses a small, strict body. Reusing
`jobs.change_job` preserves runner semantics. We do not replace an existing cancel
with pause. Partial success is not a public outcome.

Replay occurs before CAS, always after current authorization. The browser
persists the command before POST, restores it after a lost ACK, and does not read
a new scope during retry. We remove `/stop` without an alias.

## Consequences

SQLite holds one write lock during short DB operations, without networking,
parsers, providers or import. The cost grows with the number of active jobs.
A runner revision between GET and POST produces an explicit conflict instead of implicitly
expanding the scope. An ACK can confirm the pause flag of a call still in progress;
its result is preserved. New jobs may start after commit.

Global start requires file preparation and different cost boundaries;
M05b.2b designs it separately. We do not move parsers/the model into this
transaction or create a second runner. Receipt retention: M05b.3.

Contract and evidence: [QUEUE_CONTROLS](../development/QUEUE_CONTROLS.md).
