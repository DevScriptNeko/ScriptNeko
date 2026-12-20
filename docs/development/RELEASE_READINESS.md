# Release readiness — historical audit accounting

Status 2026-10-04: **release acceptance incomplete**. M01–M06/full M06.6, E00–E09/E10.1–3 have evidence; E10.4 still awaited the owner's then-deferred license decision. E11.2/3/4 and K00–K07/[H04](H04_RESULTS.md) completed. E11.1 physical/environment cases remained. This historical report is neither publication permission nor a current all-platform readiness claim. Exact original retained in the maintainer's 2026-10-26 documentation archive. For current versions/distribution/licensing, use [the English manual](../en/README.md) and current release records.

## Platform evidence at this date

[R01 Windows](R01_WINDOWS_RESULTS.md): new standard Windows 11 Home x64 account, PowerShell 5.1, actual ZIP outside checkout, own managed 3.14.3, desktop+Gemini, smoke/Operations/Recovery/local-team restarts. Not a fresh OS/every Windows version. [R01 Linux](R01_LINUX_RESULTS.md): fresh Ubuntu 24.04.5 x64/WSL2, actual server ZIP/own interpreter, smoke/recovery/restarts. [TLS](R02_TEAM_TLS_RESULTS.md): separate real nginx/HTTPS team flow. Not all distributions/architectures/public deployment; remote CI not run. Windows ARM64 installer existed without execution acceptance. Native Tk/GDI/HTTP evidence does not accept visible in-game, DPI, system dictionary, phone/Safari/touch/keyboard/reader or system Document PiP.

SQLite requires local server storage; one web process owns a data directory. Multi-process shared DB, offline-installation synchronization, multi-tenant/billing SaaS are outside scope. Python/JS plugins/themes are trusted, not sandboxed. Synthetic providers do not establish paid-model behavior.

## Contracts and audit accounting

Domain host operations use v1/instance services; replaced endpoints/modules have no aliases after consumer migration. M06 removed db_mysql, LegacyWeb, scoped proxies and obsolete JS wrappers. Versions then: app 0.1.0.dev0, SQLite V31, plugin API 2/SDK 2.0, Format API 1, web API 3/DOM 1, native CSS API 1; old web API 1/2 require migration. K01 configuration schema 2/single PLUGINS settings and explicit one-time migration; K02 project templates/V21, V3 recipe store, definition 2/V22; K03 device API 2/token 2/project_id; K05 queue V23, context V24, avatars V25 one-time adoption; K06 owned drafts/commands; K07 project/document-ID relations. V31 restores attachment query-clock triggers. Historical-data imports retain proof/conflicts rather than repeated implicit reads.

Task OpenAPI 3 uses bounded task/reply pages and server read state V19. Dialogue/Review Discussion OpenAPI 2 use pages/global metadata, review around/clamp after deletion; no old full-list aliases. Dialogue read state remains browser-local. Current project/edit/queue/receipt data are SQLite; output is an artifact. Backup/upgrade/restore carries matching code+data, WAL, identity, plugins/theme/native preferences and installation exclusivity; old code cannot open newer schema. Backup is not a public distribution.

Original A01–A28 audit areas were accounted through services/repositories, canonical transactional edits, ACL/session/CSRF/proxy boundaries, bounded imports, instance isolation, outbox, recovery, format/SDK/theme contracts, frontend/native separation, locked tooling and safe diagnostics. These mechanisms do not establish every environment, unknown secret/license right or unlimited scale. Detailed contracts remain in [the author map](README.md), [compatibility](COMPATIBILITY.md) and [M06 remainder accounting](M06_REMAINDERS.md).

## Dated acceptance evidence

Workflow recovery local/team: three files×210 dialogues; crash after received response/before apply, reopen completes six batches with exactly 6 provider calls and no re-request of received data. All 630 targets/history, empty/manual text, both ZIPs, source bytes/outbox correct; 2 scenarios PASS. R01 later closed clean-account/Linux install gaps. Native current API 42 PASS; earlier 35 PASS found/fixed post-destroy timers/SSE-close race without implying visual acceptance.

Scale 2000 projects/3000 files/3 engines; historical 1000 files/500 projects, 127 distinct backend+37 dependent UI PASS. Eight-account HTTPS 180 s: 547 edits/retries; 900 s: 2375 edits/retries, 11,883 work HTTP 200; two sockets 900 s idle with CAS/reconnect/revoke. Ten-thousand jobs/batches/9900 detached/all 100 pages: 131 backend+42 UI+release smoke PASS. Provider defaults/settings: 47 Python, 3 Node, 15 UI PASS; combined disjoint history/provider scope 178/3/57, no skips, not a new full H04. Image validation: 111 dependent Windows backend, 8 attachment+9 avatar Chromium, 15 decoder/upload Linux PASS; historical images not rewritten. Original negative/partial runs remain in their reports.

## Remaining release gates at the historical cutoff

| Gate | Status/owner | Required evidence |
|---|---|---|
| R01 | Closed, Release/QA | Actual ZIP/receipts on new standard Windows 11 desktop+Gemini and fresh Ubuntu/WSL server |
| R02 | Open, product QA/maintainer | Remaining functional/device/native/phone/long-session/deployment cases with matching evidence |
| R03 | Open, owner | License and artwork/logo rights before publication; decision deferred 2026-10-03 |
| R04 | Open, deployment maintainer | Before active-installation change: backup, migration trial on a copy, restore and sharing-configuration acceptance |

Fifteen-minute synthetic trials are not hours/overnight/mixed-provider production load. Public TLS/domain/firewall need their own deployment acceptance. No private installation was migrated by this report. Do not rerun unchanged local suites merely to substitute for a missing OS/device. Completing E11.4 documentation does not close these gates.
