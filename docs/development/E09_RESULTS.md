# E09 — theme and native-client acceptance

> **Historical checkpoint — reviewed 27 October 2026.** Dates, versions, counts and acceptance results below describe the original recorded scope. They are preserved as history and do not certify the current package, provider availability or every platform. Where an execution date was not recorded, this review date does not supply one. Use current implementation files and release-specific evidence for present behavior.


Date: 2026-09-21. E09.1–E09.4 complete; E10 not started. Exact original retained in the maintainer's 2026-10-26 documentation archive.

## Delivered scope

Theme API 3 retained, with dom_contract 1, versioned DOM/slot/token catalog, validator and invalid-package diagnostics/fallback; older API 1/2 and undeclared API 3 remained supported at this stage. Neko supplies presentation without host libraries/controllers. native_overlay.py became a compatibility launcher; transport/controller/renderer/preferences/Windows modules own the active path, with no duplicate old controller. Controller has no Tk/Flask/Win32 dependency; workers queue results and only the Tk thread modifies widgets/drafts.

Local Device API 1 handshake uses E01 guards and stable server/project/actor IDs. Transport rejects foreign hosts, proxies and redirects. Host supplies numeric loopback/current port; token travels only in environment. Preferences/drafts are isolated by the three identities; installation-id UUID is independent of port/secret. Old files remain; explicit preference import can recover drafts but requires comparison with current dialogue before sending, without guessing old folder ownership.

Native CSS API 1, refresh/fallback, Neko palette and final Theme options section remain. Theme changes preserve Text/undo/focus, opacity and autosave. Close persists request/draft without waiting for HTTP and cleans rendering timers/helper windows. Plum is a web/native example explicitly inheriting Neko presentation without JS duplication, with separate web/browser-overlay/native styles. Mobile→desktop and rapid modal close/reopen focus races were fixed. Browser overlay uses absolute stylesheet URLs; Plum token specificity was corrected.

## Recorded evidence

| Check | Result |
|---|---|
| Fresh snapshot/venv | Unicode/spaces path, 47 locked packages; e09-gate-install.log |
| Full restored Python | 285: 284 PASS, 1 Windows-link skip; 244.880 s, e09-gate-python.log |
| Native controller/HTTP | 11 tests, real loopback handshake, auth/version/revocation, isolation/draft recovery; e09-native.log |
| Actual Windows Tk/GDI | 7 tests: Text/undo, theme change/refresh/fallback, focus, opacity, autosave, GDI, close during blocked write; e09-windows.log |
| Fast close | 4 cases: blocked stream, draft, idempotent request preservation, conflict; also in full regression |
| Node | 20/20, e09-node.log |
| Chromium | 15/15,1.4 min, e09-ui-complete.log |
| Final example acceptance | 1/1,17.6 s, e09-ui-theme-final.log; post-animation screenshots |
| Theme contracts | Neko/Plum web; Neko/Neko Light/Plum native, all valid |
| Architecture/Ruff/plugins | 106 modules, 0 violations; Ruff and 7 bundled plugins PASS |

Chromium retained TM, two-editor conflict, import/export, Jobs, Workbench, modal and E08 coverage. A real API selected Plum on an isolated installation; 320/390/1280 px, light/dark, drawers, focus, task form, save/reload and actual standalone editor CSS/text passed. Win32 styling was stubbed in browser tests; Tk/GDI used real Windows widgets with synthetic transport, and separate transport tests used real local HTTP. Mobile dark, desktop light and separate overlay screenshots were reviewed with entry animation disabled. After full regression, only example CSS, its UI test and docs changed; final sources matched the restored copy. Checkpoint: e09-reviewed-source.zip.

## Limits and handoff

No active 20133 restart/private migration, game, tunnel, webhook or paid provider. Historical DB V5/plugin API 1/SDK 1.1 retained. New startup creates installation-id; backups must preserve it. Fixtures used temporary data. Import tests blocking Tk/Win32/renderer are not Linux execution; Linux CI was not run here. Windows tests do not establish game/Luna behavior, every DPI/monitor/system dictionary, system Document PiP, phone keyboard or screen-reader acceptance. about:blank was not accepted as CSS-loading evidence; the real standalone path was used. Static Jinja checks establish DOM/initialization contracts, not every role branch, dynamic class, contrast or layout. Themes remain trusted presentation code, not sandboxed. E10 owned packaged assets, updater/dependency profiles. References: APPEARANCE, NATIVE_OVERLAY_THEMES, NATIVE_CLIENT, Plum, ADR 0010.
