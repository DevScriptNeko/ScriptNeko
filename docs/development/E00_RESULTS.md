# E00 — development workbench acceptance

> **Historical checkpoint — reviewed 27 October 2026.** Dates, versions, counts and acceptance results below describe the original recorded scope. They are preserved as history and do not certify the current package, provider availability or every platform. Where an execution date was not recorded, this review date does not supply one. Use current implementation files and release-specific evidence for present behavior.

Date: 2026-09-10. Historical status: **complete**. This English summary replaces the working journal; the exact original is retained in the maintainer's 2026-10-26 documentation archive.

## Delivered scope

Prepared documentation, the source allowlist, workbench tests and managed Playwright coverage for the existing UI test. Application logic, user data and the active installation were neither changed nor restarted.

## Recorded evidence

| Check | Recorded result |
|---|---|
| Static inventory | 26 active Python files; 157 HTTP/Socket.IO decorators; 94 write candidates |
| Fresh environment | CPython 3.14.3, uv.lock; 46 dependencies including development tooling |
| Baseline Python | 89 tests PASS, 9.939 s |
| New workbench tests | 4 PASS: checkpoint/restore, integrity, private configuration, SQLite WAL fixture copy |
| Node SDK | 7 PASS |
| Chromium | 1 combined test PASS; 390/1280 px light/dark, 9 TM/overflow assertions per variant; 3 review assertions |
| Plugins/native themes | 6 manifests+setup/cleanup, 0 errors; Neko/Neko Light, 23 tokens each |
| Lint | tools/ Ruff PASS |
| Restored source | 148 SHA-256-verified files; new path containing spaces and `ż`; no projects/database/backups |
| Restored-copy tests | Fresh locked Python/pnpm dependencies; 93 Python PASS 12.367 s; 7 Node PASS; Playwright PASS 11.8 s |
| Local Git | main, 148 allowlisted entries; no remote or publication |
| Package checks | No private runtime paths; limited key/private-key patterns had no matches, not a complete secret scan |

Commands: [README](../../README.md). Private evidence: `.artifacts/e00/`, source checkpoint `.artifacts/e00/source-checkpoint.zip`, restoration `.artifacts/e00/clean source ż`. The checkpoint preceded final results-documentation edits; final source was also recorded in local Git using `ScriptNeko Development`, without changing global Git identity. Fixture processes stopped; 20135 no longer listened.

## Limits and handoff

The clean installation was a technical test on the same computer, not independent human acceptance or a separate Windows account. Lockfiles supplied dependencies; backup libraries were not imported. UI coverage tested TM/layout, not all F01–F42 features; fixture HTTP 404 responses did not establish endpoint coverage. Injected plugin/TM failures were expected. Windows was checked locally; added Windows/Linux CI was not executed remotely. No private-database backup/restore was performed; the SQLite WAL test was synthetic. The allowlist neither scans arbitrary secrets nor establishes licensing rights. E10 retained installer/separate-account/production-backup acceptance. Next: E01.1 access matrix and negative tests; factory/data rebuilding remained E02/E03.
