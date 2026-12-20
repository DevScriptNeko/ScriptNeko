# Job identity and source preparation — K07e

2026-10-03. [ADR0053](../adr/0053-job-document-identity.md),
[project model](PROJECT_ID_RELATIONS.md),[Jobs](JOBS.md),
[OpenAPI](../../schemas/jobs.openapi.json).

## Current contract

project_id identifies projects; document_id identifies documents. Internal
`TranslationJobs.create_file/prepare_file` accept project_id and relative
file_key. `latest(project_id, file_key)` resolves an existing document without
registering a read target, then finds its job by ID. No absolute-path/project-folder variant.

HTTP/SDK Job contains project_id and nullable document_id. Lists select each
live document's latest job. Detached terminal records remain separate history;
they never take over a new file's status. Detail by ID retains attempts/explicit
results. Retired projects remain unavailable through ordinary HTTP/SDK.

Job-table folder/file_key is the immutable source location at preparation time.
Current document labels come from catalog. Private source_context is closed
`{version:1,document_id}` and retains original target after live-FK deletion;
public SDK never exposes it. Project/document IDs and historical locations cannot
be replaced. Documents with nonterminal jobs cannot be deleted; documents with
jobs cannot move between projects. Deleting a terminal target detaches live FK.

ProjectCatalog.get, ProjectConfiguration.context and ProjectRecipes.get_project
accept IDs. Recipe adapters may receive authoritative metadata snapshots with
id, for example unsaved-setting previews. Export/per-file recipe selection use
explicit project/document relationships; locations are for I/O.

## Preparation, publication and manifests

Preparation reads known targets, parses sources, checks before/after hashes and
creates requests without writing. Transactional publication rechecks IDs,
locations, metadata, context, recipe and source hash. Concurrent document replacement,
registration or context changes produce source_changed. Explicit import/job
insertion occur only after these checks.

Manifest persists document_id alongside project_id, original location, hashes
and predecessor job_id/revision. Null means source not yet cataloged. A change
between selection/execution yields rejected/changed; an existing operation does
not adopt a new document or generate another ID. Worker checks live target before
I/O/provider and result application. Received results still apply without another
request; uncertain work needs explicit cost consent. Identity changes cannot bypass this.

## V29→V30 migration

New job_identity_schema.py migration leaves V1–V29 frozen. Runner atomically
rebuilds with integrity/FK checks:

- Preserved batch-entry document IDs take precedence over file keys. Foreign
  projects/conflicting batch or entry IDs block migration.
- Nonterminal jobs need live documents. Migration creates none on reads and
  performs no model call/source reimport.
- Terminal jobs lacking preserved target evidence remain detached. Missing
  historical targets/location changes are observations; history stays in DB.
- rowid/order, IDs, timestamps, revisions, leases, cancellation, batches/attempts,
  requests/results, errors and all other tables remain.
- Control/submission receipts gain IDs in their public Job projection; other
  fields, operation_id and unrecomputed request_hash stay unchanged. Manifests
  gain document_id without altering state/position/error/intent.
- Known DDL must match exactly; unknown jobs/documents dependencies block rebuild.
  Reports include counts/hashes, not private payloads.

Installation preflight supports V25–V30/current V30 through an isolated verified
backup copy. Never edit migration ledger manually or experiment on private data.

## Dashboard and browser

Dashboard.projects maps ID→project; folder is a label. Scanner/cache key by
(project_id, file_key), current source/recipe hash. Baselines/Jobs overlay responses
without entering file-classification cache; revoking baseline cannot leave false
completion. file_update hints refresh authorized API projections rather than
replacing targets from events. Slow reads coalesce; valid results are not discarded
merely because another poll arrived. Project changes still invalidate old replies.

Editor preferences use BrowserScope installation/account-or-guest/project_id.
Position stores document_id/entry ID, not row index. Font, spellcheck, launcher, hook
and overlay layout share that scope. No automatic old-folder-key adoption;
original localStorage data remains. Global appearance/language stay global.
Redundant BroadcastChannel removed: window drafts are independent and confirmed
changes arrive through existing revisioned transport.

## Acceptance

Tests reproduce folder reuse, missing/replaced documents, foreign SDK scope,
context changes during parsing, tampered manifest targets, public IDs/ACK validation,
source/cache refresh and baseline loss. Nonempty V30 fixtures cover opaque
receipts, unknown dependencies, rollback/process death. UI covers dashboard/
translator, literal names, retry, diagnostics, account/project isolation, position
restoration after reorder and overlay. [Commands/results/limits](../implementation/PROGRESS.md).
This is not full H04 or private-data/physical-device acceptance.
