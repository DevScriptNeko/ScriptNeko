# AI team acceptance — 2026-10-12

> **Historical checkpoint — reviewed 27 October 2026.** Dates, versions, counts and acceptance results below describe the original recorded scope. They are preserved as history and do not certify the current package, provider availability or every platform. Where an execution date was not recorded, this review date does not supply one. Use current implementation files and release-specific evidence for present behavior.

V3 implementation complete at Project→Translator→AI Team. External-AI material supplied a concept; implementation uses existing plugins, project configuration, EditService, Tasks, Runtime and OAuth. Exact original retained in the maintainer's 2026-10-26 documentation archive.

## Historical delivered behavior

Translator, proofreader and optional context/terminology roles have project presets/models; coordination/basic QA run locally. At this date proposals required explicit decisions; approval respected current roles, locks, revisions, history, TM/editor events. Requests, raw responses, results/reported usage persist; received responses recover locally, uncertain dispatch requires explicit possible-new-cost consent. Bounded batches/calls, explicit retries, one worker and disk reservations; history had no run-count limit/automatic deletion. Linked tasks have real authors/structured AI provenance. MCP added brief/history/proposals: 20 tools, 12 reads/8 writes; team tools neither call paid models nor approve proposals, while existing direct writes keep explicit write consent. ZIP carries durable team/task provenance; imports are inactive, remap IDs/authors and exclude secrets/execution intents.

## Recorded verification

New domain/HTTP-MCP/provider/runner/ZIP/contract scope: **82/82 PASS**. Existing MCP reads/writes/cancellation: **58 unique PASS**. Existing package import/export 5 modules including 44,000-dialogue project: **46/46 PASS**. Command/realtime Node 20/20. Desktop/mobile/dark/light/ACL/write/error/recovery browser: **9 unique PASS**; contrast rerun 2/2 overlaps desktop/mobile. TypeScript/JS syntax/focused Ruff PASS; architecture 431 modules 0 violations; HTTP 207 rules 238 operations 0 missing contracts; locale audit 0 missing references/parse errors/confirmed unused keys.

First regression used a wrong test module name and expected admin instead of fixture-admin. Corrected fixture expectation and actual cancellation module 3/3; task provenance rechecked. Final 82 includes all 4 new contract tests; initial invalid run is not represented as green. Synthetic providers/projects only, no real keys, fees or model calls using Island. Whole-app security audit is separate. Private logs: ai-team-final-python, regressions, transport-regression, existing-package-regressions, node-final; UI full/recovery receipts and final-contrast log.

## Local installation and limits

Full offline V49 recovery backup created/verified before migration. Host 20134 health ready, schema V50, foreign_key_check clean. Record counts and ordered-row SHA256 showed no existing project/document/account/dialogue/history/task/reply changes; private before/after receipts and backup are not publication material. MCP remained disabled pending public HTTPS. Default team execution makes no paid calls; project administrator enables/selects scope/approves costs. This historical decision model does not override later documented autonomous-team changes. Current references: [AI_TEAM](AI_TEAM.md), [service](AI_TEAM_SERVICE.md), [MCP](MCP.md).
