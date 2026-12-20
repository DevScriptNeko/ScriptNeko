# 0053 — Translation jobs reference a document

Status: accepted, 03.10.2026 (K07e).

## Problem

Jobs had a project ID, but latest, the active-job index, dashboard and SDK
also used the folder or folder/file pair. Reusing a folder
could expose a previous project's job and direct the runner to another source.
Merely replacing the folder with project_id does not distinguish a deleted document from
a new document with the same key.

## Decision

`translation_jobs.document_id` has an FK to the document. Latest and the partial UNIQUE
use this ID. `project_id` identifies the job owner; a guard checks
that the document owner matches. The public Job has both IDs. The SDK checks the stored
project_id instead of supplying an owner from the current Invocation.

The folder and key stored in the job are immutable evidence of the prepared request's
source. The runner compares them with the document's current location before reading
the source, dispatching, and applying the response. A changed location produces
source_changed; it does not redirect approved work.

A terminal job may lose its live FK on document DELETE. A private,
immutable source_context retains the original ID. V30 uses IDs in
batch snapshots. Compacted terminal history without evidence of its original
target remains detached instead of inheriting the current document under the old
key. This case is a preflight observation, not history deletion.
A nonterminal job without an existing target must neither be migrated nor detached.

The queue manifest also freezes document_id (null before the first import).
A step rejects changes to this identity and its predecessor. Preparation/publication
accept a project ID and relative key, checking the catalog, context, recipe
and source. Parsing neither imports data nor calls the provider.

## Effects

V30 rebuilds the table and index, explicitly updating job projections in receipts
and manifest scopes. Operation IDs, request hashes, revisions, uncertain state,
lease, batch requests/results and attempts are preserved. There is no second
writer, folder alias or requeue during migration.

The dashboard cache and project preferences use IDs. Editor position references
document/dialogue IDs, so reordering does not open a different dialogue.
Documentation and acceptance: [JOB_IDENTITY](../development/JOB_IDENTITY.md).
