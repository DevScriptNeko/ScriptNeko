# Historical data adoption

Historical M06.5 adoption checkpoint: 30 September 2026. The table below
describes ownership at that stage. Later canonical character and context changes
are documented in [Project enrichment](PROJECT_ENRICHMENT.md),
[Speaker portraits](SPEAKER_AVATARS.md) and the current migration registry; do not
use old speaker-name or v2 context shapes as alternative current writers.

M06.5 acceptance2026-09-30. Removing old APIs does not delete old data. These
entry points import/recover; they are not alternative current writers and have
no automatic deletion deadline.

| Data | Current writes | Retained import |
|---|---|---|
|Progress|SQLite baseline/job/batch/receipt|K05a one-time marker migration before queue startup|
|Projects|SQLite through Projects/v1/configuration services|One-time projects.json adoption, then hash check|
|TM|Project/language/author table|V4 preserves historical tables as data copies|
|Prompt/characters/glossary|v2 SQLite metadata aggregates|K05b/V24 one-time import/author-note archive;[procedure](CONTEXT_MIGRATION.md)|
|Avatars|Canonical speaker-ID images|K05c/V25 one-time adoption/publication journal/[explicit assignment](AVATAR_MIGRATION.md)|
|Native|devices/native_overlay_<hash>.json/.drafts.json|Explicit --import-preferences after handshake/instance lock|

## C06 — progress markers

Since K05a2026-10-01, dashboard/global start/runner never read markers. V23 adds
initial translation state/completed-adoption ledger. Under installation lock,
bootstrap migrates one time before queue startup; whole batch/completion marker
share one transaction. Interruption permits retry; after success, startup does not
reread old files.

Completion evidence needs matching source/stored target, including empty target.
Uncertain markers become visible administrator conflicts, not false completion
or ignored errors. Existing durable jobs take precedence; their states, results,
attempts remain unchanged. [Contract/conflict report/recovery](QUEUE_MIGRATION.md).
Original inputs stay in backups. Character sampling also does not prioritize .done files.

## C10 — catalog and historical tables

Migrations append; do not edit frozen legacy_schema.SCHEMA. V1–V19 require no
removed modules/routes. V2 adopts projects.json/project-document identities;
SQLite takes writes, JSON remains input evidence. Bootstrap rejects silent hash
changes. Never dual-write or delete adopted JSON. Historical references do not
reactivate retired projects.

V4 transfers TM/glossary authors/usage while preserving
legacy_translation_memory_v3/legacy_glossary_v3. Old translator_dialogues/
translator_dialogue_files/history remain historical data, not second active
writers. Their presence never justifies restoring old writers. Removal needs
separate retention/migration/recovery decisions.

Upgrade on a separate copy; new defaults may be added while existing settings
remain. Rollback restores matching code/data. [Backup boundaries/commands](../OPERATIONS.md#backup-and-recovery).

## C12 — explicit native import

Identity is handshake installation/project/account, not folder. Launcher acquires
instance lock before import; open overlays reject import. Source preferences/
.drafts.json stay unchanged; entire pair validated before publication. Draft IDs
must be canonical positive decimal IDs, contents strings.

Recovered copies contain text, revision0, unverified: true. Old request/remote/
revision remain only in originals. Comparing current entry assigns current
revision/new operation ID. Missing old revision does not prevent opening.

Before publication, native_overlay_<hash>.import.json stores input hashes/prepared
content. Complete files publish via atomic hardlink without replacing destinations;
local hardlink-capable filesystem required. Two files are not one filesystem
transaction: journal blocks ordinary load/save/UI start until both publish.
Recovery protocol, not protection against every hardware failure/lock-ignoring writer.

After interruption, retry --import-preferences with unchanged sources. It validates
whole destination pair, accepts only identical already-published bytes, adds missing
file/removes journal. Changed source/output fails without merge/overwrite. Never
delete journal to bypass checks. Backup/restore includes devices/journal so
restored copy can resume; original backup stays unchanged.

Pre-M06.5 partial imports without journals are not assumed identical. Preserve
source/current files; restore a consistent earlier pair or explicitly compare/
recover text. [Client procedure](NATIVE_CLIENT.md#preferences-and-migration).

## Acceptance and maintenance

Owners: data/queue maintainers(C06/C10), desktop(C12). Tests cover marker parser,
dashboard/queue/jobs, migrations/projects, recovery, preferences/controller/launcher
and real Tk/Win32. [Commands/results/limits](../implementation/PROGRESS.md).
At M06.5, full backend/Node/UI/restored-package gate remained M06.6. Synthetic
installations only; later [M06 results](M06_RESULTS.md) record combined acceptance.
