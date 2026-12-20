# Applying a native translation to a selected game folder

## Design and implementation plan

Application reuses the native export pipeline. Plugins continue to receive the
host-owned streams described by Game Asset API 1; they never receive installation
paths or a new write-to-installation capability.

SDK 2.21 plans permit at most 8192 physical destinations, 16 GiB of output
and 32 MiB of plan/journal JSON. The Windows implementation uses an
operation-local read scope: it pins the admitted root once, freshly opens
and pins each relative parent chain, and checks each file's identity and
digest. It does not cache contents, hashes or directory handles between
files. The original backup, conflict and cancellation checks remain in force.

1. Read an administrator-authorized application plan from
   `GET /api/v1/projects/{project_id}/game-assets/application-plan`.
2. Resolve the explicit destination capability. A direct local Windows session
   uses the shared host installation binding described in
   [GAME_INSTALLATION.md](GAME_INSTALLATION.md); native folder and EXE selection
   update that same binding. Remote sessions use the browser's File System Access
   picker on their own machine. No endpoint accepts an arbitrary destination path.
3. Prepare a normal native export and observe its existing SSE progress. Only a
   ready, checksum-attested export for the same project and source import can be
   applied. The exported file set must exactly match the plan.
4. Validate every destination and original checksum before changing game files.
   A subsequent application must use a verified successful application record as
   its current baseline; externally changed or ambiguous files must fail closed.
5. Stream the exported bytes into operation-owned staging files, verify their
   sizes and checksums, and prepare recovery data before replacing any game
   file. The optional user backup is enabled by default and retains originals.
   Disabling retention must not remove the temporary recovery data needed for
   rollback during an incomplete operation.
6. Persist a per-file journal before each replacement. On failure, roll back
   changed files using verified recovery bytes. On interruption, reconcile the
   journal and file checksums before allowing another application. Never claim
   all-or-nothing filesystem transactions where the browser provides none.
7. Show compact progress for preparation, validation, backup, application and
   completion. Closing the menu must not cause an unobserved second application.
8. Keep an explicit Cancel button in the floating card. Cancel export workers
   through their durable command, stop filesystem work cooperatively, and finish
   rollback before reporting cancellation. Disable cancellation at final commit
   and during recovery; see [GAME_INSTALLATION.md](GAME_INSTALLATION.md#cancelling-application).

The File System Access directory picker is supported by current desktop Chromium
browsers such as Chrome and Edge. Availability and read/write permission must be
feature-detected; when unavailable, the existing verified native download remains
available. Ordinary web file/folder inputs do not provide write authority or a
reliable absolute installation path. Remote use targets the folder selected on
the browser's machine, never a folder inferred on the server.

## Read-only application plan

The plan has exactly these fields:

```json
{
  "schema_version": 1,
  "project_id": "<32 lowercase hexadecimal characters>",
  "source_import_id": "<32 lowercase hexadecimal characters>",
  "fingerprint": "<SHA-256 of the canonical plan without this field>",
  "files": [
    {
      "name": "scene.int",
      "path": "gameData/scene.int",
      "size": 1234,
      "sha256": "<original source SHA-256>"
    }
  ]
}
```

`name` is the stable native export name. `path` is relative to the folder selected
by the user. Library imports use their frozen original relative path, including
any detected subdirectory. Browser imports use their original native source name.
No absolute root, store credential, local selection token or file identity is
included. The fingerprint binds the source import and destination mapping; it
does not bind mutable translation text. Export receipts bind translated bytes.

The endpoint validates the ready native import, workspace/publication/project
binding, complete source set, checksum and size limits, portable path syntax,
Unicode/case collisions, parent/file collisions and the reserved `.scriptneko*`
application namespace. It does not open the installed source folder. Export
remains the sole source of translated bytes.

Application paths and source names must already be in Unicode NFC form. A shared
parent directory must use exactly the same letter casing in every file mapping.
These are portable application-plan preconditions: an invalid mapping returns a
`lineage` error. No filename is normalized or renamed silently. Native import and
verified downloads retain their existing behavior even when direct application
cannot offer a portable destination plan.

## Focused verification

Use disposable synthetic archive fixtures only; never apply to installed games.
Cover browser source-name mapping, nested local-library mapping, stable plan
fingerprints, changed source lineage, malformed or colliding destination paths,
reserved operation paths, admin/project authorization, forbidden query/body
input, strict published response schema and absence of private local paths.
Browser tests additionally cover permission denial, unsupported APIs, checksum
mismatch, backup retention, streamed staging, partial failure/rollback,
interrupted recovery, repeated applications and visible compact progress.

## Implemented client and recovery

For remote browser application, `static/game-application.js` owns the filesystem transaction through typed,
injected hashing, streaming download and lock ports. `editor-game-application.js`
owns the compact editor menu. Only administrators see it. Native export remains
the existing codec-driven implementation; ordinary projects without that native
source receive an explicit explanation and retain their existing downloads.

The remote user grants a directory capability through `showDirectoryPicker`, directly
from a click. No absolute path is sent to the server. The browser must provide
File System Access and Web Locks. Healthy native export progress uses SSE;
filesystem progress is reported by the actual stream and commit operations,
without a one-second polling loop. Closing the menu leaves the small progress
card visible. Nonterminal phases are capped at 99 percent.

The selected directory contains an application-owned `.scriptneko` namespace:

- `application.json`: validated pending recovery journal.
- `state-<project_id>.json`: source identity and last verified installed hashes.
- `operations/<operation_id>/originals/<index>.bin`: retained changed-file
  backups when requested; `receipt.json` records each original destination and
  checksum. Unchanged game files do not need a new backup.

All changed outputs are downloaded and checked, and rollback copies are complete
before the first game-file replacement. Disabling permanent backups still keeps
temporary recovery copies until the operation succeeds. Reapplication accepts
the last verified installed version; unrelated external changes are rejected.
An interrupted operation requires explicit recovery from the same project's
menu. The current game and other modding tools must be closed during application:
Web Locks serialize this application's tabs, not arbitrary native programs.

Each file is replaced through an exclusive writable stream and atomic close.
Multiple files are recoverable through the journal; this is not an OS-level
atomic transaction across the whole game. Completed decisions and recovery data
are reconciled by actual hashes, including errors after an atomic metadata swap.
Private cleanup failures may retain owned temporary files and are reported as
`cleanupPending`; they do not misreport a verified completed translation as
failed. A no-op does not claim to have created a backup.

Acceptance on 2026-10-19: 28 filesystem-client cases, 11 plan/authorization
cases, 2 native-export schema cases and 4 browser scenarios passed. Actual
browser OPFS handles verify streamed replacement and backup retention; menu
geometry/hit-testing covers 1366, 900 and 390 pixels in both themes. Real game
installations were never written during testing. Additional verification and
read-only live deployment receipts are in `.artifacts/game-application/`.

Browser API references: [Chrome File System Access](https://developer.chrome.com/docs/capabilities/web-apis/file-system-access),
[exclusive writable streams](https://developer.mozilla.org/en-US/docs/Web/API/FileSystemFileHandle/createWritable).

## Remembered destinations and native application

The local Windows controller is `static/native-game-application.js`, backed by
`NativeGameApplications` and `scriptneko.game_application.native`. Selection,
launching, applying and recovery share the host binding. Application requests
include its opaque `location_revision`; a stale tab cannot target a newly
selected installation. A bounded worker prepares the existing native export,
verifies its lineage and hashes, stages bytes and rollback copies, and performs
atomic per-file replacements. Progress is event driven through SSE. The ledger
commits intent before work and never repeats writes after reload or restart.

For remote application, `game-directory-store.js` structured-clones the actual
directory handle into account/project scoped IndexedDB. Restoration queries
permission without prompting. A click is required to regrant access; denied
persistence fails visibly rather than silently losing the previous selection.
The host cannot reconstruct this capability from a path, nor launch a remote EXE.

Browser and native applications share verified installed-state schema 1. Pending
journals identify their engine: native journals use schema 2 and `engine:native`.
Either engine refuses to overwrite the other's pending journal. The UI offers
explicit browser recovery when an interrupted browser operation is encountered
locally. Choosing a directory, restoring settings and reading status never apply
a translation. Native recovery remains tied to the exact selected directory's
filesystem identity.

Local application offers an unchecked **Run game** checkbox. When explicitly
selected, its durable application intent requests the remembered EXE only after
successful application. Progress includes a separate starting phase and reports
an uncertain or failed launch without misreporting the translation as failed.
The browser never issues a second launch command after observing completion.

Both local and remote application offer **Include translated graphics**, checked
by default. Unchecking it uses original graphics; the menu states this explicitly.
The option controls approved image replacements, not which original archive
files are required. Mixed and multipart archives remain complete and verified.
The selection is captured once per operation, retained across reconciliation,
and cannot change while that operation is running. Recovery follows its journal
without interpreting the current checkbox value.
