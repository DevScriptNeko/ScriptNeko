# Project wizard and source import

M03c, 24.09.2026. [Projects OpenAPI](../../schemas/projects.openapi.json) contract.
POST `/projects/create`, `/projects/init_upload`, `/projects/finalize`
and their handlers were removed without aliases. Manual project-directory creation uses
existing POST `/api/v1/projects`; wizard upload has a separate operation.

## Import lifecycle

The starting step has one field accepting a dropped folder, files or ZIP.
`project-input-drop.js` captures handles during drop, reads all
directory-entry batches and sends selection to the same owner as system
inputs. It does not read file contents while browsing directories. The root
folder name is stripped only by the existing import mechanism. ZIP selection is
detected automatically. Browsers separate system file/folder selection,
so one “Choose…” button opens separate options without choosing
an import mode. A local Windows administrator also has
Installed games from Steam/GOG/Epic in that menu, described below.
Closing the wizard cancels directory reading; late results cannot
change the next opening. Handle-read limits differ from published-source
limits so a large game folder can be recognized by a plugin.

1. The administrator generates `upload_id` as 32 lowercase hex digits
   and stores it in the draft before sending. The browser uses
   `scriptNekoApi.operationId()`.
2. POST `/api/v1/projects/imports` accepts multipart with single fields
   `name`, `folder`, `upload_id` and exactly one of two variants:
   - `file`: one ZIP;
   - `files`: repeated file parts plus `paths`: JSON text containing
     an array of relative POSIX paths in `files`-part order.
   Browser folder selection uses the same collection variant without the root
   directory name or local absolute path. Subfolders are
   preserved. Loose sources: txt/json/csv/xls/xlsx/ods/xml/xliff/sc and
   png/jpg/jpeg. Optional `import_kinds` contains JSON for a nonempty list of
   `dialogue` and/or `image` without duplicates; both kinds are selected by default.
   The new client sends them explicitly. Recognized deselected source kinds are not
   published; deselected images are not decoded. Optional `source_locale`
   and `target_locale` default to en/pl. The client immediately sends the selected pair
   so original graphics versions receive the correct language. `.xlx`
   is not a supported spreadsheet format. Native engine files use
   the separate Game Assets contract. Do not mix variants or manually set
   multipart Content-Type; the browser must add its boundary.
3. Response 201 contains `{project, files}` and project Location. `project`
   is a public representation with durable ID and draft status. `files` contains sorted
   relative source paths (xml/json/xliff/csv/xls/xlsx/ods/txt/sc), excluding project
   metadata. `graphics_count` separately counts original graphics,
   `dialogue_count` counts text sources, and `import_kinds` records the approved
   scope. Fields are also available through project GET
   without exposing private receipts/tokens. Other ordinary archive files
   are also retained on disk.
   K05b: bundled prompts, characters and glossaries are validated/imported
   into SQLite v2 aggregates before directory publication, in the project/receipt
   transaction. Invalid context rejects import; subsequent reads do not use
   old files. [Format and limitations](CONTEXT_MIGRATION.md).
   K05c: old character images are preserved with evidence in the adoption journal.
   Drafts have no speakers yet; after dialogue import, images can be explicitly assigned
   through the [migration tool](AVATAR_MIGRATION.md).
4. After recipes, prompt, glossary, characters and provider are set, the wizard
   saves configuration and only after success calls POST
   `/api/v1/projects/{id}/finalize` with `{"templates":["nazwa receptury"]}`.
   Finalization returns the public project with 200. It requires existing recipes
   and a nonempty list without duplicates. Exception: verified ordinary import
   with `dialogue_count=0` and `graphics_count>0`, and native graphics-only import,
   may finalize with `templates=[]`. This also applies to default
   both-category scope when sources contain only graphics.
   It does not reset provider, languages or other
   settings. Repeating the same list in active is safe; paused or
   another list in active yields 409. Unknown IDs yield 404 rather than creating a project.

`ProjectImports` is a service without Flask, SQL or files. It receives project UOW,
archive adapter, recipe checks and default provider. Factory injects
these dependencies. `ProjectArchives` owns limits, staging/publication; the HTTP
adapter validates transport, session/CSRF/origin and maps SQLite errors to safe 503.

## Empty or unreadable browser files

Before hashing an ordinary file/folder/ZIP selection, the wizard rejects
zero-byte files and names their relative paths. The browser can present
both genuinely empty files and unreadable local files this way
(for example, overly long Windows paths). The client cannot reliably
distinguish them. Nothing is skipped and no empty copy is sent: use a shorter
local path or a valid ZIP created from original files.

This is a browser-selection limitation, not an API-contract change: ordinary
multipart preserves received empty text sources, and a valid nonempty ZIP
may contain empty files. The API confirms received bytes, not the client's disk
state. Native game archives still require positive sizes.

## Installed games — Local transport to the native importer

HTTP contract: [Game Library OpenAPI](../../schemas/game-library.openapi.json).
`scriptneko.game_library` owns separate library adapters and bounded
metadata readers. Adding a store does not require engine-parser changes.
Recipes come only from the active Game Assets plugin registry.
A game name or EXE filename does not establish edition compatibility.

1. GET `/api/v1/local-game-library/capabilities` exposes selection only
   to an authenticated administrator over direct Windows loopback.
   Through a tunnel/reverse proxy or for a remote client, it returns `available:false`
   without installation lists. POST `/scan` reads registry/launcher metadata;
   it neither launches games nor reads their scenarios. Steam checks all
   ACF manifests, GOG registry/metadata, Epic `.item` manifests regardless
   of a possibly empty `LauncherInstalled.dat`.
2. The client receives random `installation_id`, store name, title and only the
   directory name. It cannot supply an absolute path. POST `/detections` accepts
   only that identifier. A worker searches for the complete recipe-source set,
   including game subdirectories, then hashes required files with SHA256.
   SSE `/detections/{id}/events` sends state/progress; GET recovers reads
   after stream failure. DELETE cancels work and invalidates its selections.
3. One complete hash-confirmed profile may be selected automatically.
   Several matching profiles require selection. A profile without all declared
   hashes stays explicitly unverified and requires manual decision.
   A mismatching hash never permits import. The browser retains only
   transient `selection_id`; account, profile, version, paths, file identities
   and hashes remain in a bounded private host registry with 30-minute TTL.
4. POST `/imports` accepts `selection_id` and the existing native intent:
   `operation_id`, `name`, `folder`, `source_locale`, `target_locale`,
   `import_kinds`. The host copies only declared sources through the same
   `NativeGameUploads.begin/part/seal` in 8 MiB chunks. Import, publication,
   recipes, export and error handling remain in the existing importer.
   The original installation is opened read-only.
5. Response/subsequent status use existing `/api/v1/game-assets/imports`
   with `source_transport:"library"` and always `requires_upload:false`.
   The client neither sends binary parts nor switches this operation to browser
   upload. Changing transport, scope or languages violates the contract.
   After acceptance, private source evidence is durable; status/SSE resumes
   interrupted copying after restart without a transient token. Explicit retry
   of an accepted intent after transient copy failure uses
   `failed → receiving` for the same upload owner and retains acknowledged
   parts. Reading status does not retry a terminal failure. Game/recipe changes
   reject resume. Before acceptance, reload requires
   selecting the game again, just as lost browser File handles do.

All routes recheck current administrator; commands require
session, CSRF and valid origin. Identifiers are account-bound, have
128 bits of randomness and grant no remote-client permission. Windows file handles
are anchored to local directories and opened relatively through
`NtCreateFile`; reparse/junctions, UNC, SUBST and traversal are rejected.
Identity/SHA256 are checked before/after copying, including when someone
restores size/mtime. Private paths enter neither DTOs nor errors.
Selection, hashing, file counts, sizes and queues have separate limits.

Matching first checks the complete path set, then preflights only
matching profiles. Each profile's sources are materialized once per detection;
plugin availability is not cached between requests. The first
`list_profiles()` after restart still initializes enabled plugins through their
existing lazy loaders. In a 42-profile measurement this took about 15 s cold;
this is neither game-hashing time nor a guaranteed limit. Later calls
use active plugin contexts. Separating the declarative profile catalog
from codec initialization requires a separate SDK-contract extension.

Tests: `test_game_library_discovery.py` (parsers/safe handles),
`test_game_library_intake.py` (real HTTP, sources, import/export, authorization,
restart/queue), `test_game_library_client.cjs`,
`test_game_library_native_client.cjs` and `pnpm test:wizard:library`.
The browser fixture substitutes only installation discovery with three small
test sources; import, SSE and project publication use production
adapters. Tests do not copy the user's real games.

## Retry and collisions

Repeating an identical import by the same account yields 200 and the same ID
without rewriting files. Request identity includes folder, name,
upload_id, selected scope, normalized language pair and content receipt.
Changing scope/languages on retry yields 409 even if source
bytes remain identical. ZIP binds SHA256 of exact archive bytes;
repacking identical files may change the hash and yield 409. File collections bind
SHA256 of prefix `scriptneko-project-files-v1\0` and canonical UTF-8 JSON
of sorted triples `[NFC path, byte count, file sha256]`, without unnecessary
whitespace or ASCII escaping. Multipart-part order does not change the receipt.
Any path/content change binds a new request; nobody compares only
names/sizes or client-declared hashes. `_archive_import` receipt lives in SQLite project
metadata, not public responses. It is neither a password nor access
token. Every request still requires current administrator permission.

The same folder with a different request yields 409. A disk-only directory
also blocks import except verified recovery of an owned publication
described below; nothing is appended to it. A retired project's
folder stays reserved under the existing Projects API contract.
Receipt is bound to project registration. Upload ID is not
a global operation identifier independent of folder.
Replay returns the uploaded archive's file list, not a fresh disk scan.
Files modified after import remain untouched.

A historical receipt containing only upload_id, sha256, name and actor_id has
unambiguous `dialogue` scope and zero module graphics. Reading it enables
neither the module nor image import. Only explicit retry of the same source
with `dialogue` and a matching current language pair may upgrade evidence to version 2;
the new both-category default conflicts. There is no silent graphics adoption
from old archives.

## Graphics and default project features

A newly created project record sets `allow_graphics=True`, preserving explicit
False. Existing projects and their former False fallback remain
unchanged. One-time import scope is independent of later module enablement:
dialogue alone can be imported now and graphics added later.

PNG/JPEG use existing `GraphicImages.prepare`: extension/signature agreement,
32 MiB limit, 8192 px per side and 16 MP, CRC/full-decode checks,
animated-PNG rejection and shared thumbnail cache. Validation/thumbnails
run sequentially outside the write lock. Import retains image facts/hashes,
not the whole byte package in memory. In the transaction it rereads
at most 32 MiB per image and verifies its fixed size/SHA before calling
`ProjectGraphics.import_asset_prepared_in_work`.

Project, original graphic versions, import operations and receipt are saved
in one SQLite transaction. Any image failure rolls everything back; after commit
error the same publication journal/safe retry applies.
`game_path` preserves relative paths; original bytes are not recompressed;
identical project graphics share SHA-addressed blobs. The original source
directory also retains selected images for export/recovery;
this is a separate copy from the graphics module's canonical blob. Retry reads
the closed receipt without decoding or recreating images.

The UI prevents double submit and opening another wizard during a write.
Closing the popup does not cancel the server operation; late upload success records
the ID in the same draft. After upload, name/folder/ZIP are locked. Returning
to an earlier step does not extract again. Old folder-only drafts
are not automatically assigned to projects. Explicit recovery copies only
form content into a new first-step draft, not IDs, files,
revisions or commands. A current post-import draft stores the API-returned ID.
After reload with uncertain upload, select the same ZIP again;
the browser does not retain File in localStorage. Failure does not clear the draft.
Glossary/character values enter input.value, not HTML code.

## File and error boundaries

The archive is first copied into a private temporary directory beside
projects, then fully validated/extracted into staging. Limits:
5000 entries and 512 MiB for both ZIP and extracted data. Collections
allow 5000 files, 512 MiB total and 64 MiB per file; limits are
also enforced while reading. Collections preserve exact source bytes,
execute no files and reject extensions outside the explicit list. HTTP additionally has an earlier
**64 MiB whole-multipart-request limit**, including form overhead;
an actual UI-uploaded ZIP must fit. Overflow yields 413. Traversal,
absolute paths, Windows reserved names, symlinks, encryption,
case-/Unicode-NFC-insensitive path duplicates,
ambiguous parent-directory casing and file/directory conflicts are rejected.
Paths normalize to NFC, have at most 1024 characters/32 components,
each at most 255 UTF-16 units (Windows filename limit), with neither backslashes
nor nonportable Windows characters.
Invalid ZIP yields 400; disk/SQLite failure yields 503 with a generic message.
Unicode names are no longer silently converted through secure_filename.

Current administrator is checked before multipart reading, before staging,
and again before publication. This endpoint's parser allows at most 5007
multipart parts and 4 MiB text fields; it does not raise the whole-request limit.
Extraction holds no write transaction. New-directory publication and metadata
write occur under the SQLite writer lock. Pre-commit failure rolls back
the record; since R02/F02.1, published files remain with a recovery intent.
They are not deleted after exceptions because commit outcome may be uncertain.

**This is not an atomic filesystem + SQLite transaction.** Before rename, the adapter writes
an intent to `data-dir/import-recovery/<sha256 folder.casefold()>.json`.
Version 1 binds exact folder, request receipt and staging-directory identity
(`st_dev`, `st_ino`). JSON publishes through atomic replace with file
fsync. It contains neither ZIP content, passwords nor API keys and is outside the project.
Every publication must have a prepared intent for that folder.
Journal/backup manifest reject duplicate JSON keys at every
level and NaN/Infinity. Such evidence is not adopted automatically.

Retrying the same ZIP by the same authorized account:

- Before rename: no target directory allows new staging
  and completion. Another request cannot claim the reserved folder.
- After rename, before commit: requires matching directory identity and complete
  comparison of paths, types, sizes and file SHA256 against the newly extracted
  ZIP. Binary files, metadata and empty directories are also checked. Links are
  rejected. Success registers the project (201) without overwriting files.
- After commit: an existing SQLite receipt yields 200 and the same ID even if
  files were subsequently edited. Only a matching intent is removed; cleanup failure
  does not turn committed success into failure. A later replay retries cleanup.

Recovery compares files under the write lock, serializing
two retries. This may delay other writes for large ZIPs. It does not protect against concurrent
disk mutation by an external process. Damaged/unknown intents, changed
files or replaced directories conflict without deleting data. Historical
orphaned directories without intent require manual review.

Backup/migration copy `import-recovery` as installation data. Since R02/F02.2,
a controlled copy of a stopped installation verifies source-directory identity,
both journals' agreement and complete copied contents. Only then does it write
a new directory identifier into the copy's journal without changing the source. Changed
bytes during copying abort before target publication.

Format **2** backups include `import_publications` verified
during that copy. Restore verifies archive, journal and every restored
file/directory against the manifest, then assigns new identity
only to those entries. The journal remains version 1. Evidence-write failure
removes only private operation staging; source/archive remain untouched.
Migration → backup → restore → another backup/restore preserves the evidence chain.

Manual copying and format **1** backups do not confer this permission.
Format 1 can still be restored; an unfinished published import without evidence
requires administrator review. Unknown/damaged/mismatching
intents remain without automatic adoption. Committed receipts work
normally. After restore, current ACL and comparison with the uploaded ZIP
still apply, so later file changes block recovery. Do not
rewrite journal identifiers manually. Procedure: [OPERATIONS](../OPERATIONS.md).
Old `project-import-*` staging after abrupt termination is not removed by
name scanning; it can be organized offline after review. Neither power failure
nor network filesystems are accepted. F02.3 limits/synthetic measurements
below are not production-load benchmarks.
Decision: [ADR 0050](../adr/0050-project-import-recovery.md).

M03d moves configuration writes to conditional PATCH
`/api/v1/projects/{id}/configuration`, atomically in SQLite;
[contract, conflicts and adoption](PROJECT_CONFIGURATION.md). The wizard persists
revision in its draft and requires read acknowledgement after conflict. Write order
removes premature activation of new drafts. After an uncertain finalize response, the project may already be active;
retrying configuration/finalize remains an explicit client decision.
No DB schema, SDK or DOM/theme contract changed.

## Evidence and acceptance

`test_project_file_imports.py`: collections through the same local/team endpoint,
real XLS/XLSX/ODS containers, CSV/text, unchanged bytes,
subfolders/Unicode/NFC, order-independent retry, conflicts,
rejection of traversal/aliases/unsupported extensions, authorization before
decoding, revoked permissions, file-count/size boundaries,
1001 parts exceeding Werkzeug's default limit, stream failure,
commit-error recovery and OpenAPI contract. This does not replace source-structure
validation by the selected recipe in the next step.

`test_project_graphic_intake.py`: three scopes for ZIP/collections, exact
PNG/JPEG and original languages, thumbnails, blob deduplication, rejected
signatures/CRC/truncation/APNG, no decoding of deselected images, rollback,
commit-error recovery, frozen scope/locales, image-only finalize,
new-project default flag and safe historical-receipt upgrade.

`test_project_imports.py`: real local/team SQLite/sessions/files,
replay, collisions, retirement, rollback after commit failure, disk errors, ACL,
CSRF/origin, deactivation during extraction, ZIP/recipe validation,
metadata preservation and old routes returning 404. `test_project_storage.py` checks
path/ZIP/symlink/Windows-junction boundaries in the new adapter.
`test_admin_workflows_ui.cjs`: full wizard, resume after reload, lost
response after real persistence, duplicate, configuration error and literal
values. Isolated fixtures only, without private data, models or tunnels.
Physical phones, representative user archives and power failure
remain separate acceptance.


R02/F02.1: a child exits through os._exit before rename, after rename and after
commit. Real local/team HTTP retry confirms completion,
unchanged files and one ID under concurrent requests. Cases cover
changed/added/deleted files, empty directories, directory replacement, Unicode,
binary files, intent corruption, revoked authorization and uncertain commit. A junction
inside the directory is rejected without touching external data. Backup/
migration preserve the journal; retry in a copy without new evidence refuses
adoption. Total: 46 distinct backend tests PASS and 1 SKIP (ordinary symlink
unavailable in the OS), 2 Chromium wizard tests PASS. This is not full regression.
Logs/exact selections: [PROGRESS](../implementation/PROGRESS.md).


## Larger ZIPs and limits — R02/F02.3, 01.10.2026

[profile_project_archive.py](../../tools/profile_project_archive.py) creates
only a temporary installation and synthetic ZIP. It uploads through
the real endpoint in Flask's test client, then interrupts a separate
process after second-project publication and measures retry. It uses neither server
20133 nor existing data. After every write it checks the complete file/directory
inventory; control verification is outside measured requests.

```powershell
.venv/Scripts/python.exe tools/profile_project_archive.py --output .artifacts/zip-timing
.venv/Scripts/python.exe tools/profile_project_archive.py --trace --output .artifacts/zip-profile
```

Output directory must be new. `--files`, `--file-kib` and `--profile local|team`
vary the sample within a bounded budget. A normal run writes
summary.json; `--trace` additionally writes upload/recovery profiles and peak Python
allocation tracked by tracemalloc. This is request growth, not whole-process
RSS or native-library memory. cProfile measures the main thread; worker
hashing has no full per-function breakdown. Separate wall-clock measurements cover
the entire request. Diagnostics add time, so the two series are not combined.

Sample: 1000 JSON/XML/CSV/TXT/binary files, 10 empty directories, Unicode,
1010 ZIP entries, 32768000 extracted bytes, ZIP 7351089 bytes.
One run per variant on local Windows; times depend on disk,
load and system protection. They are neither an SLA nor physical-phone results.

| Variant | New upload (s) | Recovery retry (s) | Retry preparation (s) |
|---|---:|---:|---:|
| Before fix | 3.54 | 35.06 | 30.95 |
| Extraction hashes | 3.49 | 19.65 | 15.71 |
| Extraction hashes + bounded parallel reads | 3.51 | 8.42 | 4.49 |

Before-change profile: inventory 36.38 s in a diagnostics-instrumented request;
file opening totaled 28.51 s there. The extractor now computes
SHA256 while writing decompressed bytes and retains a complete snapshot
including binary files, metadata and explicit/implicit directories. Prepare
uses this snapshot without reopening freshly extracted files.

Project-directory inventory still checks every path, links/junctions,
type, size and SHA256. Hashing uses at most four readers and
map(buffersize=8), without a whole-project futures list. Complete files are not
buffered in RAM. Exceptions close files/pool rather than treating reads as success.
Controlled migration/restore use the same function. ACL,
write atomicity, API/DB/journal/backup versions and unrelated-directory protections are unchanged.
Resilience against concurrent external filesystem mutation is still not guaranteed.

Tracemalloc before/after: upload 4185086 → 4541788 bytes, recovery
3765931 → 4122835 bytes. Instrumented times: respectively 6.94/43.69 s
before and 7.60/13.47 s after. About 0.34 MiB extra memory stores
the snapshot; this result is not a maximum-archive memory bound.

New tests exercise actual boundaries: 5000 entries (including an explicit empty
directory), 512 MiB extracted data, 512 MiB ZIP stream and 64 MiB
whole multipart in local/team; +1 yields the relevant error without project publication.
Extraction uses a compressed repetitive 512 MiB file; the ZIP-size
case uses a valid archive padded before its header. These are neither
representative projects nor maximum-RAM measurements.
5000 counts archive entries, not all implicit disk directories.

Evidence: test_project_archive_limits, test_import_inventory, test_project_storage,
test_project_imports and test_recovery. Additional checks: same file size with a different
hash, file-to-directory replacement, missing/extra empty directory, reader failure
and thread closure. Logs `.artifacts/r02-zip-*`; results: [PROGRESS](../implementation/PROGRESS.md).
