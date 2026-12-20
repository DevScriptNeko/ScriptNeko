# E02 — application factory, configuration and lifecycle

> **Historical checkpoint — reviewed 27 October 2026.** Dates, versions, counts and acceptance results below describe the original recorded scope. They are preserved as history and do not certify the current package, provider availability or every platform. Where an execution date was not recorded, this review date does not supply one. Use current implementation files and release-specific evidence for present behavior.

Date: 2026-09-11. Historical status: **complete**. Exact original retained in the maintainer's 2026-10-26 documentation archive.

## Delivered scope

`scriptneko.create_app` composes separate configuration, DB, registry, cache, Socket.IO and logs. app.py is an import-safe factory launcher. LegacyWeb owns legacy HTTP state; editor/DB/translator adapters use their owner's context. Typed settings, explicit DataPaths, CLI/environment/config precedence and controlled old-data/native-configuration migration were added. Start/close rejects work after stopping, bounds worker waits and closes owned Socket.IO/plugins/processes/handlers without resetting administrators. Full-app fixtures became import-order-independent; CI checks new src dependency rules. This did not complete E03/E04 services. Contract: [BOOTSTRAP](BOOTSTRAP.md); [ADR 0003](../adr/0003-application-composition.md).

## Recorded evidence

| Check | Result |
|---|---|
| Python full regression | 141 tests: 140 PASS, 1 skip; 63.108 s |
| Shuffled regression, seed 20260911 | 141: 140 PASS, 1 skip; 64.506 s |
| E02-specific | 12 tests: import, two applications, workers, start/close/timeout, CLI/HTTP, settings, WAL, migration rollback, import/native rules |
| Node/Chromium | 7 Node PASS; 3 Chromium PASS 12.3 s |
| Plugins/themes | 6 manifests/trusted setup+cleanup, no errors; Neko/Neko Light 23 tokens each |
| Architecture/Ruff | 34 modules, 0 violations; configured critical rules PASS |
| Inventory | 41 Python files, 160 route/event registrations, 99 write candidates |
| Restored source | 178 verified files; spaces/non-ASCII path |
| Fresh restored installation | uv sync --locked; 47 packages including editable application; 12 bootstrap tests PASS 9.984 s |

The Windows symlink-privilege test was skipped; real junction rejection passed. Linux/remote CI were not run. Import tests used a fresh process outside the source directory with writes, SQLite, processes and threads blocked and bytecode disabled. Two-instance tests exercised real SQLite/TM, configuration, presence, hook cache, registry and execution context, including after one instance closed. CLI tests used a real loopback server on a free port and --help without site-packages. Synthetic WAL migration preserved data and empty directories, left source unchanged, rejected destination merging/traversal and published no destination after copy failure.

Private evidence: e02-regression.log, e02-shuffled.log, e02-ui.log, e02-bootstrap.log. Final checkpoint e02-source-final.zip restored to a new Unicode/spaces path. Initial cleanup hit a Windows log-file lock; bounded 3-second cleanup retry was added. A fresh retry passed 12 bootstrap tests. Full regression/shuffle ran in the working environment; restored-copy acceptance did not repeat all UI.

## Limits and handoff

No active restart or private-data migration. Editable/source installs were supported; full wheel/assets, installer, signing and another account/system remained E10. Multiple processes editing one data directory were not supported; isolated applications require distinct directories. A provider ignoring shutdown produces close timeout; process isolation/durable runners remained later work. No new project schema/versioned DB migration yet; init_db was explicit and E03 owned the change. Moving state to Runtime did not itself create a host-services SDK. Next: E03.1 data model/migration plan.
