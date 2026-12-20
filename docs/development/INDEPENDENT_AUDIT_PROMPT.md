# Independent ScriptNeko audit brief

> **Historical checkpoint — reviewed 27 October 2026.** Dates, versions, counts and acceptance results below describe the original recorded scope. They are preserved as history and do not certify the current package, provider availability or every platform. Where an execution date was not recorded, this review date does not supply one. Use current implementation files and release-specific evidence for present behavior.

English reference version of the historical audit commission. The original wording is retained in the maintainer's 2026-10-26 documentation archive. This brief commissions analysis and a remediation plan, not implementation. Documentation and previous reports are claims to verify against current source, not evidence that current code is correct.

## Assignment and operating boundaries

Act as an independent architecture, backend/frontend, security and API reviewer. Assess the implementation rather than endorsing earlier reports. Report in English. Record the actual repository root, commit, date, working-tree state, tools and available environments. If source access is unavailable, say so; reviewing descriptions alone is not an implementation audit. Preserve the modular-monolith/Flask/SQLite/one-owner model unless evidence demonstrates a concrete need to change it. Do not invent licensing or product decisions.

Read applicable repository instructions first. Use only active allowlisted source and public documentation. Do not inspect private projects, configuration, databases, secrets, logs/backups or historical nested application copies. Do not contact, restart or migrate the active installation, or use its credentials. Build fresh synthetic installations/databases/accounts/files on isolated ports. Do not call paid models, send external messages, open public tunnels or run games without explicit authorization. Reports, isolated reproduction scripts and audit artifacts are allowed; production fixes, existing tests, lockfiles and schemas remain unchanged during the audit. Serialize UI suites sharing fixture ports; hold the shared UI mutex through startup and cleanup. Stop only owned processes.

## Method

Inventory the actual source manifest and compare current public entry points, callers, DTOs, schemas and persisted representations. Trace complete behavior from UI/HTTP/SDK through authorization, service, transaction, repository/filesystem, event/export and back. Examine negative and authorized paths, not only endpoint status codes. Reproduce important findings on synthetic data with minimal commands, expected/actual output and immutable evidence. Distinguish confirmed application defects, fixture/harness errors, unsupported environments, design choices and unproven hypotheses. Searches/lint/scanners inform review but do not replace execution or establish ownership.

## Required coverage

- Architecture/code quality: composition, dependency direction, state owners, global/scoped proxies, duplicate writers/dead code, transaction boundaries, errors, cleanup, complexity and maintainable module interfaces. File size alone is not a defect.
- API/contracts/identity: current project/document/entry IDs, folder boundaries, HTTP/Socket.IO/local-device/plugin surfaces, OpenAPI/types, status/error semantics, pagination/snapshots, CAS, idempotency, replay and migration of all consumers. Do not retain two current models through aliases just to satisfy old tests.
- Actual team work: multiple independently authenticated sessions and separate documents; concurrent same-revision writes/conflicts, identical retry, history/TM, grant/revoke/logout, reconnect/current-state retrieval and room isolation. Use real server/transport for this scope and clearly label any mocks.
- Data/queue/reliability: import/creation/publication ownership, SQLite/FS disagreement, crash/uncertain commit, WAL/migrations/rollback, source revision/provider snapshots, leases, received-result recovery, cost consent, pause/cancel, retry/outbox/export integrity, retention, paired backup/upgrade/restore and bounded disk/memory/time.
- Security: SQL injection, path traversal/symlink/junction escapes, ZIP members/collisions/bombs, untrusted upload/decoder inputs, HTML/JS injection, CSRF, Origin/CORS, session/current ACL/revocation, IDOR, guest grants, device credentials, proxy trust, token/log disclosure, rate limits and dependency vulnerabilities. Explain trusted in-process plugin/theme limits; do not describe them as sandboxed.
- Extensions/community: public SDK-only provider/format/theme author trial without private SQL/imports, manifest/version/dependency declarations, state/settings migrations, lifecycle/cancellation, local-device contracts, examples, distribution rights/notices and author onboarding. Offline tests do not establish provider quota, entitlement, quality or actual billing.
- Frontend/mobile/performance: selection ownership, late replies, autosave/conflicts/drafts/lost ACK, reload, focus/Escape/keyboard, dark/light, narrow layouts, overflow, accessible controls, overlay lifecycle, large lists/history, measured DB/FS/DOM costs. Desktop small viewports do not replace touch, onscreen keyboards, phone sleep/network changes or Safari/iOS.

Use the feature matrix as a checklist without assuming its coverage statements are current. Inspect installation/startup/data-directory precedence, Windows/Linux differences, ports/process ownership, server configuration and final artifact source bindings. Distinguish source-checkout tests from actual packaged/fresh-account installations.

## Test evidence

Run relevant existing checks first, then narrowly scoped reproductions. Record exact commands, environment, commit/source hashes, exit codes, timings, PASS/FAIL/SKIP and mock boundaries. Retain original failed/interrupted logs. A targeted pass does not make an earlier incomplete full run green; do not add reruns to distinct-case counts. Never weaken assertions, ignore arbitrary errors, inflate timeouts or delete failed evidence to obtain a green report. A skipped OS/device/provider case is unaccepted, not passed. Recheck owned process/port/data-lock cleanup. Do not rerun unrelated costly suites without a changed boundary or unresolved regression concern.

## Deliverables

1. `docs/development/INDEPENDENT_AUDIT.md`: verdict by local/team/SDK/community/publication use; actual architecture/data flows; coverage; prioritized confirmed findings with file/line references, trigger, impact, reproduction, expected/actual result and smallest credible fix; executed checks, limits and preserved strengths.
2. `docs/development/INDEPENDENT_AUDIT_FINDINGS.json`: structured finding IDs, severity, status, evidence and remediation references consistent with the report.
3. `docs/development/INDEPENDENT_REMEDIATION_PLAN.md`: ordered independent changes, dependencies, data migration, tests, risks, rollback and objective completion conditions. Separate correctness/security from optional performance/UI/UX work.

Prioritize security, data loss, concurrency/API consistency, reliability and maintainability; cosmetic changes and unsupported optimizations come last. Do not manufacture problems or praise without evidence. No detected defect is not proof of no defects. Compare major rewrites with the smallest correct repair and justify any broader change. Continue through the stated coverage and saved reports rather than stopping with an audit proposal.
