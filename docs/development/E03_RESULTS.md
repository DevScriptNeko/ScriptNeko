# E03 — data model, migrations and ProjectsService

> **Historical checkpoint — reviewed 27 October 2026.** Dates, versions, counts and acceptance results below describe the original recorded scope. They are preserved as history and do not certify the current package, provider availability or every platform. Where an execution date was not recorded, this review date does not supply one. Use current implementation files and release-specific evidence for present behavior.


Date: 2026-09-11. Historical status: **complete**. Exact original retained in the maintainer's 2026-10-26 documentation archive.

## Delivered scope

SQLite gained explicit connections, transactions/unit of work, repositories and V1/V2 migrations; restart no longer rewrites entry statuses. The project catalog moved from JSON to DB while preserving settings, unknown fields, permissions, guest-password hashes and historical tables. Project/document IDs are durable; game keys/filenames are unchanged. Framework-independent ProjectsService serves new APIs and legacy project creation, wizard, configuration, read/list, status and assignment routes. Roles and derived grants change in one transaction. Guest/chat/info/download updates bridge individual fields to DB, without rewriting catalog JSON or duplicate TemplateManager creation. OpenAPI describes actual DTOs/statuses/CSRF/pagination; tests match response schemas and declared routes/methods. References: [DATA_MODEL](DATA_MODEL.md), [PROJECTS](PROJECTS.md), [ADR 0004](../adr/0004-projects-and-schema-migrations.md).

| Check | Result |
|---|---|
| Full Python | 161 tests: 160 PASS, 1 skip; 68.232 s |
| New E03 | 20: 9 migration, 6 framework-free service/storage, 5 HTTP/contract |
| After dead create/upsert bridge removal | 11 service/HTTP PASS 6.593 s |
| Node/Chromium | 7 Node PASS; 3 Chromium PASS 22.5 s |
| Plugins/themes | 6 manifests+setup/cleanup, no errors; Neko/Neko Light 23 tokens each |
| Architecture/Ruff | 46 modules, 0 violations; services cannot import adapters/runtime; configured Ruff and full F on new modules/tests PASS |
| Inventory | 53 Python files, 167 routes/events, 105 write candidates |
| Source restore | 198 SHA-256-verified files, new Unicode/spaces path |
| Fresh install | uv sync --locked, 47 packages; 32 bootstrap/migration/service/HTTP PASS 22.843 s |

Synthetic migration fixtures included users, grant, entry`54.660`, lock, history and a separate old dialogue version. Repeated startup retained IDs and deliberately chosen status. Tests covered migration exception, real os._exit before commit, reopened DB integrity, retry, backup restoration, newer/gapped ledger, changed preserved JSON, uncommitted rollback/connection closure, and concurrent distinct-setting writes. An initial regression exposed a statistics test writing obsolete JSON; it was changed to a real DB-catalog setting update while retaining immediate revocation coverage.

Windows symlink privilege caused the one skip; real junction rejection passed. Linux/remote CI were not run. Browser tests used partial fixture endpoints, not private Island or complete UI acceptance. Injected plugin/TM errors were expected. Logs: e03-regression-final.log, e03-ui.log, e03-restored-tests.log. e03-source.zip restored to a new path; only 32 E02/E03 tests were repeated there, not the entire regression/UI. Final acceptance documentation followed the checkpoint trial.

## Limits and handoff

No private-data migration or active restart. First new-code startup migrates existing data; backup and trial on a copy are required. E03 did not yet unify dialogue writes or resolve DB/output differences; empty-target sync, review/AI writes and history/TM transactions remained E04. Prompts, recipes, glossary CSV, game data, output and progress remained existing files for E05/E06. Retired project aliases stayed reserved; creation returns 409. Full catalog restore/import/export, plugin host-services SDK, wheel/installer and multiple processes on one data directory were not delivered. Next: E04 atomic edits, revisions and conflicts.
