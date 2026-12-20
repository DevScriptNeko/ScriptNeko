# Project graphics localization

Implemented host module for V3. Design and acceptance gates are in
[the implementation plan](../v3/PROJECT_GRAPHICS_IMPLEMENTATION_PLAN.md).

## Ownership and activation

The existing project feature aggregate owns `allow_graphics`, default `false`.
Only an administrator enables it in **Project settings → General → Graphics**. Disabling it retains all assets,
versions, reviews, comments, tags and links and denies graphics API/AI access.
Project packages retain the data even when the feature is disabled.

Graphics access requires an active signed-in administrator or project member.
Dialogue guest passwords and editor capability links never grant graphics access.
Members can read/comment and create ordinary linked tasks. `graphics_editor`
permits imports, localized uploads, text/metadata/tag updates, assignment and
submission for review. `graphics_reviewer` permits approval/rejection. These
roles do not grant dialogue writing or paid AI chat access. An administrator
can perform all graphics actions.

V55 records unranked existing V54 members' previous implicit translation
permission as an explicit `translator` role once. Subsequent dialogue and file
pipeline writes require a real text role, including receipt replay. Membership
alone permits reading; assigning only graphics ranks does not permit text edits.

## Aggregate and persistence decision

`ProjectGraphics` is the canonical service. `GraphicsWork` binds its repositories
to one caller-owned SQLite transaction. HTTP and UI do not select server paths
or execute SQL. Task creation delegates to `Tasks.mutate_in_work`; task, link,
notifications and both operation receipts commit together.

Images are immutable project-scoped deduplicated BLOBs. This deliberately uses
the same transactional storage style as existing task attachments and covers.
There is no second filesystem publication journal or directory scan. The image
adapter and repository are separate boundaries; storage can evolve without
changing asset/version identities or the HTTP contract.

The V55 tables are explicitly portable:

- `project_graphics`: asset metadata, assignee, current source, archive/purge state,
  asset revision and independent tag-assignment revision.
- `project_graphic_blobs`: verified bytes, SHA-256, MIME and decoded dimensions;
  unique digest inside one project, with no cross-project existence disclosure.
- `project_graphic_versions`: immutable image evidence, source/localized kind,
  language and source version. Review state and review revision are independent.
- `project_graphic_localizations`: language-specific working text/notes, current
  draft, approved delivery and localization revision.
- `project_graphic_reviews`, `project_graphic_comments`, `project_graphic_tags`,
  `project_graphic_tag_assignments`, `task_graphic_links`,
  `project_graphic_activity`: collaboration and historical evidence.
- `project_graphic_operations`: private durable command receipts, never portable.

Composite foreign keys enforce project/asset/version/comment/task scope in the
database as well as the service. Locale-specific pointers also enforce language.
Asset/source and version/source cycles use deferred foreign keys so full package
insertion can complete atomically. Byte/evidence triggers forbid replacement of
published versions. Nullable author references can be cleared by account deletion.

An updated original appends a source version. It does not replace its predecessor.
A localized version points at the exact source against which it was prepared.
Changing the current original makes older localized work visibly stale.
Uploading another draft preserves the previously approved delivery.

Review transitions are `draft → in_review → approved|changes_requested`, with
resubmission from `changes_requested`. A reviewer can request changes to an
approved version, which removes that delivery pointer. Approving an old-source
localization as current is rejected. Comments can target an asset or one version.
Changing working text never edits image pixels or approves an uploaded file.

An asset's persisted work status is exactly `not_started`, `todo`, `in_progress`,
`in_review` or `approved`. Imports start as `not_started`; `todo` is a distinct
choice. Rejection sets the work flag to `todo` while the version's review state
retains `changes_requested` and its reason. Replacing an original sets existing
image localizations to `todo` in the same transaction. `stale` is an independent
diagnostic, including the `status=stale` gallery facet, never a sixth work state.
Editors can mark stale work `not_started`, `todo` or `in_progress`; a localization
of the current original is required before submission or approval.

The single localization PATCH handles work status as well as text and notes.
A status command requires `operation_id`, `status`, `expected_revision` for the
localization, `expected_graphic_revision`, `expected_source_version_id`,
`expected_version_id` and `expected_review_revision`. The latter two are both
null when no current localized image exists. Localization DTOs expose the
`current_review_state` and `current_review_revision` for these guards. Approval requires review rights;
combining approval with text/notes additionally requires editing rights. A
reviewer can approve a draft in one atomic command, recording both submission
and approval decisions. No intermediate review state is published on failure.

Work flags and delivery evidence remain separate: starting more work or marking
an approved image for another check does not erase its earlier approval or
approved delivery pointer. An explicit rejection revokes that delivery. Choosing
approval selects the verified current localized version, while delivery exports
continue to validate the approved image and its source identity independently of
the work flag. Historical version reviews and original image bytes are retained.

The work flag always addresses the current localization, independently of the
selected historical preview version. Missing images, old originals and text-only
localizations cannot manufacture image approval.

## Commands, concurrency and effects

Every mutation has one UUID32 `operation_id`. Receipts bind actor, project,
resource, action and exact normalized command/byte digest. Identical retry returns
the original result; changed content under the same operation conflicts. Current
permissions and activation are rechecked before receipt replay.

Asset metadata uses `expected_revision`; localization, review, tags and comments
have their own revision clocks. Localization commands can additionally require
`expected_source_version_id` and `expected_graphic_revision` to protect AI proposals
against a changed source/context. No-op metadata/text/tag/archive commands retain
their receipt without rewriting authorship or generating false history.

Decode/render work occurs outside the SQLite writer transaction. Byte insertion,
quota, version metadata, activity and receipt commit together. Uploads sharing
one operation cannot duplicate versions. Concurrent distinct uploads cannot
overbook the shared capacity. Events and mention notifications publish only
through `after_commit`; rollback publishes nothing. Realtime is an invalidation
hint, while the canonical API and stored receipt remain authoritative.

Archive retains accessible history. Explicit administrative purge requires an
archived asset, expected revision and `confirm:true`. It clears image references,
removes only unreferenced blobs and preserves version metadata/comments/task
context. A shared blob belonging to another asset remains intact. Purged byte
downloads return `410`; the asset cannot be restored as though bytes still exist.

## Image and storage policy

Only `.png`, `.jpg` and `.jpeg` uploads with matching verified format are accepted.
Maximum original: 32 MiB, 8192 pixels per edge and 16 million pixels. APNG,
GIF, WebP, SVG, malformed/truncated images and mismatched signatures are rejected.
Imports do not fetch arbitrary URLs or derive storage paths from filenames.

Original bytes, including original metadata, are preserved for deliberate
downloads. Inline previews are decoded images with orientation applied and
EXIF/GPS removed. The shared `ImageDerivatives` cache produces `graphic-thumbnail`
(320 px) and `graphic-preview` (1600 px), without upscaling. Only these profiles
accept up to 32 MiB; existing avatar/cover/attachment input limits remain unchanged.
Cache removal/corruption never changes an original.

Retained graphic versions consume the shared 512 MiB/5000-file project media
quota, even when byte deduplication saves physical space. Each asset has at most
100 retained versions and 100 language-localization records. Actual project graphics blobs have a 4 GiB installation
ceiling. Archived content still occupies quota; explicit byte purge releases it.
Project transfer validates the same inventory policy before publication.

Binary responses require current authorization, use verified MIME, `nosniff`,
`no-store` and safe content disposition. Image reads reauthorize after rendering.
Text is Unicode with finite limits, literal parameterized search and explicit
sort/filter allowlists. Server rendering does not execute user HTML. JSON and
multipart commands reject duplicate/unknown fields and bounded oversized bodies.

## HTTP and DTOs

The complete contract is
[project-graphics.openapi.json](../../schemas/project-graphics.openapi.json).
All endpoints are under `/api/v1/projects/{project_id}/graphics` and use canonical
UUIDs, browser session and CSRF for mutations. Multipart requests have one `file`.

- Collection GET/POST: server pagination/filtering and original import.
- Asset GET/PATCH: detail and conditional metadata.
- Asset neighbors GET: previous/next UUID and one-based position in the gallery's
  filtered order. It uses the same query/sort predicates as collection paging,
  including tag, assignment, locale and work status. A directly opened asset
  outside those filters has a null position and no neighbors. Navigation does
  not fetch the complete gallery or stop at the collection's page boundary.
- Versions GET/POST, version GET, thumbnail/preview/download: immutable deliveries.
- Version review POST and localization PATCH: independent review/text commands.
- Comments GET/POST/PATCH, tags GET/POST and asset tags PATCH.
- Tasks GET/POST: `TaskLink.id` is a graphics-link UUID;
  `TaskLink.task_id` is the existing integer task identity.
- Activity GET, archive POST, explicit purge POST.
- Delivery export POST: a bounded private ZIP, described below.

Collection and neighbor queries accept the same `sort` enum: `updated` (default),
`newest`, `oldest`, `name`, `size_asc`, `size_desc`. Size sorting uses the exact
original file byte size of each asset's **current source version**; localized
versions, historical sources and thumbnail sizes do not affect it. Equal sizes
use ascending asset ID as a stable tie-break; assets without a source sort last.
The order applies to the complete filtered project result before pagination,
and neighbor navigation crosses page boundaries using that same order.

Missing localization reads are `null`, with the selected locale returned in the
detail envelope. Clients can show a virtual empty revision-0 form; GET does not
create rows. List/detail responses include explicit capabilities. Children are
paginated. Task links and asset/version IDs always belong to the same project.

The detail workspace has a large image preview and horizontal version thumbnails,
with Translation, Compare, Comments and Details on the right. Inline edited uploads
use the project's target language and stay drafts until the normal review workflow
accepts them. Original imports omit a language override, so the server selects the
current project's source language. Fullscreen previews reuse the shared image
viewport (zoom, pan, touch and keyboard); they dispose their interaction owner on
close/suspension. A click opens the viewer; a drag only pans the image.

Gallery pagination uses numbered pages with a bounded window, first/last page
access and noninteractive ellipses. Page jumps retain all filters and sorting;
if the result shrinks, an out-of-range offset is clamped and fetched again.
The responsive window changes without issuing another collection request.

On desktop, the image stage uses the space remaining after the actual header,
version gallery, page padding and status message have been measured. A scoped
ResizeObserver schedules at most one layout update per animation frame and stops
when the module suspends. The image controls overlay the image rather than adding
rows; the upload action is a tile beside the versions. The right panel scrolls
internally when expanded content exceeds the available height. Mobile retains a
single column with normal page scrolling and touch-sized controls.

The inline upload drop area is 80 px high, with a single file-choice label and
its Upload button alongside it. Language and review state are already identified
by the selected version; they are not repeated in the upload form. Text and
localization notes are editable in Details. Review actions, including submission,
remain available in Quick actions independently of the selected resource tab.
The desktop height budget reserves the upload form's natural height, so a short
laptop viewport can reduce the comment preview without hiding file controls.
The latest-comments panel fills the remaining right-column height and scrolls
internally. It reads the last eight comments using the existing paginated API
and displays them newest first, including when there are more than 30 comments.

Previous/next navigation preserves per-asset text/comment drafts in the scoped
draft store. Unsent edited files remain in memory across asset navigation until
the page closes. In-flight or unconfirmed mutations lock
navigation until their exact receipt is resolved. History/task disclosures and
version-specific review remain available through the detail workspace.

The gallery reports localization status for the project's target language and
has no language filter. Selecting a version in another language loads that
version's localization explicitly; it does not change the project's languages.
Keyboard Left/Right belongs to the active graphics workspace, including its
fullscreen viewer. That viewer stays open across asset changes and preserves
original/selected-version mode; a successfully loaded new image resets zoom.
Escape while a read is pending never reopens the viewer. Text inputs, other
dialogs and resource-tab keyboard controls keep their own keyboard behavior.
Both detail and fullscreen views expose the same current status and numbered
buttons: `1` untranslated, `2` to do, `3` in progress, `4` for review, `5` approved.
Unmodified number keys invoke the same guarded command; repeats, composition,
editable fields and other open dialogs never trigger a status mutation. Approval
still requires confirmation and review permission. Ordinary shortcut buttons sit
in the side panel, outside the image's height budget. The version selector lives
in the existing version gallery header. Saved notifications use an out-of-flow
toast and dismiss after 2.2 seconds; warnings and errors remain visible until
resolved. Neither a toast appearing nor disappearing resizes either image viewer.
The gallery offers 24, 48, 96, 192, 384 or 500 assets per page; a size change resets
to page one while retaining filters and sort. Only collection pagination admits
up to 500; comments, versions and other resource reads remain bounded at 100.
Numbered pagination uses that page size, while asset navigation continues across
the full filtered scope. Each thumbnail card shows its original source file's
size, independently of the thumbnail or selected translated image's byte size.
The compact gallery toolbar keeps search, status, tag and assignee visible.
Archive, sorting, quick statuses and reset live in a nonmodal Filters popover.
Its badge counts only nondefault hidden settings (archive and sort), not the
visible fields. Escape/outside click dismiss it without clearing values; Apply,
quick status and reset dismiss after applying. Entering an asset or the AI view
also closes it. Cards show version, comment and tag counts; a nonzero open-task
count remains visible as an additional metric.
Comments and Details hide the auxiliary quick-actions/recent-comments cards and
use the full side-panel height. Translation and Comparison restore those cards.
This state follows the selected resource tab across asset navigation and realtime
data refreshes.
Details keeps its primary metadata form and save action together; path,
localization text/notes and tags are collapsed disclosures, while task/history
disclosures retain their existing commands. All fields, revisions and unsaved
drafts stay intact. Long values and expanded sections scroll inside the panel.
Navigation reads a complete selection before publishing it. The previous image
and viewport geometry remain visible while editing is locked. Failed reads leave
the previous selection intact, and realtime invalidations are coalesced until
the pending selection has finished. Browser history supersedes obsolete reads.

## Mentions and text references

Graphics, task and dialogue-comment composers share `static/text-references.js`.
Typing `@` offers current project participants; graphic comments publish mention
notifications through the existing transaction/receipt mechanism. Typing `$`
searches graphics and inserts a canonical `$` followed by the full UUID32.
Readers show a name link without changing the stored text. Escaped tokens and
plaintext code spans/fences remain literal. Existing `#` dialogue links retain
their existing behavior.

`GET /graphics/references` accepts either `ids` (up to 50 unique UUID32 values)
or `q`/`limit` (at most 50 results). Its projection is only `id`, `name` and
`archived`. Search excludes archived/purged assets; explicit lookup can resolve
archived assets and omits purged or foreign-project identities. Activation,
membership and account activity are checked before reading. Responses are
private and use `Cache-Control: no-store`. Each ordinary link activation performs
a fresh scoped lookup; unresolved references stay harmless literal text.

Project-package import remaps these tokens using the existing graphic identity
map in task bodies, task replies, graphic comments and dialogue comments only.
Unknown identities, game text and historical evidence remain unchanged. The
frontend and importer share token fixtures to keep Unicode boundaries and code
exclusions consistent. References do not create duplicate image attachments.

## Delivery ZIP versus project package

`POST /graphics/export` accepts exactly `locale`, `graphic_ids`, `mode`
(`approved|source`) and `include_originals`. Empty IDs select all active graphics.
It is a read operation requiring session/CSRF, not a command receipt.

The game delivery preserves portable logical paths and image bytes and includes
`scriptneko-graphics-manifest.json`, with selected version/source IDs, real language,
size and SHA-256. Missing/stale approvals are explicitly listed. Original fallback
is opt-in and labeled as original with its real locale; an English original is
never silently called a Polish translation. A manifest-only archive can report
that none of the requested assets have approved translations.

NFC/case-folding and path-prefix collisions, Windows reserved/traversal names and
extensions inconsistent with the chosen image MIME reject the delivery; files
are never silently renamed or overwritten. The ZIP is spooled to private temporary
storage, bounded at 600 MiB, prepared from one SQLite snapshot, then current access
and source/review evidence are checked again before it is served.

The full `<project>_scriptneko.zip` is a different format. Its explicit host
sections include all retained originals/localizations, texts, decisions, comments,
tags, assignments, task links, activity and disabled/enabled flag. Participant
attribution and typed IDs are remapped. Receipts, caches and runtime queues are
not exported. Imported images cross the same decode/dimension boundary as uploads.

## Local image editor

`LocalGraphicEditor` is a host-only adapter for explicit Windows administrator
gestures. The HTTP resources are documented in
[LocalGraphicEditor/v1](../../schemas/local-graphic-editor.openapi.json). All commands require current
administrator and graphics-edit authority, direct loopback, same-origin browser
headers and the shared session/CSRF boundary. Remote and team-profile clients
receive only `available: false`; the feature cannot launch a program on a remote
visitor's computer or on behalf of an AI/MCP call.

The native EXE picker is owned by the initiating browser window. Its selected
program is stored per account in this installation's private `image-editor`
storage, separately from game installation bindings and project export data.
Selection attests the EXE identity and digest. Every start revalidates and pins
that EXE, uses a fixed two-element argument list with `shell=False`, and inherits
only the existing safe operating-system environment allowlist. Native paths,
window handles and arbitrary arguments never enter or leave the HTTP contract.

Opening calls `ProjectGraphics.local_edit_snapshot` to capture the current
source/asset revisions, target locale and verified full original-version bytes.
The program receives a disposable PNG/JPEG copy under an opaque session ID;
immutable database images and installed game files are never opened for writing.
The external editor must save that PNG/JPEG. A PSD/XCF source document is not
silently treated as a localization image. There is no automatic file watcher,
approval or process-exit assumption: an already running image editor may accept
the file and let its launcher process exit immediately.

Import is a separate explicit command. It rejects an unchanged, malformed,
oversized or linked file; freezes the validated bytes; then delegates to the
normal `ProjectGraphics.upload_version` with the captured CAS and source/locale.
This creates an ordinary unapproved localized version with activity and shared
change notifications. A concurrent source/asset change is a conflict, never an
overwrite. Failed unchanged/invalid attempts can be corrected and imported using
a new command ID. An uncertain import must reconcile with its original ID and
frozen bytes before any replacement command is accepted.

Operation receipts are durable, account/project scoped and contain no paths.
Native open IDs never execute again after success or an uncertain crash. Import
and discard alone support explicit same-ID reconciliation; importing reuses the
canonical graphics receipt, so a crash after commit cannot create a duplicate
version. SSE sends progress changes and a 15-second comment heartbeat and checks
current authority before publishing. Disconnecting does not implicitly repeat
an operation. An explicit discard removes only known server-managed image files;
it is blocked during an unresolved import. Successful imports release their
working copies, and abandoned sessions expire after seven days. The adapter
bounds active sessions at 64 and retained operation receipts at 10,000, without
recursively deleting editor files or user directories.

`tests/test_local_graphic_editor.py` exercises real disposable graphics and fake
picker/launch ports, including immutable originals, explicit CAS imports, normal
review state, changed programs, revocation, corrected invalid saves, interrupted
commands, frozen import reconciliation and discard/expiry. The focused HTTP
module tests transport, administrator/project authority, CSRF, schema, strict
commands, remote redaction and SSE revocation. Neither test starts a real EXE.

## AI and MCP

AI metadata tools delegate to this service; enabling chat does not bypass graphics
activation or roles. Text updates use exact source/asset/localization evidence and
human confirmation in the internal chat. MCP additionally requires current OAuth
project consent and read/write scope. Visual analysis uses an explicitly selected
bounded image through a declared provider capability, never filename-based guesses
or an unauthenticated image URL. Images and comments are untrusted model data.

## Validation

`tests/test_project_graphics.py` exercises actual disposable SQLite/HTTP workflows:
original byte preservation, PNG/JPEG previews, EXIF/alpha, legacy profile limits,
authentication/CSRF/off/revocation, cross-project/asset scope, CAS/receipt retries,
concurrent quota, independent text revisions, approval/staleness, mentions/tags,
atomic task rollback, archive/purge and safe delivery ZIPs.

`tests/test_graphics_packages.py` verifies the full graph round trip, byte digests,
participant provenance, comments/reviews/tags/task links, detached deleted-task
history and rejection of malformed relations/paths/sizes. Existing image-derivative
tests remain applicable to the shared cache. Tests use synthetic data, never live
project images, credentials or paid provider calls.
