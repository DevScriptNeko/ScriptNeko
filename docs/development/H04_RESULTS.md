# H04 — complete host gate after K01–K07

> **Historical checkpoint — reviewed 27 October 2026.** Dates, versions, counts and acceptance results below describe the original recorded scope. They are preserved as history and do not certify the current package, provider availability or every platform. Where an execution date was not recorded, this review date does not supply one. Use current implementation files and release-specific evidence for present behavior.

2026-10-03: **host gate accepted**, starting commit 3c69fe9 after K07. This combines host changes; it does not accept physical devices, games or public deployment. Exact original retained in the maintainer's 2026-10-26 documentation archive.

## Environment and results

Windows 11, Python 3.14/.venv, Node 24.19, Playwright 1.63; temporary local/team apps/synthetic DBs. Full Chromium uses separate 20135/20136 fixtures, one worker and Local\ScriptNekoParallelUI lock across startup/tests/cleanup. No paid AI, public tunnel, 20133 requests/private migration/restart.

| Check | Recorded outcome |
|---|---|
| Full backend | 2094 cases: 2070 PASS, 20 SKIP, 4 stale-fixture errors; all 4 fixed and PASS in targeted reruns |
| Linux OS cases skipped on Windows | 9 PASS, 0 SKIP, 15.141 s |
| Node | 249 PASS, no failure/skip |
| Full Chromium | 551 scenarios/59 files; initial 500 PASS+51 failures; aggregate 551 distinct PASS after fixes |
| Targeted Chromium | 96/12 files: 91 PASS+5 helper errors; final 13 PASS/3 files 50.3 s covers 5+8 dependencies |
| Architecture/HTTP/Ruff | 322 modules 0 violations; 142 rules 164 operations 151v1,0 errors; Ruff PASS |
| Plugins/themes | 7 bundled+2 examples API 2/setup/cleanup valid; Neko+2 web examples DOM-valid; native Neko/Neko Light 23 tokens PASS |
| V31 release smoke | Project/offline provider/edit/export/backup/upgrade/restore/preferences PASS |
| Linux/WSL team TLS V31 | 9 criteria PASS 66.730 s; ports/data lock released |

20 initial skips=11 real Tk/Win32 cases intentionally excluded+9 Linux filesystem/TCP cases. Linux ran those 9 on identical current code. Combined backend evidence: **2083 distinct PASS+11 native SKIP**; original log/four failures remain. Native cases were subsequently accepted separately in [R02_NATIVE_RESULTS](R02_NATIVE_RESULTS.md), not by H04 itself.

## Defects and reruns

Access fixture returned old folder/file keys instead of(project_id, file_key); corrected with 11 PASS and disclosure/progress assertions, no legacy API restoration. Real bug: V29 attachment-table rebuild removed 3 query-clock triggers, so attachment changes did not invalidate pagination snapshots. New append-only V31 restores known triggers/increments clock once, preserves data/IDs, rejects unknown definitions atomically; preflight detects missing triggers. Migration 5 PASS, dialogue HTTP 22 PASS; fresh inventory 21/21 triggers across 7 dependencies/FK clean. A V30 full run stopped when V31 landed to avoid mixed parent/child source versions; it is partial, not accepted full evidence. Historical V29/V30 tests pinned to frozen migration lists, 9 PASS each. Attachment/notification fixtures moved to current IDs; catalog 20 PASS/comment identity 6 PASS including relocated notification link.

V31 full backend 2435.822 s. Remaining 4 errors: expected zero clock after repair, old cache keys in 2 retirement profiles, missing explicit notification-fixture project. Targeted 1+2+1 PASS. V10 still tests initial zero and later increase, not permanent zero after future invalidation.

UI SC/Unity previews lacked required schema_version 2; other stale fixtures used old localStorage/folder IDs, unpaginated assumptions/global synthetic inbox. Initial 500/551 run took 1.4h on servers started V30; runtime was not hot-mutated. New V31 targeted 96 covered every failure/dependency: 91 PASS, 5 helper defects (premature cache read, missing global ID, old-folder selectors). Fixed actual command-ID save waits; final 13 PASS. Full-name/per-file coverage comparison confirms 551/551 distinct PASS, not a green first full run. All old contexts/logs retained; mutex/cleanup enforced, no reused leftover servers.

Team-TLS tooling updated current templates/document IDs/public review preparation; 3 tool tests PASS. Old R01 environment lacked Pillow and failed before tests with proper cleanup. Existing minimal server environment with Python 3.14.3/Flask 3.1.3/Pillow 12.3/python-socketio5.16.4/Waitress 3.0.2/nginx 1.24 passed actual loopback TLS 9 criteria. Receipt 977 source hashes matched checkout; later only tests/docs changed.

## Closure limits

H04/E11.3 closed after fixes, distinct-case accounting and process release. Owner deferred license choice on 2026-10-03; R03 stayed a publication condition rather than blocking host tests. Public domain, physical mobile/native/game, DPI and concrete deployment environments remain separate [matrix](FUNCTIONAL_ACCEPTANCE.md) items. R04 required a separate active-installation change. No implicit publication/deployment consent. Private logs: h04-backend-v31-full, linux-os-cases, node-full, ui-full/coverage/targeted/final, query-snapshot-migration, dialogue-queries-v31, clock-inventory, individual fixture reruns, release-smoke-v31, team-TLS receipts.
