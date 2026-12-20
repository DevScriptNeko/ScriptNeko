# Project packages acceptance — 10 October 2026

**Historical acceptance.** Counts, live-host observations and test results below
belong to their dated checkpoints. They are not new verification of the current
application or its running installation.

Full portable ZIP import/export is available in global settings and project
settings. [Architecture/API](../development/PROJECT_PACKAGES.md),
[UI contract](../development/PROJECT_PACKAGES_UI.md).

## Actual Island roundtrip

`tools/audit_project_package_roundtrip.py` opened the live database read-only,
created a SQLite backup and verified a stable copy of the project files. All
migrations, export/import operations and publications ran in disposable
installations. No provider, VNDB, tunnel or plugin callback ran. Temporary raw
database/files were removed; portable ZIPs and a content-free report remain in
`.artifacts/island-package-audit-20261010/`.

Export → preview → import → export again produced **zero normalized mismatches**
across all **214,277 durable rows**. Comparison reverses only typed ID mappings,
portable participant references and the deliberately changed project location;
user text is not normalized or replaced.

| Island content | Preserved |
|---|---:|
| Documents / source files | 271 |
| Output files | 271 |
| Dialogues | 43,718 |
| Editor history | 87,050 |
| Review history | 43,525 |
| Translation memory | 39,414 |
| Document baselines | 271 |
| Tasks / task replies / activity | 3 / 4 / 8 |
| Dialogue comments / attachments | 1 / 1 |
| Characters / portraits / cover | 8 / 8 / 1 |
| Glossary terms, en:pl | 8 |

All source/output/attachment/image bytes matched SHA-256. The project, document
and populated primary-key identities changed. The character/context/glossary
metadata matched after typed remapping. SQL NULL translations remained NULL;
43,525 translated/nonempty rows and 193 untranslated/NULL rows were preserved.
The portable ZIP was 23,015,688 bytes. Foreign-key validation returned no issues.

The destination retained only its four synthetic accounts. Access grants, chat
members, live jobs/batches/attempts, notifications and read receipts remained
empty. Five installation plugin stores were intentionally excluded.

Island has no project chat, polls or archived AI jobs. These are tested by
synthetic populated fixtures rather than claimed as a live-project result.
The read-only database backup and stable file copy are separate snapshots of the
running installation; this audit does not claim a cross-process snapshot lock.
The actual export coordinator uses the shared in-process mutation boundary.

## Automated coverage

- Codec: every durable allowlisted section; complete 44,000-entry fixture;
  statuses, locks, revisions, source edits, all language pairs, NULL versus empty
  target, file order/groups, baselines, historical and detached references.
- Transfer coordinator: idempotence, complete graph publication, failed rename,
  failed commit and ambiguous committed receipt, restart replay, ownership marker
  and byte-hash protection, changed staged files, recipe collision/limits,
  upload/download quotas, discard and seven-day expiry.
- Independent audit regressions: paused output writer versus capture, late chunk
  progress, committed receipt after project deletion, recipe default/hash
  normalization, deduplicated image MIME, catalog budget and loaded-but-unrestored
  extension re-export.
- HTTP/session: administrator authorization, owner isolation, CSRF, 8 MiB chunk
  and 256 KiB JSON bounds, download/SSE, revocation during streaming, explicit
  participant maps, inert paginated AI evidence and API schema validation.
- Plugin SDK: immutable typed references, portable versioning, unsupported state
  failure, missing/disabled plugins, repeated clones, explicit retained-data
  activation and saved publication recovery without executing setup/callbacks.
- Images/ZIP: malformed pixels/MIME, decoder limits, inventory checksums,
  traversal, case collisions, duplicate JSON fields, links and symmetric limits.
- Historical participants: original attribution, nullable author accounts,
  historical assignments, statistics, poll totals and mapped-voter behavior.
- Browser: **14 passing checks** at 1440 px desktop and 390 px mobile, including
  chunk upload, progress, uncertain retries, preview/mapping, revocation, expiry,
  discard, activation and on-demand/paginated AI archive. Screenshots are
  `.artifacts/project-packages-*.png`.

Focused coordinator/security/extension checks: **31 PASS**. Codec **13 PASS**,
independent review **7 PASS**, SDK transfer **11 PASS**, historical participants
**5 PASS**, snapshot boundary **2 PASS**, HTTP/OpenAPI lifecycle **1 PASS**.
Broader historical people/task/statistics/chat regressions: **40 PASS**.
Guest transport regressions after dependency cleanup: **55 PASS**.
Node client suite: **458 PASS**. Strict TypeScript, locale/DOM theme checks and
Ruff pass. EN/PL locale coverage is 100%.

The final package-specific Python batch passed **70 tests in 82.666 seconds**
(`.artifacts/project-packages-final-python.log`). An initial broad host run found
an overly early HTTP mutation gate and was stopped because it had imported that
older implementation. The gate was removed; fresh account concurrency **36 PASS**,
project concurrency **20 PASS** and account hashing **3 PASS** confirm authorization
rechecks remain concurrent. SQLite snapshot and actual file-publication fences remain.
The final recipe suite passed **105 tests in 140.605 seconds**, including five new
capture/CAS regressions. A real unloaded format plugin was paused at state
initialization while export completed; a negative control restored the former
lock order and reproduced the deadlock. Preparation now runs outside the recipe
lock, publication checks the full record again, and catalog reload is verified
not to load plugins. Identical concurrent commands replay one receipt; changed
records, exhausted catalog limits and revoked authors cannot publish.
This report does not claim a completed final run of the entire application's suite.

## Live installation

The V3 server was restarted at `http://127.0.0.1:20134`; health reports `ready`.
Authenticated read-only requests confirmed package markup/scripts in both
settings locations and the retained-data/AI-history resources. The live database
passes foreign-key validation. Before migrations 42/43 a verified SQLite backup
was saved at:

```text
%LOCALAPPDATA%/ScriptNekoV3/data/backups/before-project-packages-20261010-200104.sqlite
```

No test import created a copy inside the user's live installation. The real
Island comparison used a separate destination and did not edit Island.

## Practical limits

Tests run on Windows 11 with Chromium desktop/mobile viewports. They do not
constitute physical-phone, power-loss, multi-process or load acceptance. Packages
are limited to 512 MiB compressed/expanded by default; larger installations need
a separately designed streaming/storage policy. ZIPs contain project text/history
and are not encrypted. Credentials and access capabilities are excluded by design.

## Native baseline acceptance, 2026-10-14

The earlier 512 MiB limit above describes the historical acceptance run. The
canonical project package format at that checkpoint was 3: every ZIP contains an explicit
native-game-assets envelope or JSON null. Old ZIP formats are rejected; existing
projects must be re-exported with the current application. The limits recorded for that stage were
16 GiB compressed/expanded ZIP, 100,000 members, 256 MiB aggregate structured
data, 32 MiB outer manifest, 128 MiB disk reserve and 64 GiB installation transfer
quota. Individual attachment/image/pixel limits are unchanged. Original native
archives and scenario files are captured and restored with bounded streams;
quota admission uses the actual inventory rather than the maximum legal ZIP.

Focused automated verification on isolated Windows fixtures passed:

- 13 native package tests: complete immutable baseline, frame/source-version
  references, missing codec restore, exact inventory, malformed lineage,
  canonical version rejection, content-addressed archive alias expansion and
  bounded streaming/disk reserve.
- 7 host bridge tests: upload/preview/apply creates a new project and native
  receipt; restored CST translations and approved localized PNGs re-encode into
  their original archives. Both publication renames, failed SQL commits and lost
  commit acknowledgements recover without duplicate projects or lost baselines.
  A modified foreign publication is retained with a conflict journal.
- 32 package HTTP/transfer/extension/OpenAPI lifecycle tests passed with actual
  inventory admission. The changed preview field is checked against OpenAPI.

The fixture archives are deliberately synthetic and exercise the host boundary.
CatSystem2 native codec validation uses the separately documented real ISLAND
archive corpus. These checks do not certify the exported assets inside the
running game; fonts, glyph support and in-game layout require that final test.

The current project-package codec declares format **4** in
`src/scriptneko/project_packages/archive.py`; the earlier format numbers and
acceptance counts above remain historical. See the current
[package contract](../development/PROJECT_PACKAGES.md) before implementing a reader.
