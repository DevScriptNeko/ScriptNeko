# E04 — shared edits and conflict protection acceptance

> **Historical checkpoint — reviewed 27 October 2026.** Dates, versions, counts and acceptance results below describe the original recorded scope. They are preserved as history and do not certify the current package, provider availability or every platform. Where an execution date was not recorded, this review date does not supply one. Use current implementation files and release-specific evidence for present behavior.

Date: 2026-09-11; base E03`aead71d`. Windows/Python 3.14, locked dependencies, Node and Chromium. No production data, paid providers, tunnel or active-installation restart. Exact original retained in the maintainer's 2026-10-26 documentation archive.

## Delivered scope

EditService uses explicit actor, project/document/entry IDs, revision and operation ID, with shared ACLs, roles, locks and validators across active channels. V3 adds revisions, history fields, receipts, outbox and TM generation; entry, both active histories, TM and acknowledgement commit together. Web, standalone/PiP, native, review, bulk/copy and AI use it. New-source target import is atomic and validated; existing blank translations are not silently filled from output. Idempotent retries prevent late AI/second-client overwrites; browser/native/review retain drafts for explicit resolution. Outbox retries export; atomic replacement preserves valid output/foreign fields. AI does not mark .done while export is pending. References: [EDITS](EDITS.md), [ADR 0005](../adr/0005-conditional-edits.md).

| Check | Result |
|---|---|
| Full Python | 183 tests: 182 PASS, 1 skip; 103.151 s |
| Framework-free edit service | 11 tests: transactions, rollback, racing writes, veto, retry, roles/import |
| Real HTTP/fake AI/output | 10 tests: web/native/review/bulk/copy, late-AI block, export failure/resume |
| JS drafts/SDK | 11 PASS |
| Full Chromium | 5 PASS 33.2 s; 2 new conflict cases+3 TM/UI regressions |
| Corrected conflict CSS | 390 px mobile/1280 px review; 2 PASS 25.4 s; screenshots reviewed |
| Native close/drafts | 4: blocked network, disk draft, uncertain retry, explicit resolution |
| Plugins/themes | 6 manifests/setup/cleanup PASS; Neko/Neko Light 23 tokens each |
| Architecture/Ruff | 53 modules, 0 violations; configured lint/full F on new modules/tests PASS |
| Inventory | 60 Python files, 167 route/event decorators, 111 write candidates |
| Fresh restoration | 214 verified files; uv sync --locked 47 packages; 57 bootstrap/migration/project/edit/native PASS 32.501 s |
| Final post-file-change correction | 2 conflict tests PASS 18.0 s |

Injected history, TM, outbox and receipt failures rolled back whole batches. Two writers of one revision yielded one success/one conflict. A fake provider made a manual edit during AI execution; the AI batch did not overwrite it. Changed source blocked AI before provider invocation. Failed export retained DB state and resumed without a second AI request. JSON retained source, foreign fields, other output and intentional empty targets.

Playwright used 20135/20136 fixtures, never active 20133. New conflict tests used full applications/real SQLite; older TM fixtures had partial APIs. Two-tab tests covered navigation, draft reload and explicit resave; review covered draft retention/server-version selection. Logs: e04-python-final.log, e04-http.log, e04-ui-final.log, e04-conflict-visual.log; images:.artifacts/playwright/. Windows symlink privilege caused the skip; real junction test passed. Restored-copy evidence: e04-restore-install.log/e04-restored-tests.log, not a full UI rerun.

## Limits and handoff

No private DB migration. First startup applies V3; backup/trial guidance is in PROJECTS and code/data restore together. Old clients lacking revision/operation ID receive 428. Native HTTP/draft/close logic used mocked windows; no interactive Tk/GDI game test, Linux or remote CI. E05 owned versioned formats, languages, complete import plans/export artifacts; historical tables/data discrepancies remained. E06 owned durable jobs,.progress/.done migration, individual outbox retries, backoff/retention/diagnostics. One host/multiple clients only. sessionStorage drafts disappear on tab closure and are quota-limited; native drafts persist locally. Next: E05.1 format contract/registry.
