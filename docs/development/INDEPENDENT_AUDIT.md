# Independent technical audit — historical findings

> **Historical checkpoint — reviewed 27 October 2026.** Dates, versions, counts and acceptance results below describe the original recorded scope. They are preserved as history and do not certify the current package, provider availability or every platform. Where an execution date was not recorded, this review date does not supply one. Use current implementation files and release-specific evidence for present behavior.

2026-10-04, Europe/Warsaw, base 989ed9bc2c7ff2403c6c81f510dfd3dbe2317791; initial working tree clean. Inventory 2026-10-04T08: 00: 27.254587Z, report 2026-10-04T10: 09: 45.788182Z. Production code, contracts, existing tests and locks were unchanged. Exact 693-line report, commands, coverage matrix and reproductions retained in the maintainer's 2026-10-26 documentation archive. Structured findings remain in that private archive and are excluded from this public source snapshot.

## Historical verdict

The synthetic local import/configuration/offline queue/edit/conflict/history/ZIP path worked. Actual Waitress/five authenticated accounts demonstrated CAS, idempotency, current ACL, reconnect and socket revocation; one-process small-team design was justified, not maximum capacity or an SLA. Public scoped SDK supported a provider/format without SQL/private imports, but Unicode/provider-setting issues needed remediation before claiming stable external contracts. Services/adapters/persistent operations were justified; no evidence required a framework replacement. Large editor controller/historical docs/narrow lint raised maintenance cost without size alone proving bugs. Publication still required dependency/P2 fixes, rights/license decisions and matching environment acceptance. **No P0/P1 confirmed; 5P2+2P3 confirmed**, not proof that no other defects exist.

## Confirmed findings

| ID | Priority | Finding |
|---|---|---|
| IA-01 | P2 | Pinned urllib3 2.7.0 has reachable HTTP response-decoder failures |
| IA-02 | P2 | Successive edits retain complete document export copies without artifact retention |
| IA-03 | P2 | Rolled-back ordinary project creation leaves a folder blocking retry |
| IA-04 | P2 | Lone Unicode surrogate causes uncontrolled 500 HTML in comment/project creation |
| IA-05 | P2 | Token limit accepts values beyond provider API contract and misdescribes zero |
| IA-06 | P3 | Default Gemini 3.8 sends deprecated sampling parameters |
| IA-07 | P3 | DATA_AND_MIGRATIONS described V26 while actual schema was V31 |

Reproductions used owned synthetic data/transport. Hypotheses and optional product/performance choices were separated from confirmed defects. Retain canonical IDs, EditService, durable jobs, scoped services, shared HTTP/draft ownership, explicit formats/migrations and modular monolith. Artifact retention needs a product policy; do not delete primary data/history/receipts under an invented TTL.

## Executed checks and failed full gates

Windows/Python 3.14.3, uv 0.12.12, Node 24.19. PATH supplied pnpm 11.25 despite declared 11.19; tests used repository Playwright CLI directly without modifying global tools. Each command has argv/CWD/UTC/duration/exit receipt/log; temporary paths were audit-owned. Architecture 325/0, HTTP 142 rules 164 operations, 7 plugin setup/cleanup, Neko/2 native themes and configured Ruff passed. Node 249 distinct PASS/no skips. **Initial backend was interrupted after 475 results including 4 skips**, not 2124 PASS. Continuation 1649 cases had 6 errors, 0 failures, 5 skips. **Full Chromium failed: 538 PASS, 6 FAIL, 9 unexecuted of 553, no flaky**. Focused diagnosis 20 PASS is separate and cannot turn that initial full gate green.

Actual multiuser network flow: 5 accounts/3 documents/120 units/239 recorded API requests, real separate Waitress, login/public API/supervisor/polling, no service mocks. Separate Chromium/Firefox/WebKit five-account GUI flow passed; these are scoped synthetic flows, not a paid-provider or physical-device test. Source/recovery packaging evidence did not include a new clean Windows/Linux installation in this audit. Prior R01/R02 reports were reviewed for origin/scope rather than treated as current blanket proof.

## Limits and follow-up

No private 20133/projects/configuration/DB/secrets/logs/backups/historical nested translator, paid APIs, external messages, game or public tunnel. Owned GUI tests held the shared UI mutex through cleanup; no unknown processes killed. No phone sleep/touch/download/onscreen keyboard, Safari/iOS, screen reader, DPI/multiple monitors, system PiP, in-game Luna, real provider entitlements, public HTTPS deployment, hours-long load or physical power/storage failure acceptance. TM suggestion utility still needed representative human review. Missing evidence is neither PASS nor automatically an application defect. [Remediation](INDEPENDENT_REMEDIATION_PLAN.md) and [execution plan](INDEPENDENT_FOUNDATIONS_EXECUTION_PLAN.md) are separate subsequent documents.

## Recorded command examples

```mermaid
flowchart LR
  WWW[Web: API client and drafts] --> HTTP[HTTP: session, CSRF, payload, actor]
  Native[Native / Local Device] --> Device[HTTP bearer: local profile and scope]
  SDK[Trusted plugin: scoped SDK] --> Services[Domain services and ports]
  HTTP --> Services
  Device --> Services
  Services --> UOW[SQLite UoW: ACL, CAS, receipts]
  UOW --> DB[(SQLite: catalog, entries, history, TM, jobs, outbox)]
  DB --> Dispatch[Dispatcher / supervisor]
  Dispatch --> Export[Format and atomic output / ZIP projection]
  Dispatch --> Socket[PresencePolicy and delivery per authorized socket]
  Dispatch --> Provider[Provider outside SQLite writer]
  Provider --> Result[Durable received result]
  Result --> Services
  Source[Sources and recipes] --> Import[Explicit reviewed import]
  Import --> Services
```

```text
uv run --locked python tools/check_architecture.py
uv run --locked python tools/check_http_surface.py
uv run --locked python tools/check_plugins.py --load
uv run --locked python tools/check_themes.py --require-contract
uv run --locked python tools/check_native_overlay_themes.py
uv run --locked ruff check src tools
node --test tests/test_*.cjs
uv run --locked python -m unittest discover -s tests -p test_*.py
uv run --locked python .artifacts/independent-audit/20261004-989ed9b/backend_continue.py
powershell -NoProfile -ExecutionPolicy Bypass -File .artifacts/independent-audit/20261004-989ed9b/run_ui.ps1
uv run --locked python tools/build_release.py <NOWY_ZIP_AUDYTU>
uv run --locked python tools/release_smoke.py <NOWY_WORKSPACE_AUDYTU>
uv run --locked python .artifacts/independent-audit/20261004-989ed9b/multiuser_live.py
powershell -NoProfile -ExecutionPolicy Bypass -File .artifacts/independent-audit/20261004-989ed9b/run_browser_live.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File .artifacts/independent-audit/20261004-989ed9b/run_ui_triage.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File .artifacts/independent-audit/20261004-989ed9b/run_browser_live_v3.ps1
```
