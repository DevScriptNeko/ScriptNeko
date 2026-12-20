# Portable project packages, format 4

Project packages move a complete project between ScriptNeko installations.
They are different from [game-file exports](PROJECT_EXPORTS.md): those produce
translated game files, while a package preserves editable content and its history.
The download name is `<project-name>_scriptneko.zip`.

The same interface is available in global settings and project settings under
**Project packages**. See [the UI contract](PROJECT_PACKAGES_UI.md),
[OpenAPI](../../schemas/project-packages.openapi.json) and
[TypeScript declarations](../project-packages.d.ts).

## Ownership and contents

`scriptneko.project_packages` is a deterministic codec with an explicit table and
field allowlist. It does not discover arbitrary database tables, execute uploaded
code, contact providers or know HTTP. `ProjectPackageTransfers` owns authorization,
uploads, snapshots, publication and recovery. SQLite migrations 42 and 43 own
historical participants and durable transfer receipts respectively.
Migration 44 adds post-owned task media and reactions. Current format 4 has one reader and a mandatory native-game-assets payload,
null for ordinary projects. It also requires explicit original native language
context. Format 3 is historical; its native payload cannot infer that missing
import intent from current project settings. See [explicit context migration](NATIVE_CONTEXT_MIGRATION.md). Older package formats are rejected; re-export an existing project
with the current application before importing its ZIP. No import silently loses
post ownership, reactions or native game export capability.

The mandatory package contains:

- Exact source, output and additional game-file bytes; format definitions and
  document import baselines, including hashes and stale-baseline decisions.
- Documents and dialogue order, source/target text, revisions, locks and statuses.
  SQL `NULL` and a deliberately saved empty translation remain different.
- Editor/review history, comments, attachment bytes, translation memory with its
  language pairs and usage counts, file assignments and ordered/empty groups.
- Project configuration, effective game prompt, characters, aliases, narrator
  context, portraits, cover, external provenance and all glossary language pairs.
- Tasks, author posts, replies, activity, checklist, labels, priorities, deadlines,
  post-owned attachments, reactions, polls, options and votes; detached historical
  targets remain detached. Root posts and replies retain distinct attachments and
  reactions. Image/GIF originals are preserved; previews are regenerated locally
  with the live decoder's MIME, pixel and frame limits.
- Persistent earlier dialogue content and explicitly portable plugin content.

Group conversations and AI request/response history are separate opt-in exports.
AI history is an inert archive: safe request fields, sent rows, attempts and replies
can be inspected in project settings after import. It creates no live jobs,
batches or attempts and cannot resume a paid request.

### AI review teams

Schema 50 adds four explicit project sections: `ai_team_runs`,
`ai_team_proposals`, `ai_team_attempts`, and `ai_team_task_origins`. They preserve
team configuration, proposal text and diagnostics, human decisions, provider/model
identity, exact request/response evidence, token usage and links to ordinary tasks.
These proposal workflows are project content; they are separate from the optional
history of the ordinary file-translation queue.

The destination disables the project's team configuration. Every imported run
has state `imported`; undecided proposals become `superseded`. Decided proposals
retain their historical decision, without recreating an executable acceptance
command. Import never calls a model, resumes a run, accepts a proposal, or changes
a dialogue from proposal text. Start a new review against current revisions when
you want actionable proposals in the new installation.

Leases, cancellation commands, operation receipts, task-publication intents and
acceptance operation IDs are excluded. Provider installation settings are excluded
even from frozen role plans: the package retains the provider/model/version/hash
as evidence, but never imports credentials or provider configuration. Review-team
source provenance contains only the channel and an optional client display name, never
OAuth grant/token identifiers or client metadata URLs.

Project/document/entry/character identities in structured snapshots, proposal
relations and parsed attempt results are remapped by field meaning. Exact sent and
received text is not rewritten; IDs embedded in that historical text refer to the
original exchange. Detached snapshot entry references receive reserved new IDs
without inventing live dialogue rows. Author and decision-maker labels use the
same portable participant mechanism as ordinary history.

Archives declaring source schema 44–49 explicitly adapt the absent team sections to
empty collections. Archives declaring schema 50 or later must contain all four
sections, including empty sections. Unknown sections, partial feature inventories,
cross-project relations, credentials added to role plans, invalid states and
excessive budgets fail validation; missing team data are never silently discarded.

### Graphics automation history (schema 59)

The envelope requires the `ai_team_graphic_workflow_items`
section when `source.schema_version >= 59`. Earlier source schemas explicitly
adapt the absent section to an empty collection. Graphics automation is
identified by `run.source.workflow = "graphics_localization"`; its two typed
analysis roles, settings and snapshots are validated independently of dialogue
review roles. A run can preserve up to 100 selected graphics and 300 calls.

Project `_graphics_ai` settings travel without provider installation settings.
Import disables the feature and marks every imported run `imported`. Pending,
running and waiting checkpoints become failed historical checkpoints with the
`imported` reason. No lease, private image-edit job, token reservation or derived
cache row is recreated. Existing published localized image versions and their
review state remain ordinary project content and retain their bytes.

Validated cached OCR and QA observations are preserved in the closed
`checkpoint.result.analysis_history` object. Each `detect` or `quality` entry has
exactly `result`, `evidence` and `image_reference`. The result contains complete
readable fragments, language/confidence evidence, original pixel coordinates and
coverage diagnostics. A project image reference is
`{"kind":"project_version","id":"…"}` and its ID is remapped. An unpublished
private output uses `{"kind":"external_missing","source_job_id":"…","sha256":"…"}`:
the source job ID is inert historical attribution, never a destination job
identity. Such an output is not copied into the archive as a second image upload.

Structured attempt requests use the same typed `image_reference` contract.
Raw sent system/user text and raw model replies remain exact historical evidence;
IDs inside that text are not rewritten. Selected scope IDs, checkpoint/run/asset
references, published output IDs and references inside structured snapshots are
remapped by meaning. Analysis cache keys and executable image-job pointers are
cleared. Imported observations may be displayed through the usual run-detail
interface, but cannot authorize another paid call or automatic publication.

Installation data are not portable project content. Packages exclude account
records/passwords, API keys and provider settings, sessions/devices, live access
grants, chat membership, guest-link secrets, tunnel state, notifications/read
receipts, personal browser notes, caches and runnable queues. They include author
names as historical evidence. Package content can contain private dialogue,
conversation and prompt text; it is not anonymized or encrypted.
Historical reactions retain each participant and nickname, even if several
participants are deliberately mapped to one local account. Import and read never
collapse this evidence; an explicit reaction change by that account replaces its
mapped reactions on that post.

## Archive contract

`manifest.json` identifies format/version, source project, options, inventory,
counts and SHA-256 hashes. The inventory covers every other member exactly once.

```text
manifest.json
data/project.json
data/participants.json
data/recipes.json
data/extensions.json
data/extension-contexts.json
data/<allowlisted-table>.jsonl
data/ai-history.jsonl                 # optional
assets/<sha256>.bin                   # SQL-backed images/task files
project/<relative-game-file>
attachments/<source-entry-id>/<name>  # editor attachments
```

Package-owned JSON is strict UTF-8: duplicate properties, non-finite numbers,
unknown fields and excessive nesting are rejected. Game files remain opaque
bytes, so a game's permissive JSON syntax does not become package metadata.
Missing referenced source files, attachments, format definitions or relations
fail the entire export/import; they are never silently skipped.

Import rejects absolute/traversal/reserved paths, symlinks/junctions, duplicate
members and Unicode/case-insensitive collisions relevant to Windows. It validates
all inventory sizes/checksums and relations before showing the preview. Image
assets additionally pass the same decoder/pixel/frame limits as ordinary uploads;
declared MIME must match actual bytes. ZIP extraction never runs executable code.
SHA-256 detects corruption, not the identity of the archive's author.

## New project and identity rules

Import always creates a **new private project** with a new project ID and local
storage folder. It never merges or overwrites an existing project. Documents,
entries, characters and dependent rows receive new IDs; only fields whose meaning
is a reference are remapped. User text, unit keys, external VNDB IDs and filenames
are not changed by generic search/replace.

Original contributor labels survive without accounts. Optional account mapping
must explicitly choose an existing active local account; it never matches names
automatically, creates accounts or grants access. Original labels remain available
after mapping. Historical assignees remain assigned historical contributors when
another task field is edited. Historical poll votes count without live accounts;
explicitly mapped voters may later change their own vote under normal authorization.

Formats reuse an identical existing definition. A different definition with the
same name gets a deterministic import suffix, and project references are updated.
Definitions never overwrite existing formats. An inherited global project prompt
is frozen as the effective custom project prompt, so the destination installation's
default cannot silently change translation instructions.

## Snapshot, publication and recovery

The supported runtime is one server process per data directory. A shared mutation
boundary coordinates core SQLite writers, game-file publication, recipe storage
and plugin project storage. Capture takes one SQLite transaction and detached copies
of files/definitions. Compression happens after releasing that boundary. Files
are hashed before/after capture; external unmanaged changes cause a conflict.
The lock does not cover an AI network request or the entire ZIP compression.

Recipe commands prepare and parse samples outside the recipe lock: lazy format
loading may initialize plugin storage, whose boundary precedes the recipe lock
during capture. Publication rescans the complete original record, checks the
command receipt and catalog limits again, and rechecks authorization immediately
before writing. Concurrent identical commands share one receipt; a changed record
fails with a conflict. Catalog reload constructs definitions without loading plugins.

Import validates first, stages privately, then publishes under the same short
writer boundary. New project files and immutable format files have a durable
publication journal. The core graph and completed command receipt commit together.
A rollback removes only a publication whose owner marker and complete byte hashes
still match; unexpected files are retained for investigation, never overwritten.
A committed receipt is authoritative even if the imported project is later deleted.
Startup resumes interrupted operations and reconciles pending plugin publications.

Each command uses a caller-generated 32-character hexadecimal operation ID.
Same ID/owner/intent returns the same operation. A different intent gives 409.
An uncertain apply response is retried with the same ID and choices, preventing
duplicate projects. Preview is sealed by the uploaded archive's SHA-256.

## Plugin content

SDK 2.5 `register_project_transfer` provides pure export/validate/import/remap
callbacks. See [the plugin author guide](PLUGIN_SDK.md#portable-project-content-sdk-25).
Callbacks receive immutable typed ID maps, never credentials or a database handle.
The extension envelope carries plugin ID/version and data version; each extension
has a 1 MiB JSON limit. Nonempty project storage without a portable contract fails
export explicitly rather than discarding it.

Missing/disabled/incompatible extensions remain inert in the imported project.
They survive further export/import, including composition of ID maps. The package
never installs/enables a plugin or runs its setup. After installing/enabling it,
an administrator can explicitly activate retained data. A validated publication
plan is durable; recovery publishes it without rerunning callbacks. Compare-and-set
publication refuses to overwrite different existing project state.

## HTTP lifecycle and limits

All package endpoints require a current active administrator. Operations also
belong to their initiating account. Mutations require the ordinary same-origin
session CSRF token. Authorization is repeated during worker publication and SSE;
another administrator cannot inspect someone else's transfer. Full project ZIP
access is separate from guest/member game-file download permissions.

1. POST `/api/v1/projects/{id}/packages` creates an export operation.
2. POST `/api/v1/project-packages/imports` starts a bounded ZIP upload.
3. PUT `/api/v1/project-packages/operations/{id}/parts/{position}` sends sequential
   8 MiB chunks (last chunk may be smaller); repeating identical bytes is safe.
4. POST `.../{id}/validate` seals and validates the upload; preview is read-only.
5. POST `.../{id}/apply` confirms the new name and explicit participant mapping.
6. GET `.../{id}` reads progress; GET `.../{id}/events` streams revisioned SSE.
   Idle connections receive a heartbeat at 25 seconds; the UI does not poll.
7. GET `.../{id}/content` downloads a completed ZIP using ordinary HTTP/range support.
8. DELETE `.../{id}` discards temporary files while retaining the command receipt
   and any imported project; active validation/publication cannot be discarded.

GET/POST `/api/v1/projects/{id}/packages/extensions` lists/activates retained data.
GET `/api/v1/projects/{id}/packages/ai-history?limit=25&offset=0` and
GET `.../ai-history/{position}` inspect inert imported evidence only.

Defaults: 16 GiB compressed and total expanded ZIP, 100,000 members, 1,000,000
rows, 128 MiB ZIP central directory, 32 MiB outer manifest, 256 MiB aggregate structured data, 16 MiB JSON line,
depth 64 and 128 MiB free-space reserve. Native lineage has a separate 64 MiB
maximum and native original/workspace expansion is bounded. Large native and
ordinary game files use streaming capture and staging; their bytes are never
materialized as one multi-gigabyte buffer. Existing image, pixel and attachment
limits remain unchanged: 5 MiB covers/portraits, 8 MiB task attachments, 32 MiB
PNG/JPEG graphics and 16 million image pixels. JSON HTTP commands remain bounded.
The ZIP footer and actual central-directory count are checked with bounded
buffers before Python allocates its ZIP index. Paths have one NFC/casefold
collision policy, at most 1024 UTF-8 bytes and 64 segments. Stored prefix strings
use at most 128 MiB and their count is bounded to twice the member limit. These
checks run on raw central-directory names before the ZIP parser, and on its
effective names before prefix allocation or extraction (including names decoded
from standard Unicode extra fields). Captured package paths use the same bounds.
Fixed ZIP64 end records are supported; multi-disk archives, trailing data and ZIP64
extensible end-record sectors are rejected.
Private transfer storage has a 64 GiB reservation ceiling and at most 16 pending
operations. Admission also checks actual available disk space and the complete
snapshot/upload/staging budget. Upload admission reserves twice the actual ZIP
size; after validation it reserves the ZIP plus twice its checked restored
footprint, including every database BLOB copy, native source aliases and extra
scenario baselines. Content-addressed ZIP deduplication does not hide repeated
portrait or attachment copies; graphics are charged once per stored BLOB row.
Exports
reserve the actual project/graphics/native footprint and bounded structured-data
allowance for the snapshot and ZIP. Occupied temporary
files count toward the installation quota; disk admission charges only the
remaining future bytes. A small project does not reserve the 16 GiB maximum.
RecipeStore retains its catalog/file limits.

Temporary uploads/downloads expire after seven idle days, checked on startup and
new transfer admission. Completed imports keep their completed receipt; other
expired operations expose `expired`. Thin receipts remain to prevent a late retry
from creating a second project. Explicit discard releases bytes sooner. An unresolved
publication journal is retained until recovery, not removed by expiry. Keep the
browser open during upload: the selected File belongs to that browser tab.

Errors expose stable safe codes (400 invalid, 401 session, 403 permission, 404
absent/other owner, 409 conflict, 413 limits, 503 storage), never host paths or
provider configuration. A failed operation is not a partial successful import.

## Native game assets

Every format-4 package contains `data/native-game-assets.json`. For ordinary
projects its value is JSON null. For a native project it contains one API-1
envelope: `workspace`, `publication`, `originals` and `documents`. The workspace
retains the exact declarative game profile, edition hashes, codec versions,
member/frame identities and source hashes. Original archives are content-addressed
members `native/<sha256>.bin`, copied with bounded streams and declared as
`kind: native`. Their exact referenced inventory is validated independently of
ordinary graphics/image blobs. Native CST/scenario bytes reuse checked ordinary
project members instead of a duplicate archive copy.
`ValidatedPackage.staging_bytes` counts one restored archive per source name even
when several sources share one ZIP blob; their total logical expansion remains
bounded separately. The transfer quota can reject an otherwise structurally
valid large ZIP when its full restored footprint exceeds installation resources.

Original PNGs remain in the existing portable graphics blob graph. A restored
ready workspace needs no second PNG cache: native export obtains source frames
from its original game archives. Publication graphic/source-version identities
are remapped through the ordinary import ID maps; document file keys remain
portable relative locations. Preview/apply/stage validate canonical structures,
references, hashes and version pins without loading or running native codecs.
The project can therefore be restored while its engine plugin is unavailable;
native export becomes usable once the required pinned codecs are installed.

Local `_game_assets_import` operation IDs, actor IDs, upload paths, queue receipts
and previous native export jobs never travel in the ZIP. Import allocates a new
ready native receipt owned by the importing administrator, a new workspace and
remapped publication. Its local identity is stored in the imported project's
metadata. Publication and recovery share the project transfer's ownership
journal and SQLite commit boundary. A native project without a complete baseline
is rejected during ZIP capture; it is never exported as an incomplete ordinary
project. `Preview.native_game_assets` reports profile/version, archive count and
original archive bytes, or null.

## Verification

See [acceptance evidence](../v3/PROJECT_PACKAGES_ACCEPTANCE.md). Automated fixtures
cover every allowed section, 44,000 entries, missing historical targets, two language
pairs, NULL/empty values, absent plugins, repeated commands and interrupted publication.
Separate HTTP/session and desktop/mobile tests exercise the actual public interface.
Native portability adds offline fixtures for immutable archive identity,
approved PNG re-encoding after ZIP restore, remapped graphics/source versions,
missing plugins, streamed capture/staging, both publication renames, failed and
ambiguous SQL commits, restart/replay and preservation of changed foreign files.


### Native language binding in format 4

Native workspace schema 2 stores required `native_context` with the original
canonical source/target language pair. Capture, preview, apply and staging check
this binding against project languages, without invoking codecs during restore.
The destination receipt derives its pair from the validated native workspace,
then compares it with the imported project; current metadata cannot invent a
missing historical intent. Original operation IDs are never portable.

The runtime accepts format 4 only. Earlier project ZIPs are immutable artifacts;
conversion is an explicit offline operation, not an import-time compatibility
branch. A native format-3 ZIP omitted original import intent, so its metadata
alone cannot prove a historical language binding. Reimport the original game
files when that proof is unavailable. See [migration](NATIVE_CONTEXT_MIGRATION.md).
