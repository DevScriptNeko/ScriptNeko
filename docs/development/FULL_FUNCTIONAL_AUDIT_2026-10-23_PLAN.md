# Full functional audit — 23 October 2026

> **Historical checkpoint — reviewed 27 October 2026.** Dates, versions, counts and acceptance results below describe the original recorded scope. They are preserved as history and do not certify the current package, provider availability or every platform. Where an execution date was not recorded, this review date does not supply one. Use current implementation files and release-specific evidence for present behavior.

Status: execution in progress; see `FULL_FUNCTIONAL_AUDIT_2026-10-23_RESULTS.md`. This plan was written before execution.

## Goal and evidence

Recheck the current ScriptNeko source on real Windows and Linux runtimes. Record individual test identities, outcomes, skips, logs, environment versions and source fingerprints. A passing automated suite is evidence for its assertions, not proof that every possible input or deployment works.

Evidence directory: `.artifacts/full-functional-audit-20261023/`. Test fixtures, accounts, files and processes must be disposable. Do not read production secrets, mutate existing projects or installed games, call paid AI, publish a tunnel, or send messages outside fixtures.

## Execution order

1. Inventory application modules, HTTP/realtime surfaces, Python/Node tests, browser configurations, tools and documented workflows. Check runtime prerequisites, disk space and test isolation.
2. Run the complete Python regression suite independently on Windows and Linux. Save per-case outcomes and exact reasons for skipped or failed tests. Continue past failures; isolate hung modules with bounded subprocesses.
3. Run all Node unit tests and type boundaries on both systems. Reconcile tests present on disk against package scripts so omissions are explicit.
4. Run browser workflows on Windows Chromium and Linux Chromium, Firefox and WebKit. Run the complete default suite and additional configurations needed to cover files absent from it. Use synthetic preview servers and never reuse an existing app server. Record browser-specific gaps.
5. Run plugin, theme, localization, documentation, architecture, HTTP-surface and vendor integrity checks. Exercise malformed data and permission boundaries through existing security regressions.
6. Exercise source distribution verification, clean installation, startup, shutdown, restart, backup, upgrade and recovery on both systems. Check local versus team profiles and paths containing spaces and non-ASCII characters. Linux does not claim support for Windows-only device dialogs or transparent native windows.
7. Investigate every reproducible failure. Separate product defects, obsolete fixtures, unsupported operations and missing environment prerequisites. Make focused fixes, rerun affected tests and related regressions, and bind final evidence to the resulting source.
8. Reconcile the coverage matrix with actual receipts. Publish an English results report containing unresolved issues, exact skip reasons, untested integrations and reproducible commands. Do not label external integrations verified merely because their mock tests pass.

## Functional coverage matrix

Each row requires applicable normal, validation/error, persistence and authorization cases. This is the original pre-execution matrix; final Windows/Linux outcomes will be filled only after actual browser reconciliation. The current private `functional-evidence-index-20261024T060421473160Z.json` maps 459 Python, 87 Node and 176 browser files to these areas and their captured receipts. It is a filename navigation index, not line/branch coverage or evidence that pending browser/manual acceptance passed. Earlier index snapshots remain intact.

| Area | Required checks | Windows | Linux |
|---|---|---|---|
| Installation and paths | locked dependencies, launchers, Unicode paths, resources, data directory, package integrity | pending | pending |
| Lifecycle | local/team profiles, startup, readiness, shutdown, restart, worker cleanup | pending | pending |
| Accounts and sessions | login/logout, password changes, CSRF, session invalidation, lockout, admin/user/guest | pending | pending |
| Access controls | global/project/module permissions, read/write denial, guest links, sharing | pending | pending |
| Projects | create, drafts, reopen, whole-row links, filters, settings, cover, languages, deletion | pending | pending |
| Intake wizard | files/folders/ZIP, native/store discovery, cancellation, recovery, duplicate drafts | pending | pending |
| Formats | TXT/JSON variants/CSV/XLS/XLSX/ODS, mappings, encoding, invalid files, round trips | pending | pending |
| Plugin SDK/catalog | manifests, profiles/codecs, install ZIP/repository, validation, scopes, cancellation | pending | pending |
| Dialogue editor | file selection, navigation, search/filter, edit/save, statuses, batching, conflicts | pending | pending |
| Editor panels | memory, AI, comments, history, attachments, glossary, collapse, scrolling | pending | pending |
| Characters and context | avatars/gender, tooltips, relationships, story context, VNDB mocks | pending | pending |
| Tags and references | dialogue/graphics tags, browser, #/$ links, @ mentions | pending | pending |
| Tasks | list/board, filters, counters, compact layout, comments, attachments, polls, linked media | pending | pending |
| Graphics | intake, grid/list, sorting/pagination, versions, original preservation, fullscreen, shortcuts | pending | pending |
| Graphics localization | comments/tasks, edited versions, external editor boundary, AI tools | pending | pending |
| Collaboration | chat windows, pagination, unread/self messages, notifications, sound, presence | pending | pending |
| Notes | persistence, permissions, drawer spacing, resize/collapse, visual layout | pending | pending |
| Translation and jobs | prompts/presets, providers, queue, logs/progress, stop/retry, budgets | pending | pending |
| AI team and assistant | role/model selection, project scope, tool writes, decisions, permissions, quotas | pending | pending |
| MCP | configuration, OAuth, metadata, transport, reads/writes, cancellation, access boundaries | pending | pending |
| Luna and overlay | configuration/install state, local-device authority, launch settings, native theme, browser overlay | pending | pending/server scope |
| Statistics | counts, stages, team activity, dates, compact presentation | pending | pending |
| Export/apply/patcher | exact formats, backups, repeated apply, cancel, graphics selection, custom extras, restore | pending | pending/Windows EXE scope |
| Appearance and localization | dark/light, custom art/colors, import/export, sidebar state, locales | pending | pending |
| Diagnostics and operations | sanitized support bundle, health checks, backup/restore, upgrade/recovery | pending | pending |
| Security regressions | SQL payloads, XSS, hostile uploads/archives/paths, SSRF, realtime, plugin boundaries | pending | pending |

## External and manual acceptance boundaries

- Real provider billing, image editing services, third-party account access and Internet tunnels require separate opt-in acceptance with credentials. Exercise mocks and request boundaries now; report live integration as unverified.
- Windows-native overlay drag smoothness, arbitrary Photoshop installations and real game execution cannot be proven by headless browser tests. Run available synthetic native checks and report the remaining manual checks.
- Game compatibility is per explicitly qualified recipe/build. Synthetic codec regression success does not qualify every game or protected archive.
- Never turn a skipped platform test into a passing feature, or change assertions solely to obtain green output.

## Deliverables

An inventory, machine-readable receipts and logs, a defect ledger, focused fixes where justified, and `FULL_FUNCTIONAL_AUDIT_2026-10-23_RESULTS.md` with test counts, platform/browser scope and remaining work.
