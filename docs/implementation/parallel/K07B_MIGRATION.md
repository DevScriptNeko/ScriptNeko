# K07 b-C — document/dialogue/history identity migration

Historical implementation record. Version numbers, test totals, branch/worktree
state and integration tasks below describe the October 2026 migration batch,
not the current schema or current release acceptance. The append-only migration
and its preservation checks remain in the repository.

02.10.2026; worktree `k06d-queue/translator`, branch `codex/k07b-migration`,
base `a2e4df7`. Synthetic temporary SQLite databases only.

Append-only V27 `canonical-document-dialogue-and-history` uses the migration
runner's isolated FK-safe rebuild transaction. V1–V26 apply functions remain
frozen. The runner disables FK enforcement before BEGIN IMMEDIATE, then checks
all FKs before committing. Each parent replacement follows create new, copy,
drop old, rename new. Incoming editor_history/attachments references continue
to point at translator_editor_entries; no old-parent rename or cascading child
delete occurs.

Entries retain all thirteen non-location values including ID, revision, nulls,
timestamps and editor provenance. `document_id NOT NULL REFERENCES documents`
replaces project_folder/file_key, with UNIQUE(document_id,unit_id). The exact
existing projects.folder + documents.file_key catalog map is the only mapping;
retired identities remain unchanged. V27 never generates identifiers or revives
metadata. `editor_document_identity` is removed. Import writers must create the
document explicitly from an already known project.

Comments have checked variants: editor uses entry_id and null document/unit;
review uses document_id/unit_id and null entry_id. Target FKs use RESTRICT;
the user SET NULL behavior is retained. Sentinel `__editor__` is interpreted
before review path parsing. Review history replaces encoded file_key with
document_id/unit_id. Review comments/history may retain a known document with
no current unit. Orphan/malformed editor sentinels fail preflight.

`document_identity_preflight(conn)` is read-only V26 validation in the caller's
stable transaction. It checks exact frozen tables, known indices/query-clock
triggers and the old identity trigger before rebuilding. Custom/changed SQL,
unknown views/triggers and incoming FKs fail safely; arbitrary extension SQL
is never cloned. The deterministic V27 indices/query-clock triggers are created
from code. Catalog case/Unicode collisions, missing documents/users, mismatched
existing IDs and unsupported receipt envelopes block with opaque hashes only.

Historical edit receipt entries are projected from their original full SQL
snapshots to thirteen original values plus project_id/document_id/file_key.
Public receipts have neither folder nor project_folder. Event entry snapshots
retain the historical folder label under `folder`; authoritative IDs are verified
against the catalog. Current rows validate destination only and never supply
historical values/revisions. Deleted current targets can retain known historical
document receipts. Fingerprints, operation/event IDs, queue state, delivery flags,
attempts and event_deliveries remain unchanged. Only known result.entries and
payload.entry envelopes are rewritten; arbitrary recursive content is untouched.

The migration verifies hashes of copied rows and unchanged editor history,
attachments, comment_operations, event_deliveries and dialogue_query_clock.
AUTOINCREMENT high-water values survive, including empty rebuilt tables.

Initial verification (Windows 11 PowerShell):
`PYTHONUTF8=1`, `PYTHONPATH=tests;src;.`;
`.venv/Scripts/python.exe -m unittest test_document_identity_migration test_migration_rebuild`
**22 PASS, 2.910 s** (19 V27 + 3 runner). Real os._exit(27) before commit,
rollback after parent drop, restart/noop, independent V26 SQLite backup,
retired/missing current unit, children, high-water, constraints, extension
rejection, readonly repeat, original historical receipt/lost ACK replay and
pending/delivered event state preservation are covered. Ruff and diff checks:
PASS. No complete backend/UI suite run; integration/runtime event dispatch and
offline CLI backup/lease checks belong to the parent acceptance gate.

Owned files: append V27 registration in migrations.py;
document_identity_schema.py; test_document_identity_migration.py; this report.
Root coordinates existing latest-version fixtures and public projection;
parallel A/B migrate normal entries/import and discussion/query readers.

## V27 readonly report and strengthened receipt invariants

`identity_preflight(conn)` now supports V25/V26 historical offline inspection
and V27 canonical entries/comments/history. It derives entry destinations from
the document FK, checks the editor/review variants, validates canonical snapshot
fields and recognizes the historical event `folder` label. Nested plural entries
correctly retain their entry kind, so entry IDs and destinations are inspected.
The report still inventories 69 host tables and never executes a command.

V27 also validates known edit_operations/edit_outbox DDL before updating their
serialized snapshots. Custom receipt-update triggers block before writing.
Full non-payload receipt metadata and transformed snapshot hashes are verified
after writing, preserving operation fingerprints, attempts and delivery state.
Historical SQL snapshot value types are checked while retaining original nulls.

Second focused Windows verification:
`.venv/Scripts/python.exe -m unittest test_document_identity_migration test_migration_rebuild`
**32 PASS, 6.338 s** (29 V27 + 3 runner); Ruff and diff PASS. This includes
actual post-migration event delivery: only the pending receiver gets the original
historical revision/text, already delivered receivers remain silent and a second
dispatch produces no duplicate callback. Added V27 readonly repeat, historical
V25/V26 report, stale alias/ID mismatch, comment variant, attachment destination,
malformed snapshot/event, receipt-trigger and ledger checks. The existing offline
preflight test suite had one expected-version fixture failure (it called latest
but asserted V26); the root owns that fixture's explicit historical-version fix.

## Historical host-column order repair

The integrated latest-upgrade test found a valid pre-V1 installation that
already had entry_status. V1 intentionally retains that column and appends
only missing host columns, so last_edited_ip/lock_note/entry_status can appear
in six known orders before V3 revision. V27 now accepts those exact six
signatures. Original base-column order, column definitions/defaults/types,
revision placement, constraints, indices and triggers remain exact checks.
No arbitrary column-order normalizer or additional SQL is accepted.

Added a real pre-versioning database upgraded directly to latest with an
explicit untranslated status and existing translation, six readonly V26
preflight/layout upgrades preserving editor provenance, and changed
default/type/CHECK rejection with complete rollback. Focused migration/runner:
**35 PASS, 6.846 s**. The original
`test_migrations.MigrationTests.test_existing_explicit_status_is_not_backfilled_even_once`
also passes. Ruff and diff checks: PASS. V1–V26 remain unchanged.
