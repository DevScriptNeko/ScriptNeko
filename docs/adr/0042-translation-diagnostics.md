# 0042 — Attempt history and diagnostic files are separate resources

Status: accepted, 29.09.2026, M04ak.2.

## Context

The old view fetched 100 attempts from SQLite and filtered them locally. The
clear button truncated logger files, but the client reset attempt history that
the server had not deleted. Handler errors were swallowed. Retrying after a lost
acknowledgement could delete newer entries.

## Decision

History is read by project ID and an optional logical file key,
with pagination and server-side filters. An absent key means all files
in the project. Each attempt contains the current document key or the frozen key
of a detached historical job. An existing-file filter is based on
`document_id`, so renaming preserves history, while a recreated file does not
inherit detached attempts from the previous document. If the document no longer
exists, the frozen key allows its history to be read without creating a directory.
Count/rows and current credentials form one SQLite snapshot.
There are no raw provider messages; the projection contains state, identifiers,
times and a safe error code. The client uses literal DOM.

Installation diagnostics are a separate resource. Clearing affects only the two
active streams owned by Runtime. Rotated files and job history are
preserved. The operation has revision/operation_id and the latest receipt in memory;
a replay does not delete new entries, and another instance rejects the old revision.
Partial is an explicit per-file outcome, without pretending to provide atomicity.

## Consequences

We need neither a data migration nor a durable maintenance-command journal.
After restart, we cannot resolve an old command's outcome, but we will not execute it
again. The user deliberately discards the pending command before another
clear operation. History pagination is a live view, not a frozen-snapshot
export; entries may move between reads.

Old routes/helpers/formatter are removed without aliases. Public contract,
examples and limitations: [TranslationDiagnostics](../development/TRANSLATION_DIAGNOSTICS.md).
