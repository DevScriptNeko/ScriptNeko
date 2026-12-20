# MCP read/write acceptance — 2026-10-12

> **Historical checkpoint — reviewed 27 October 2026.** Dates, versions, counts and acceptance results below describe the original recorded scope. They are preserved as history and do not certify the current package, provider availability or every platform. Where an execution date was not recorded, this review date does not supply one. Use current implementation files and release-specific evidence for present behavior.

Historical status: implementation/local acceptance complete. Owner's public HTTPS configuration remained deferred and was not needed for fixtures. Exact original retained in the maintainer's 2026-10-26 documentation archive.

## Scope and guarantees checked

Nine existing reads and seven write commands cover dialogue translation/status, single-term create/edit/delete, task create/edit and comments via canonical V3 services. Separate scriptneko: write OAuth consent is unchecked by default; old grants remain read-only. V48 stores scopes; V49 adds durable single-term receipts in the same DB. OAuth/account/project authorization is checked in the command's SQLite transaction at entry/before commit. Roles, locks, revisions, history/publication remain canonical. Dialogue writes use origin mcp in event/outbox/fingerprint, with real account/operation_id in history. Every command needs operation_id, current revision for updates and aggregate project-language glossary revision. Changed arguments under an existing ID conflict; identical retry never duplicates writes. Responses are small ID/revision acknowledgements.

Matrix covered consent downgrade/no refresh escalation/old grants, rollback on revoke/expiry/deactivation/ACL/epoch, shared connection, all 7 commands through actual /mcp+official SDK, IDOR/roles, stale revision/locks/status/fingerprint, no partial writes, concurrent create/update/comment/delete retry, token/securitySchemes/scopes/annotations/insufficient_scope/write deadline, cancel/disconnect/unknown outcomes and postcommit revocation not hiding acknowledgement.

## Results and earlier failures

Final receipt: **144 unique cases, 0 unresolved failures/errors/skips**, 118 MCP+26 global settings. Canonical glossary/dialogue HTTP regression 36/36 PASS. Final transport 21/21 and mutations 27/27 are already included in 144, not extra: timeouts, scopes, revoke-after-commit, unknown outcome, cancel, 429 capacity recovery, history/TM/outbox/validators/roles/deadlines/receipts/shared connection/tasks/terms. Chromium 4 unique PASS, settings/consent at 1280/390 px; screenshots reviewed. Ruff/JS/locales PASS; architecture 421/0, HTTP 230 operations 0 contract errors.

Initial 143-case run had 3 fixture assertion defects: two assumed old latest migration version; one assumed random grant order under a fixed clock. Original retained; three repaired cases 3/3 PASS. Final transport added one unknown-outcome case; receipt deduplicates reruns. Initial visual consent request failed because fixture route was not allowed; only fixture changed, both cases then passed. Production routing not weakened. Synthetic DBs/accounts, no paid AI, real-user messages or Island changes; whole-app suite not repeated. Evidence: mcp-write-acceptance/final-receipt.json, repairs.json, domain-regression/transport-final logs.

## Local deployment and limits

Stopped V47 installation backed up using recovery before migration; private mcp-write-pre-upgrade.zip is not public documentation. Host 20134 health 200/ready, schema V49, MCP off. Writes did not cover global settings, keys, accounts, plugins, uploads, paid translation or project deletion. New actions must use router, explicit scopes, current authorization, canonical services, durable operation ID and transactional checks. Deadline guards work/commit but cannot kill threads/trusted plugins. Disconnected client retries identical arguments/ID; write unavailable responses carry outcome: unknown and operation ID without internal exception text. Actual ChatGPT/public-HTTPS account test still awaited address/owner consent; local SDK results are neither that test nor a complete Internet pentest.
