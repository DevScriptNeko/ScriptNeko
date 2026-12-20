# Implementation progress: historical consolidation

Historical English summary, prepared on 26 October 2026. This describes the recorded work, not the current release acceptance. The complete original is preserved in the maintainer archive `reference/documentation-history/2026-10-26/original-documentation.zip`, entry `docs/implementation/PROGRESS.md`, original-file SHA-256 `ccfc16a6f30a64ec46b3e87f5ba351a35770e3a285671639f0933f0aaab1e553`.

The original journal covers the September architecture rebuild and subsequent October interface/import refinements. Its opening status was last updated on 4 October 2026, while later entries were appended afterwards. Do not treat that opening status as today's release state. Current installation instructions are in [Operations](../OPERATIONS.md); current user workflows are in the [English manual](../en/README.md).

## Foundation milestones

| Recorded stage | Scope and historical outcome |
| --- | --- |
| E00–E09 | Reproducible development, security boundaries, application composition, migrations, conditional editing, formats/locales, durable translation jobs, public SDK, browser modules and appearance/native clients were recorded as complete. |
| M01–M06 | Consumers moved to versioned APIs and canonical identities. Replaced routes and parallel writers were removed after migration and verification. |
| K00–K06 | Plugin/recipe ownership, local-device identity, queue progress, one-time context/avatar adoption and installation/account-scoped browser journals were consolidated. |
| K07 a–K07 f | Access, roles, documents, comments, workflow, groups, translation memory, collaboration, jobs, selectors and recovery moved to canonical project/document identities. Historical receipts remained evidence, never commands to replay under new identities. |
| H04 | The integrated SQLite V31 regression gate was recorded as complete after repairing lost attachment triggers and rerunning the affected backend. |
| R01/R02 | Fresh Windows/Linux installation, team TLS, native API, scale and longer sessions received separate scoped evidence. Physical devices, games, DPI, paid providers and overnight operation were explicitly separate acceptance boundaries. |

The historical H04 record reports 2,083 distinct Python passes and 11 native skips, 249 Node passes and 551 distinct Chromium passes. Later native API 2/V31 checks report 42 passes without skips. These are historical results, not new tests performed for this documentation edit.

Scale work included 2,000 projects/3,000 files and a 10,000-job history. The recorded 900-second HTTPS run used eight clients, 2,375 edits, identical retries and two idle Socket.IO sessions. Fifteen minutes does not establish overnight reliability.

## Later recorded refinements

October entries cover layered prompts, speaker gender/avatar presentation, task voting, wizard languages, compact project/file cards, format-editor layouts, XLS/XLSX/CSV/ODS integration, manual filters, notes, linked tasks, native dictionaries and image thumbnails. Native import cancellation introduced a monotonic cancellation command, a publication boundary, persistent retry intent and cleanup limited to owned operation files. The user project and installed game were retained.

## Evidence and unresolved boundaries

Use [H04 results](../development/H04_RESULTS.md), [job identity](../development/JOB_IDENTITY.md), [job-history scale](../development/R02_JOB_HISTORY_RESULTS.md), [session results](../development/R02_SESSION_RESULTS.md), [native results](../development/R02_NATIVE_RESULTS.md) and [parallel integration](PARALLEL_WORK.md) for their respective scopes. The archive retains every original command, log reference, intermediate failure and follow-up.

The journal's deferred licensing decision was historical. Current licensing is defined by the repository's licensing documents and reviewed release materials; this summary neither reopens that decision nor grants publication clearance. No private installation was migrated by this documentation consolidation.
