# M06 — post-migration remainder map

> **Historical checkpoint — reviewed 27 October 2026.** Dates, versions, counts and acceptance results below describe the original recorded scope. They are preserved as history and do not certify the current package, provider availability or every platform. Where an execution date was not recorded, this review date does not supply one. Use current implementation files and release-specific evidence for present behavior.


Historical status 2026-09-30: M06.1–6 complete; [final acceptance](M06_RESULTS.md). This accounts for C01–C13 after M05c across allowlisted source/tests/tools/first-party plugins/examples, excluding private data, vendors and historical translator copy. Exact original retained in the maintainer's 2026-10-26 documentation archive.

## Removed code and retained contracts

Removed msg_parser.py/msg_compat; Format API MsgFormat remains and tests preserve commands, empty targets and malformed-block rejection. Removed native_overlay.NativeOverlay import alias but retained real CLI/headless separation. Packaging/architecture checks reject obsolete imports.21 unreferenced db_mysql functions were removed without deleting tables/data; later M06.2c removed the entire facade in favor of explicit repositories/services/fixtures/FirstAdministrator. Config requires a path; implicit data_paths/path constants removed. TemplateManager/root aliases removed; ProjectRecipes receives catalog/store explicitly and one factory RecipeStore owns selection/locking.

Appearance/editor/http_security/plugin-manager scoped proxies, ContextVar/runtime.web/LegacyWeb and obsolete catalog write wrappers were removed across M06.3b. Flask request context remains only where justified; workers keep explicit app contexts rather than a replacement singleton. Current non-v1 entries are HTML navigation/login/access/health/assets/plugin/theme contracts, not arbitrary domain-write aliases. Historical C06/C10/C12 are explicit [data adoption](DATA_ADOPTION.md) with preserved evidence, not automatic deletion.

## Focused progression

Initial removal 73/73 PASS 37.561 s. M06.2a account/device credentials: 156/157 then corrected standalone-DB fixture and bootstrap 4/4; 157 unique PASS, not 161; browser 3/3,26.7 s. M06.2b membership/roles/entries: 152/152 backend 314.284 s, browser 3/3 39.2 s. M06.2c DB facade/administrator bootstrap: 76 distinct backend PASS, UI 2/2 29.6 s. M06.3a explicit paths/catalog: current-CWD writes, path validation, parallel reload, empty registry and cross-installation format isolation covered. M06.3b1 appearance 52 distinct PASS after explicit-directory fixture fix; b2 controller proxies 87 distinct PASS after cleanup fixture fix; b3 facade removal 96 distinct backend+3 UI PASS, architecture 278/0. Full gate was deliberately deferred until M06.6.

M06.4a removed competing page globals/window method replacement and duplicate file_update listeners. Translator uses fixed DOM/textContent/dataset, one event subscription, clamped progress 0–100, completed 100, running Stop/filter, error priority 0, empty hidden start button restorable by later events; unknown files refresh snapshot and missing projects clear state. Actual optional review glossary/public SDK retained rather than deleting on absent default DOM. UI 11/11 41.6 s plus 5/5 29.7 s.

M06.4b migrated inline key-bearing onclick and repeated tree bindings to literal data/single ownership; 12 distinct UI eventually PASS. Initial 6 PASS/1 Escape failure retained/fixed, not hidden. M06.4c completed C13/current HTML/SDK adapters: 9 distinct UI PASS, including independent module instances. M06.5 historical-data gates: 84 distinct focused PASS including 2 real Tk/Win32, architecture 279/0; no claim of full regression.

## Final M06.6 evidence and limits

Full host/Node/UI, new server+desktop/Gemini ZIP installations, actual Start.ps1 and paired source/data recovery completed. Windows occupied-port defect fixed; CI Node scope completed.3 initial UI timeouts were corrected by awaiting actual operations with deliberate delays; focused 4/4 PASS. Aggregate **1474 distinct Python PASS+2 Windows symlink SKIP, 95 Node PASS, 301 UI PASS**, without adding reruns twice. Details: [M06_RESULTS](M06_RESULTS.md). C01–C13 accounted; no new task to delete preserved historical data. Remaining work was R01–R04 environment/device/licensing/deployment acceptance, [RELEASE_READINESS](RELEASE_READINESS.md), not repeating closed M06.
