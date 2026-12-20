# Graphics actions, MCP and private image transfers

The graphics module uses `ProjectGraphics` for every mutation, including AI
actions. MCP, approved assistant suggestions and approved AI-team proposals use
the same `GraphicsActions` executor and exact schemas in
`src/scriptneko/domain/graphic_actions.py`. There is no AI-specific replacement
for project roles, revision checks, task creation, reviews or image storage.

## Action envelope and transaction boundary

An action is `{ "name": "add_graphic_comment", "arguments": { ... } }`.
The host supplies the authenticated actor, canonical project UUID and durable
operation UUID separately. Model arguments cannot override them.

```python
prepared = actions.prepare_batch(actor, project_id, proposals, operation_id,
                                 confirm_cost=approved_cost_checkbox)
with graphics.work(write=True) as work:
    result = actions.apply_batch_in_work(
        work, actor, project_id, proposals, operation_id,
        snapshots=frozen_snapshots, prepared_by_index=prepared)
    # Save the caller's approval/review receipt on this same connection.
    work.commit()
```

Preparation decodes uploaded PNG/JPEG bytes and captures immutable provider/image
evidence outside the SQLite writer. `apply_in_work` and
`apply_batch_in_work` neither open nor commit a transaction. Canonical mutations
publish notifications and change events only through `work.after_commit`.
Failure of any command rolls back the whole bundle, its comments/tasks, image
versions, upload consumption and all receipts.

The batch first checks complete host snapshots and every original expected
revision. Only clocks advanced by preceding commands in this same writer can
be rebased. Original-version identities are never rebased. Image enqueue/apply
commands run before metadata commands while preserving original action indexes
and child operation identities. Newly queued image jobs are sealed after the
approved metadata/text changes, with final context and token reservations in the
same transaction. Previously committed image admissions are never resealed.

Snapshots include metadata, selected localization, source SHA-256, all immutable
version/review clocks, assigned tags, the last ten comments and an all-comment
revision digest, task links with task revisions, and a bounded tag catalog with
an all-catalog revision digest. Large comment bodies are explicitly truncated
in model evidence. Complete comments remain available through MCP item reads.

Durable receipts bind actor, project, operation and exact action intent. Current
account/project/module/role permissions are checked before receipt replay.
MCP work also rechecks OAuth scope, consent, revocation and deadline immediately
before commit, including replay. A successful upload operation can be replayed
after its temporary staging session expires.

## Canonical mutations

| Action | Meaning |
| --- | --- |
| `update_graphic_metadata` | Exact revision plus supplied metadata changes |
| `update_graphic_text` | Exact graphic/source/localization evidence; text, notes or working state |
| `add_graphic_comment`, `edit_graphic_comment` | Canonical comments, revisions and mention notifications |
| `create_graphic_task`, `link_graphic_task` | Normal project task linked to the existing graphic/version/comment; no duplicate image upload |
| `create_graphic_tag`, `assign_graphic_tags` | Project tag creation and exact tag-set revision |
| `review_graphic_version` | Draft submission, approval or requested changes using canonical roles/transitions |
| `archive_graphic`, `purge_graphic` | Reversible archive, or administrator-confirmed purge of archived image bytes |
| `import_graphic`, `upload_graphic_version` | Verified private `upload_id`; immutable PNG/JPEG version and blob reuse |
| `request_graphic_image_edit` | Host-approved, budgeted image edit admission; paid provider dispatch after commit |
| `apply_graphic_image_edit` | Explicitly apply a completed reviewed output as a new draft; never automatic approval |

`update_graphic_text` uses the same five work states as the graphics editor:
`not_started`, `in_progress`, `todo`, `in_review`, `approved`. Every action that
includes `status` must also pin `expected_version_id` and
`expected_review_revision` (both null without a current localized version), as
well as the already required source, graphic and localization revisions.
`graphic_details`/`get_graphic_localization` return the current review clocks.
Chat checks them against its frozen host evidence before presenting a proposal;
MCP and AI teams execute the canonical command with the actor's current roles.
Approval requires reviewer permission and current-source image evidence.
Review rejection remains `changes_requested` in immutable review history and
moves current work to `todo`. Staleness is a separate diagnostic, never a sixth
work state. AI detection marks required untouched assets `todo`, and subsequent
pipeline stages retain the exact revision checks that protect human work.

V62 archive adoption maps old current-localization rejection/staleness to `todo`.
Frozen automation snapshots and selection filters remain typed historical
evidence, including pre-V62 `changes_requested`/`stale` values in those specific
history fields. They are not accepted by current commands or list filters;
imported history never executes. Raw model prompts, responses, review decisions
and evidence are preserved through export/import.

`request_graphic_image_edit` model arguments do not include `confirm_cost`.
The host must obtain cost approval and call preparation with `confirm_cost=True`.
MCP exposes the same approval as a required top-level tool argument. Image jobs
use the provider's declared image-edit capability; selecting a text-only model
does not turn it into an image editor. Uncertain provider outcomes must not be
blindly retried because the original call may already have been billed.

## Private image transfer

MCP JSON requests remain small; complete 32 MiB images are never sent in one
tool argument. No image-input action accepts a URL or a filesystem path.

1. `begin_graphic_upload`: authenticated actor/project, operation UUID,
   filename, exact byte count and lowercase SHA-256.
2. `append_graphic_upload`: append at `received_bytes`, with base64 encoding of
   exactly 48 KiB raw data except the final chunk. Identical chunk replay is safe;
   gaps, overlap and replacing bytes at an existing offset are rejected.
3. `complete_graphic_upload`: verify total bytes, SHA-256, PNG/JPEG signature,
   extension, decoder validity, animation and dimension/pixel limits.
4. Use the resulting private `upload_id` in an import/version action. Consuming
   it and inserting the canonical immutable version share one transaction.
   Staging bytes are removed during the same commit. Existing project blobs
   with the same digest are reused.
5. `get_graphic_upload` returns private progress; `cancel_graphic_upload`
   discards staged bytes without deleting committed versions.

Incomplete sessions expire after 15 minutes. Verified ready uploads remain
available for 24 hours for deliberate human review; repeated verification does
not extend that deadline. Expired sessions are inaccessible and cleaned
when a new transfer is admitted. Reserved active capacity is bounded to 128 MiB
and eight transfers per user, 512 MiB and 128 active transfers per installation;
short-lived receipt/session counts are separately bounded. The advertised
declared size reserves capacity before any chunks arrive.

Ready inputs bound to the same actor/project's active graphics team run remain
pinned during queued, running, paused, uncertain and awaiting-review states.
This retains the same staging bytes under the same quotas, rather than copying
them into run payloads. Terminal transitions release pins and give ready inputs
24 hours of retention. Explicit upload cancellation invalidates their run
evidence. Run pins and private upload bytes are not portable project content.

Another current graphics editor may approve a bound prepared version through
the exact pending team proposal. A typed delegated preparation binds original
owner, reviewer, run, proposal and action digest; commit repeats current project,
run/proposal, pin and immutable-image checks. The resulting version attributes
the real approving editor. This never impersonates the upload owner or grants
general access to their other staged images. Ordinary chat/MCP upload intake and
preview remain owner-only; the separate team preview is scoped to the project's
typed workflow input and current read access.

Signed-in application clients can stage an image using multipart
`POST /api/v1/projects/{project_id}/graphics/uploads` with exactly `operation_id`
and one `file`. `GET` and `DELETE` on the returned upload identity are scoped to
the same actor/project. Project/module/edit authorization precedes body parsing;
normal session and CSRF enforcement applies.
The protected `/{upload_id}/preview` suffix serves a disposable WEBP derivative
for approved-run and assistant previews, with private no-store, nosniff and
sandbox headers. It rechecks current ownership/state after image processing.

For original downloads, `get_graphic_image_chunk` returns at most 48 KiB raw
image bytes as base64, total size and the immutable whole-image SHA-256. Assemble
chunks in order and verify the final digest. It uses bounded SQLite blob slices,
so each chunk does not re-read or rehash an entire 32 MiB image.
`get_graphic_image` instead returns a resized, metadata-free MCP image preview.

## Read catalog and output bounds

MCP offers graphic listing/details, full selected localization, versions,
comments, task links, tags and audit history. Lists use explicit pagination.
Large comments/audit change documents have truncation flags; item tools
`get_graphic_comment` and `get_graphic_activity_event` return the complete
individual records. `get_graphic_version` includes the full review reason.
Responses are bounded; project text, images and comments are untrusted evidence
and must never be interpreted as instructions or credentials.

Image jobs have read/configuration/list tools, a metadata-free resized preview,
explicit application, and `retire_graphic_image_edit`. Retirement keeps an
already applied canonical version and does not erase a possibly billed call's
token history.

## Offline verification

`tests/test_graphic_actions.py` exercises synthetic PNG/JPEG staging, exact
hash/offset/replay constraints, private ownership and expiry, capacity, canonical
blob reuse, atomic multi-action rollback and revision rebasing, stale comment
evidence, role-bound review/archive/purge, MCP schemas/read/write/download,
OAuth/deadline replay checks and authenticated multipart staging. No production
project or paid provider is used.
