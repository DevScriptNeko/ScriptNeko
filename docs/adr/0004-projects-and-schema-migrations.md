# ADR 0004 — Project catalog, document identity and SQLite migrations

## Current reading — 2026-10-27

The transaction, contiguous migration ledger and stable project/document identity
decisions remain implemented. Version numbers and E04/E05 future work below
describe the original E03 checkpoint. The transitional catalog bridge has been
removed, as recorded by the later update. Project creation/import now has durable
publication and recovery records; use [ADR 0050](0050-project-import-recovery.md)
instead of the original empty-directory retry discussion for that behavior.

Status: accepted, E03, 11.09.2026.

## Problem

Projects were a mutable list in `projects.json`, rewritten in full while errors
were ignored. Concurrent changes could lose another user's settings. The DB
identified resources by folder/file name, and initialization repeated status
backfills at every startup. The editor and translator have different write paths.

## Decision

- SQLite owns the project catalog and durable identifiers. Project and document
  UUIDs are immutable. The folder remains a storage alias; the game's entry key
  remains text, such as `54.660`, and is never a number.
- `schema_migrations` records ordered versions and names. All missing migrations
  run in one `BEGIN IMMEDIATE` transaction, including the ledger. Do not use
  `executescript` inside that transaction because it commits implicitly. A newer
  or discontinuous ledger blocks startup. Migrations are append-only.
- V1 adopts the existing schema. It backfills status only when adding a missing
  column, preserving existing user decisions. V2 copies projects and preserves
  unknown settings, password hashes, old tables, entry identifiers, history and
  ACLs. It neither opens nor changes game files.
- After adoption, `projects.json` is neither written nor reimported. Its SHA-256
  is stored in `legacy_imports`; changing the file after adoption blocks startup
  with a discrepancy message. This prevents silently discarding changes made by
  an older application or manual script.
- Inactive catalog entries (`metadata IS NULL`) retain aliases and historical
  documents but are invisible to services. Removing registration revokes access.
  Recreating a project under an occupied historical alias produces a conflict;
  another project's history is never assigned automatically to the new project.
- `ProjectsService` receives an explicit actor identifier and unit-of-work
  factory. Current role/activity and ACLs are checked in the same transaction
  as the write. HTTP does not assign a role from a JSON field or supplied user DTO.
- Repositories do not open connections. The unit of work opens one, commits on
  explicit request and always closes it; no commit means rollback. Legacy
  `get_conn` delegates to the same connection adapter and retains its `with`
  contract: commit on success, rollback on exception and close in both cases.

## Boundaries and consequences

This stage precedes changes to editing mechanics. The DB's role as the final
editing source of truth and conflict rules are described in
[DATA_MODEL](../development/DATA_MODEL.md). The migration neither chooses a
DB/output winner nor merges historical dialogue tables. Moving every write,
revisions and conflict UI belongs to E04/E05.

`LegacyProjectCatalog` is a trusted settings bridge for the core, without user
policy; existing editor-settings routes have their own E01 access gates.
It is not a public plugin API. It reads fresh detached records and changes only
specified fields. There is no second JSON write. Wizard configuration, creation,
status and membership through old HTTP routes delegate to `ProjectsService`.

M06.3b3 update (30.09.2026): this transitional bridge was removed after writes
migrated to services. ProjectCatalog exposes only detached metadata reads for
the host. Synthetic test writes are outside the production package. Current
entry points are described in [PROJECTS](../development/PROJECTS.md) and
[PROJECT_LIST_AND_RETIREMENT](../development/PROJECT_LIST_AND_RETIREMENT.md).

Old tables still store folder/file_key. A trigger assigns document identity to
new editor entries in the same transaction. E04/E05 will replace the trigger
with a repository call from one import service. Until then, SQLite writes use
the host adapter, which registers the storage-key normalization function.

Creating a project prepares its directory before commit. A storage failure
rolls back the DB record. A process failure just before commit may leave an
empty directory that a retry can reuse. Existing files are not deleted as
compensation. Atomic archive import and export belong to E05.

This does not add an ORM, MySQL server or repositories for every table at once.
Multiple processes accessing one data directory remain unsupported. Rolling
back to E02 requires a complete pre-migration backup because E02 reads the old JSON.
