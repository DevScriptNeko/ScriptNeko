# Foundation remediation and editor refactoring execution plan

> **Historical checkpoint — reviewed 27 October 2026.** Dates, versions, counts and acceptance results below describe the original recorded scope. They are preserved as history and do not certify the current package, provider availability or every platform. Where an execution date was not recorded, this review date does not supply one. Use current implementation files and release-specific evidence for present behavior.

Date 2026-10-04, base 989ed9bc2c7ff2403c6c81f510dfd3dbe2317791. Historical status: **plan only; no implementation in the planning task**. Exact original retained in the maintainer's 2026-10-26 documentation archive. Sources: [audit](INDEPENDENT_AUDIT.md), private structured findings in the maintainer archive, [IA-01–07 remediation](INDEPENDENT_REMEDIATION_PLAN.md).

## Invariants

Retain modular monolith, Flask, SQLite on local storage, one web-process/data owner, canonical IDs, EditService, durable queue, scoped SDK and current behavior. No replacement framework/broker/database, second writer, old-API aliases or synchronized duplicate fields merely for old tests. Migrations are append-only after current registry; V1–V31/historical proofs stay frozen. Never delete/adopt folders based only on a name or exception. Each independently reviewable change needs focused evidence; large refactoring requires a trustworthy baseline. UI/UX remains a separately authorized later stage.

## Sequence and acceptance

| Stage | Scope | Completion condition |
|---|---|---|
| E0 | Reliable diagnostics/regression baseline | Failures explained/fixed, owned resources closed, complete gate records failures/skips without hidden retries |
| E1 | HTTP decoder/Unicode input, IA-01/04, P2 | Reproduced decoder/surrogate failures removed without changing valid data |
| E2 | Recoverable project creation/export storage, IA-03/02, P2 | Crash/uncertain-commit recovery; bounded derived copies without deleting primary data; retention policy approved |
| E3 | DeepSeek/Gemini contracts, IA-05/06, P2/P3 | Manifest, payload, settings migration and docs agree; model rules stay in plugins |
| E4 | Browser-editor architecture | dialogue-editor.js composes explicit state/write/resource owners; existing behavior retained |
| E5 | Quality/documentation/measured improvements, IA-07/O-01–03 | Effective checks/current docs; optimizations supported by measurement and unchanged results |
| E6 | Final foundation acceptance | Full gate and actual multiuser flow on final code, correct export/recovery |
| E7 | UI/UX | Deferred; separate plan after E6, no layout/color/spacing/interaction redesign in this task |

E1 security fixes may proceed while E0 diagnostics continue; create, retention, provider migration and editor refactor remain separate changes. Initial baseline was negative: full UI 538 PASS/6 FAIL/9 unexecuted; backend continuation 1638 PASS/6 ERROR/5 SKIP. Passing targeted reruns cannot silently turn those original full runs green. Record commit/environment/command/all failures and cleanup; do not mask defects by weakening assertions or extending global timeouts.

## Functional changes and editor boundaries

Reject invalid Unicode before fingerprints/persistence in HTTP/SDK with structured 400 and no DB/FS change; valid Polish, emoji, newline/JSON pairs roundtrip unchanged. Project creation needs journal/publication proof and conservative reconciliation, including uncertain commits. Export retention must preserve current projection, active references, history/receipts/primary source. Owner must decide historical-export product value, count/bytes/time horizon; inventory/dry-run is safe before that decision, no arbitrary TTL or blanket deletion. Journal/cleanup belongs in backup/upgrade/restore. Provider bounds/defaults/thinking/sampling changes need explicit validation, versioned resumable migration, secrets preserved and blocked/incomplete/thought accounting. Offline tests do not establish paid-account quota/entitlement/quality.

E4 has six ordered extraction waves after mapping HTML/mobile/overlay/tests and public events:

1. R1: internal contracts, bootstrap and lifecycle; explicit state/resource ownership, dependency order, mount/dispose and stale-response invalidation.
2. R2: chat and realtime; separate account/global DM from project/group scopes, retain subscription/reconnect/revocation behavior and no duplicate handlers after 20 controlled lifecycle cycles.
3. R3: files, search, workflow, assignment and groups; DialogueController retains selection, query snapshots/pagination and immutable commands. Folder reuse under a new project ID and explicit status/assignment conflicts are acceptance cases.
4. R4: import/review, media, download and project tools; retain current routes/DTOs/IDs, existing comment/glossary/task/note factories, reviewed-import choices, local drafts and useful retry.
5. R5: entry editing, autosave, conflict and locks; retain Drafts/EntryEdits/DialogueController and canonical commands. Three writers of one revision yield one success/two conflicts; late receipts cannot mark another textarea saved or erase newer typing, and identical retry adds no history/TM.
6. R6: overlay/hook, consolidation and old-glue removal; separate runtimes for standalone/Document PiP, current scopes/CAS/newest-text/backpressure/index/reconnect, unchanged native pairing/local-team boundaries and no shared window singleton or parallel old implementation.

Each timer, listener, request and callback has an owner and teardown. Physical native/Document PiP remain environment gates. Tests must move off obsolete private globals through explicit fixture adapters rather than production aliases. Completion requires deterministic ownership/late-response/disposal tests, canonical selection/read/write contracts, no duplicate controllers and dependent browser coverage.

Final E6 records command/environment/hash, PASS/FAIL/SKIP, mocks and cleanup without double-counting reruns. Declared OS, HTTPS/proxy, devices, native and provider accounts need matching evidence; paid APIs/games require separate owner authorization. Missing environments remain unaccepted. Licensing is an owner/publication decision, not a reason to stop safe foundation work. Starting a later stage never proves the earlier one passed.
