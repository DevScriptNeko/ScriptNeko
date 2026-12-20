# K07 c — migration/preflight (C)

Historical implementation record. Version numbers, test totals, branch/worktree
state and integration tasks below describe the October 2026 migration batch,
not the current schema or current release acceptance. The append-only migration
and its preservation checks remain in the repository.

Base `82b6ca0`, managed worktree `k06d-queue/translator`, branch
`codex/k07c-migration`. Synthetic databases only; no private installation,
projects, configuration, paid API, tunnel, device/game or server 20133.

V28 appends `canonical-file-resources-and-translation-memory` to the frozen
V1–V27 registry. The existing FK-safe runner performs the transaction.
Status/assignment use `document_id`; groups/TM/generations use `project_id`.
Group JSON membership becomes
`translator_editor_file_group_members(group_id,position,document_id)` with
PK(group_id,position), integer/nonnegative position CHECK, group CASCADE and
document RESTRICT. Duplicate members
retain their positions; empty and retired groups survive. Four scope triggers
reject cross-project members and parent project changes. TM generation triggers
are installed after copying: counters survive exactly, and a TM project move
invalidates both old and new projects.

Migration creates no identities and accepts only the frozen table/trigger DDL.
Unknown indexes, triggers, views and inbound FKs involving rebuilt tables block.
Exact catalog mapping includes retired documents, absent sources and documents
without entries. Values, IDs, row hashes, sequence high-water and all unaffected
tables are checked in the transaction. Both file operation receipt tables stay
byte exact, including fingerprints and historical/deleted targets.

Complete readonly preflight accepts V25–V28, records membership order/count/hash
and recognizes canonical V28 columns. Reports expose counts and opaque hashes.
V27-specific document migration tests explicitly freeze their registry at V27;
historical-to-current upgrade tests remain the integrator's responsibility.

File-group receipt IDs resolve only against file groups, including a real
collision with a chat group ID. Historical deleted workflow targets are
observations, and an old workflow file label after catalog rename is
`historical_location_changed`; neither changes stored bytes. Real nested
`result.workflow` envelopes are checked. An existing document in the wrong
project remains a blocker. Broader entry/outbox historical snapshot policy is
left for the K07 f audit; no K07 b policy was relaxed.

Legacy group revision and TM usage values keep their original unconstrained
definitions, including historical negative/text usage and nullable values.
Only the new membership position receives an integer/nonnegative constraint.
Malformed canonical position types produce blocking reports without a sort
error. Unknown table names/SQL/data are never included in report content.

C-owned migration/preflight scope completed. Early code commit `f811d83` was
delivered before runtime integration; the follow-up commit contains the final
adverse tests and preflight fixes. No A/B or root commits were imported or
staged in this branch. Worktree is clean after the follow-up commit.

Validation (scoped runs, not the full suite):

- Initial five V28 preservation/preflight scenarios: PASS, 0.977 s.
- V27 document migration and generalized parent rebuild: 35 PASS, 11.751 s,
  `.artifacts/k07c-early-document-rebuild.log`.
- Final V28 suite plus three readonly historical preflight dependencies:
  **33 PASS, 7.712 s** (30 V28 scenarios; three overlap the earlier 35),
  `.artifacts/k07c-v28-final-green.log`.
- Across those completed groups: 65 distinct Python scenarios. The V28 suite
  covers `os._exit(28)` after the groups parent DROP, rollback at copy/drop/
  member creation/trigger creation/before commit, once-only restart, independent
  before/after backups, empty/duplicate/missing-source/retired membership,
  sequences/counters, durable receipts/outbox/queue/jobs/uncertain attempts,
  FK/user delete actions, insert/update/parent movement scope guards, exact
  mapping and Unicode/case collisions, JSON/DDL/extensions and ledger blockers,
  safe readonly V27/V28 inspection and retained receipt locations/targets.
- Ruff and `git diff --check`: PASS. Intermediate test-only failures (BEGIN in
  an open fixture transaction and an incorrect expected blocker code) were
  repaired; the final green log supersedes development runs.

No full H04 suite or UI was run in this migration branch. Runtime integration,
shared fixtures, plan/progress and whole-K07 c closure belong to the integrator;
H04 remains after K07 f. All child/test processes exited; no host/server started.
No private database, project, configuration, port 20133, paid API, tunnel,
device/game or OS action was used.
