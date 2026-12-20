# Avatars — one-time K05c adoption

This describes historicalV25. SinceV36, active portraits belong to SQLite
characters;.avatars-v2 is adoption input only. Bootstrap transfers once; explicit
assign/scan fills canonical portraits after resolving ownership while respecting
existing images/tombstones. Current contract:[SPEAKER_AVATARS](SPEAKER_AVATARS.md),
[ADR0054](../adr/0054-canonical-characters-and-reviewed-enrichment.md).

V25 made avatar reads exclusive to
`projects/<folder>/postacie/.avatars-v2/<speaker_id>.image`. speaker_id is SHA-256
of exact UTF-8 name, without case/Unicode normalization. Public API/upload behavior
unchanged; old simplified-name resolver removed.

## First startup and ownership

Under installation lock, bootstrap inventories historical files directly in
postacie once: PNG/JPG/JPEG/WEBP/GIF, including uppercase extensions. Originals
are never removed/overwritten. Speaker names come from imported dialogue entries.
Automatic adoption needs exactly1 owner of an old alias and 1 file for it;
comparison includes case-insensitive/extension collisions. Bob's/Bob_s can share
an alias, requiring explicit assignment. Filenames/provider-context characters
alone never determine ownership.

Valid existing current image wins. Imported files pass upload decoder/limits:
5 MiB,8192 px sides,16million pixels, bounded frame count/aggregate pixels. Bytes/
format unchanged; PNG header alone proves no valid image. Symlinks/junctions,
unsafe paths, bad images, unknown owners/collisions are reported, not assigned randomly.

Inventory retains compact hashes, not every image in memory. Limits10,000
candidates/project,5 MiB+1 read bytes/candidate. oversized: true read_sha256 hashes
bounded prefix. Too many candidates needs pre-start review. Source change before
inventory commit aborts transaction.

## Journal and publication

V25 adds avatar_adoption(completed inventory), avatar_imports(original evidence,
project, file, owner, expected hash, state pending/blocked/published/kept/ignored),
avatar_import_events(append-only decisions/publication). Inventory/completion
commit together; only then may files publish. Each file has durable intent.

Publication writes temporary destination file, flush/fsync, then hardlinks to final
name only if absent. Existing images never replaced. Staging cleaned afterward.
Hardlink-capable filesystem required; failure leaves blocked. Administrator can
ordinary-upload then keep-current.

Crash after file publication/before state commit leaves pending. Next start
recognizes only exact expected destination hash as owned, without requiring old
source. Different file gives destination_changed and remains untouched; changed
source before copy gives source_changed. SQLite errors retain recoverability;
file errors become blocked. No all-file/SQLite atomic transaction: published files
remain and others retain durable recovery state.

After inventory completes, startup considers only saved pending, not rescanning
originals/retrying blocked. GET never migrates; deleting new image never resurrects
old alias. Crash may leave unserved .avatar-import-* files. No directory-entry
physical-power-loss guarantee. Back up DB/entire postacie directory.

## Operator tool

Stop server/external file writers; back up/test copy per [OPERATIONS](../OPERATIONS.md).
Existing DB/explicit data directory required. Bootstrap may run pending migrations;
no queue/provider/HTTP server.

```powershell
.venv\Scripts\python.exe tools\avatar_migration.py --data-dir "D:\NekoData" report
.venv\Scripts\python.exe tools\avatar_migration.py --data-dir "D:\NekoData" assign --import-id 12 --speaker-id "SPEAKER_ID"
.venv\Scripts\python.exe tools\avatar_migration.py --data-dir "D:\NekoData" keep-current --import-id 12 --speaker-id "SPEAKER_ID"
.venv\Scripts\python.exe tools\avatar_migration.py --data-dir "D:\NekoData" ignore --import-id 12
.venv\Scripts\python.exe tools\avatar_migration.py --data-dir "D:\NekoData" scan --project-id "PROJECT_ID"
```

report returns IDs, relative paths, states, reasons, hashes, no image bytes. Speaker
ID comes from GET /api/v1/projects/{project_id}/speakers; captured candidates also
remain in evidence. assign explicitly resolves blocked ownership or retries
after source/permission repair, validating current bytes/recording new hash while
retaining original evidence. It never overwrites a different current avatar.
keep-current requires/preserves valid current image; ignore closes without
copy/delete. Completed decisions do not automatically reopen; later edits use upload.

scan explicitly inventories previously unseen project files without resetting
records/decisions. After repairing unavailable directory, scan then ignore its
historical error record. Exit0 completed,2 selected import/project still blocked,
1 denied/error. report exits0 even when blocks exist.

## ZIP import and restoration

Project ZIP creation preserves images/records presence in project/receipt
transaction. Drafts have no imported speakers yet; old aliases become unknown_speaker.
After dialogue import, use assign or upload; no hidden later alias lookup. Already
canonical-ID files remain located correctly. Upload retries never reset adoption
journal or later images.

Backup/restore carries SQL intent/history, originals, published images. Restored
pending recognizes completed bytes by hash; finished migration never returns to
old aliases. Downgrade restores matching code/data. Code:[migrator](../../src/scriptneko/bootstrap/avatar_migration.py),
[schema/journal](../../src/scriptneko/adapters/persistence/avatar_adoption.py),
[tool](../../tools/avatar_migration.py). Tests:[adoption/failure/restore](../../tests/test_avatar_migration.py),
[local/team API](../../tests/test_speaker_avatars.py),[browser](../../tests/test_speaker_avatars_ui.cjs).
