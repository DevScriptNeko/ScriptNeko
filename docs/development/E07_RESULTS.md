# E07 — historical public SDK and extensions acceptance

> **Historical checkpoint — reviewed 27 October 2026.** Dates, versions, counts and acceptance results below describe the original recorded scope. They are preserved as history and do not certify the current package, provider availability or every platform. Where an execution date was not recorded, this review date does not supply one. Use current implementation files and release-specific evidence for present behavior.


Implementation: 2026-09-12 through 2026-09-20. E07 gate met; E08 had not started. **API 1/SDK 1.1 statements below describe this historical stage, not the current SDK.** Current contract: [PLUGIN_SDK](PLUGIN_SDK.md). Exact original retained in the maintainer's 2026-10-26 documentation archive.

## Delivered scope

Public scriptneko.sdk imports, SDK 1.1 additions, manifest types, the then-compatible plugin_api alias and JS SDK version. Document/job/storage/format/event services derive actor/project from host invocation; writes use EditService, revisions, ACLs, validators, history, TM and outbox, without side-channel SQL. Transactional per-plugin/project JSON state, migrations of all scopes, independent settings versions, structured errors, lifecycle/cancellation and cleanup after final invocation were added; setup/migration/cleanup do not inherit another action's context. Lazy plugin_id: format proxies load before recipes; failed adapters do not break other formats.

Bundled plugins use the SDK with exact locked dependency declarations; host installs no libraries. Quick Tunnel pinned cloudflared 2026.9.1/SHA-256, checked cached bytes and disabled autoupdate. Separate Discord after-save receiver is off by default; old translator webhook settings were removed while legacy_key reading remained at this stage. Luna moved from JS-generated logic to the shared SDK class: POST body, bearer, no proxy/redirect/content logs, then-compatible old GET and IDNA fallback for restricted Luna interpreters. External Workbench includes offline provider, validator, format/recipe, light/dark panel and service actions. CLI uses temporary data; synthetic harness blocks Python sockets.

## Recorded evidence

Service tests copied an external plugin into a temporary collection and exercised provider/format, authorized actions, conflict/idempotent writes, veto, revocation, state isolation, queue control and cancellation without host modification. State tests covered concurrent updates, migration rollback, downgrade, missing dependencies, no-network harness and lifecycle/restart. Integration tests covered cache/download integrity, fake Discord HTTP and generated local-client/codec fallback.

Initial regression 258 Python; fresh-venv intermediate 263 (262 PASS, 1 Windows symlink skip), 182.480 s. Final restored-installation regression after settings-error/Luna fallback fixes: **265 Python, 264 PASS, 1 skip**, 171.734 s, e07-final-python.log. Sources matched final code byte-for-byte before documentation completion. Node 11 PASS, e07-node.log; Chromium 9 PASS 51.9 s, e07-ui-final.log; final Workbench CSS case 1 PASS 17.5 s, 390/1280 px light/dark, e07-ui-workbench.log. Ruff/architecture 97 modules, 0 violations; 7 bundled manifests and external Workbench passed the same CLI; 2 native themes passed. Fresh Unicode/spaces directory, 47 locked packages, e07-gate-install.log; 282-file checkpoint e07-complete-source.zip. Fixtures stopped/20135–20136 released.

## Historical compatibility and limits

API major stayed 1; old imports/Request/Response remained compatible and actor_id was optional. Actions became concurrent, requiring plugin synchronization. Validator errors block writes; observer failures cannot roll them back. Invalid settings migration reports a card error without closing administration. Plugins remain trusted in-process code, not a sandbox; dependencies are shared. State/config have independent commits and versions; backup/rollback must include both and matching code. No exactly-once Discord/model billing or forced arbitrary-thread interruption; disabling does not delete data.

No paid model, real webhook, tunnel or game was called. Cloudflare binaries were not executed; official pinned metadata supplied hashes and synthetic bytes tested retrieval. No interactive Luna/overlay in-game, Linux or remote CI. Active 20133/private installation/historical translator directory were untouched; no deployment/publication. Main DB remained V5; E07 added plugin state. E08 frontend, E09 remaining native work, E10 distribution/backup followed. Further references: [Local Device API](LOCAL_DEVICE_SDK.md), [PLUGINS](../PLUGINS.md), [ADR 0008](../adr/0008-public-plugin-sdk.md).
