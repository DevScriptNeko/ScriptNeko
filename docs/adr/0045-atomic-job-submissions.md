# ADR 0045: Atomic job creation and reset

Status: accepted. Date: 29.09.2026. Scope: M05b.1b.

## Problem

The old reset first canceled its predecessor, then imported the file
and prepared a new job. A preparation failure left a partial
reset; retrying the request could target a newer latest. Importing missing
entries had its own commit, independent of the queue.

## Decision

The project POST accepts the exact previous_job_id/revision, create/reset,
operation_id and cost confirmation. The existing TranslationJobs provides a shared
prepare_file without writes and publish_file in the caller's transaction.
Import, job replacement and a durable V15 receipt commit together, after
another session check and CAS. We do not introduce a second runner.

Running cannot be reset until the current call finishes;
the user first pauses the job. External costs cannot be rolled back atomically,
nor can a model call be killed. An exact replay touches neither the source nor
the new job. The browser retains the command before POST and requires an explicit retry.
We remove the superseded old endpoints without aliases.

## Consequences

Concurrent commands may repeat local parsing, but
only one commits. The short publication transaction includes verification
of the bounded source and import; it excludes parsing and the model.
Receipts are durable; future retention must preserve the retry guarantee.
The host/SDK preserves its creation contract through shared prepare/publish.
Global start/stop and list/detail/retention remain separate stages.

Contract, migration and tests: [JOB_SUBMISSIONS](../development/JOB_SUBMISSIONS.md).
