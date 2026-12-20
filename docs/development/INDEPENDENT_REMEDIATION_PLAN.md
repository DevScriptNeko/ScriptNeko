# Remediation plan following the independent audit

> **Historical checkpoint — reviewed 27 October 2026.** Dates, versions, counts and acceptance results below describe the original recorded scope. They are preserved as history and do not certify the current package, provider availability or every platform. Where an execution date was not recorded, this review date does not supply one. Use current implementation files and release-specific evidence for present behavior.

Historical plan 2026-10-04, base 989ed9bc2c7ff2403c6c81f510dfd3dbe2317791. No production/test/schema/lock changes were made in the audit session. [Audit](INDEPENDENT_AUDIT.md) and structured findings in the private maintainer archive contain reproductions. Exact original retained in the maintainer's 2026-10-26 documentation archive.

## Preserved model

Keep modular monolith, SQLite/local disk, one data owner, canonical IDs, EditService, durable queue and scoped SDK. No old-API aliases, second writers, synchronized duplicate fields, automatic paid retries or framework replacement. V1–V31/historical evidence are frozen; new migrations append after the current registry. Each bounded stage needs concrete acceptance before further publication.

## Ordered work

1. **IA-01/P2: HTTP decoder dependency.** Upgrade to a verified fixed HTTP dependency through pyproject/uv.lock/requirements alignment, source/advisory/license review and reproductions. Preserve valid compressed/multiencoding behavior and bounded handling of malformed responses; do not suppress decoder failures or rely only on version-string checks.
2. **IA-04/P2: legal Unicode.** Validate scalar text before fingerprints/SQLite/filesystem in all affected HTTP/SDK paths. Lone surrogates return structured 400 without mutation; valid Polish, emoji, newline and JSON pairs retain exact content. Use a shared helper only where it removes a genuinely shared rule.
3. **IA-03/P2: recoverable ordinary create.** Use explicit ownership/publication/reconciliation across DB and filesystem, including crash and uncertain commit. Same intent recovers; foreign/changed folders are never adopted/deleted by name or a broad exception. Exercise process death before/after publication/commit, concurrent retry, backup/migration and conservative cleanup.
4. **IA-02/P2: bounded export artifacts.** Inventory/dry-run first. Owner must decide whether historical full exports are a feature and set count/bytes/time budgets. Retain current projection, active references, primary sources, history and receipt semantics. Do not invent arbitrary TTL/delete all old files. Make deletion/recovery scoped, repeatable, observable and compatible with backup/restore.
5. **IA-05/P2 and IA-06/P3: DeepSeek/Gemini contracts.** Align manifest bounds, zero/default meanings, model-specific validation, request payload and documentation. Keep provider policy in the provider plugin. Version migrations, retain secrets, block changed snapshots before network and correctly account blocked/incomplete/thought outputs. Offline tests establish contract behavior, not real paid quota/entitlement/quality.
6. **IA-07/P3 and reliable gate.** Correct current schema/onboarding/documentation, track actual public contracts and resolve fixture/harness faults without weakening production checks. Preserve original failures, all commands/hashes/skips and distinct-case accounting. A passing targeted rerun is separate from the original failed/incomplete full run.
7. **Measured performance/environment acceptance.** Optimize only demonstrated costs without changing results; scope representative histories/exports/provider workloads and actual OS/HTTPS/device/native behavior. Keep UI/UX separate from correctness refactors. No new infrastructure/framework solely for hypothetical scale.

## Final conditions and decisions

IA-01–05 each need their own reproduced-before/fixed-after proof; IA-06/07 need consistent current contracts/documentation. Full gates cannot hide fixture failures; export growth follows the chosen policy while history/receipts/source invariants survive. A new real multiuser flow covers login→import/configuration→supervisor→concurrent edits/conflict/retry→tasks/chat→revoke/logout→ZIP. Record exactly which server/transport/provider pieces are real or synthetic.

Owner chooses application licensing and documents image/font/vendor rights before publication; declared platform scope needs matching acceptance or explicit narrowing. Missing evidence remains unaccepted and does not block safe analysis. No paid API/game authorization follows from this plan. Later [foundation execution plan](INDEPENDENT_FOUNDATIONS_EXECUTION_PLAN.md) adds staged editor extraction without rewriting the original audit as passed.
