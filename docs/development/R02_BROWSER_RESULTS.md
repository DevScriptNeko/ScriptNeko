# R02 — three-engine theme contract

> **Historical checkpoint — reviewed 27 October 2026.** Dates, versions, counts and acceptance results below describe the original recorded scope. They are preserved as history and do not certify the current package, provider availability or every platform. Where an execution date was not recorded, this review date does not supply one. Use current implementation files and release-specific evidence for present behavior.

2026-09-30, F17/F38 subset after M06/R02-F15. Windows x64, Playwright 1.63.0, Node 24.19.0; executed headless Chromium 153.0.8010.12, Firefox 155.0, WebKit 26.6. This is not iOS Safari or a physical phone. Exact original retained in the maintainer's 2026-10-26 documentation archive.

## Scope

Pinned browser installation and test: ui: browsers run only test_themes_ui.cjs/test_theme_migration_ui.cjs in all three engines; default full UI remains Chromium. Updated CI retains browser-contract JSON/screenshots but remote CI was not run. Neko joined Plum/Author Mint. Each checks real API theme selection/CSS, 320/390/1280 px light/dark/no horizontal overflow, mobile file drawer/Escape/focus, task modal/form, actual autosave/acknowledgement/reload and separate browser overlay text/CSS/background/JS errors. Fourth case per engine tests long/literal unsupported-theme migration at 320 px, both themes, without changing saved selection; its catalog response is mocked. OS overlay registration/styling is stubbed; other actions use separate real applications/synthetic DBs.

## Initial failure and correction

First run: **10 PASS, 2 FAIL**, Neko/Author Mint on WebKit, r02-browsers-baseline. Flow assertions passed, but final error inspection caught Fetch API access-control messages during catalog reads. Diagnostics linked these to Load request cancelled on reload before initialization and post-save catalog refresh finished. Tests now wait for editorReady before theme changes/after navigation and for catalog responses/visible save acknowledgement before reloading; separate overlay initialization/errors are also tracked. No error filters, sleeps or increased timeouts. Application/CSS unchanged; no server CORS defect established.

## Final evidence and limits

Final: **12 PASS, 0 FAIL, 0 SKIP, 0 flaky**, 114.991 s, four scenarios/engine; reruns are not distinct additional cases. r02-browsers-reviewed.log/.json and 69 screenshots retained. Neko 320 px Firefox/WebKit light/dark and WebKit overlay visually reviewed: controls fit, focus visible, translation/dark background correct. JS/JSON/diff/local-doc-link checks PASS. Source checkpoint/restoration 805 files byte-compared, r02-browsers-finalize.log. Full backend/Node/UI/package installation was not repeated for test/command/CI/docs-only changes.

Physical Android/iOS, Safari, onscreen keyboard, screen reader, full non-Chromium feature matrix, system PiP, DPI/monitors remain separate acceptance. Linux CI/clean Windows account belong to R01. Private 20133/projects/settings/data untouched; 20135/20136/test browsers stopped. No paid API, tunnel or game.

## Recorded command examples

```sh
pnpm test:ui:browsers --reporter=list,json --output=.artifacts/r02-browsers-reviewed
```
