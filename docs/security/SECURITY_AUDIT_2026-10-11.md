# Security audit — 11 October 2026

Historical English summary prepared on 26 October 2026. Original entry `docs/security/SECURITY_AUDIT_2026-10-11.md` is preserved in the maintainer archive `reference/documentation-history/2026-10-26/original-documentation.zip`, original-file SHA-256 `cc28f5512d58c4262c7cad97b95e18eb46ff8e7ee3c3b5ed1cdf56a2e83729f5`. This is a dated record, not new acceptance.

The local audit followed a test plan saved before execution. It covered V3 local/team code, HTTP, dynamic SQL, authentication/authorization, browser/native clients, files/imports/archives, dependencies and extensions. All active payloads used synthetic accounts, temporary databases/directories and owned test servers. No live ISLAND/private account/API key was attacked; malware was not executed. Positive controls ensured blanket rejection could not masquerade as security.

## Recorded fixes

| Boundary | Remediation recorded at the time |
| --- | --- |
| Transport/session | HTTPS or direct loopback for sensitive credentials/grants; trusted peer forwarding only; HttpOnly/SameSite, Secure under HTTPS, framing protection, nosniff and no-store private responses. |
| Passwords/input | New/changed passwords 15–1024 characters without silent trimming; bounded Unicode/SQLite integers; cheap transport/session/CSRF checks before expensive decoding. |
| Engine.IO/presence | Bounded JSON polling only; reject upgrades/WebSockets/binary packets/foreign events/namespaces before upstream parsing; 64 KiB packets, connection/participant/global budgets retained across reconnects/tabs, TTL and close outside global locks. |
| Rendering/launcher | Text nodes/escaping and safe highlight construction; actual Chromium execution-marker checks. Closed BAT identifiers/path validation, percent handling and disabled delayed expansion; payloads were inspected, not executed. |
| Files/imports | STORE/DEFLATE regular ZIP entries only; no encryption/symlinks; entry/expansion/path limits. XML/ODS reject DTD/entities and bound depth/nodes/virtual cell text/64 MiB render. |
| Attachments | Shared atomic budgets including tasks/pending/cleanup/import, V46; current thumbnail ACLs and raster decoding. At that date 8 MiB/file, 20 files/32 MiB per dialogue, 5,000 files/512 MiB per project. |
| Exports/dependencies | Human glossary/character CSV formula neutralization, without rewriting game/workbook formulas. Werkzeug≥3.1.9 safe_join regression, CPython 3.14.8, verified uv 0.13.0; vendored Socket.IO/PapaParse bytes/licenses pinned. |

The [SQL review](SQL_QUERY_REVIEW_2026-10-11.md) found no injection in inspected paths: values were bound, syntax came from closed code maps. Checksums are not antivirus scanning. Non-raster downloads used attachment/octet-stream/nosniff/sandbox rather than inline HTML.

## Historical evidence

| Evidence | Recorded result |
| --- | --- |
| Final acceptance | 436 distinct cases: 433 PASS, 3 SKIP, 0 failures/errors. Groups auth 97/uploads 78/realtime 86/SQL77/MCP-settings 98. |
| Upload-focused combined set | 362 distinct: 361 PASS, one Windows symlink skip; real junction tests separately passed. |
| Auth/ACL | 159 distinct plus 68 resource cases; these overlap the final set and must not be added as independent coverage. |
| Chromium | 10/10 PASS, eight XSS/realtime scenarios plus MCP desktop/mobile. |
| Engine.IO review | 17/17 PASS. |
| Settings/dependencies | 29/29 PASS on CPython 3.14.8. |
| Native startup | 6/6 PASS on Tk 9.0.4; ~1.17-second fixture startup is not a universal performance promise. |
| Frontend | 59/59 PASS and TypeScript boundary checks. |
| MCP | 72/72 PASS across six modules, already included in 436. |
| Static inventory | 417 modules, no architecture violations; 199 HTTP rules/230 operations, no routing/contract errors. Final source inventory 1,519 files/997 execute-like candidates/196 nonliteral arguments, no parse errors/secret-pattern matches. Candidate calls were not all SQL. |
| Dated advisory scan | 64 Python packages and 35 pnpm dependencies: no known advisories at the check date; vendored bytes/licenses 4/4 matched. This does not assert current or undisclosed vulnerability absence. |

Skips were one non-Windows native-launch rejection and two symlink-privilege cases, never counted as passes. A Start.ps1 platform-helper mismatch was corrected and verified in 26 targeted runtime/bootstrap/path tests. MCP static-analysis candidates involved closed predicates or protocol literals, not password/injection findings. Commands/receipts and intermediate failures remain in the original.

## Limits and MCP chronology

This was not ASVS certification, an internet penetration test, antivirus execution, MFA deployment or a guarantee of complete security. Trusted Python/JS/Jinja code is not sandboxed. Local process budgets do not replace distributed DDoS protection. Framing CSP was implemented, not a complete strict-script CSP. Local OS administrators/data-directory access remain outside app isolation; config is not an encrypted vault. Advisory results are time-bound. Previously exposed credentials require actual rotation; new HTTPS rules cannot undo exposure.

At this date MCP was read-only with nine tools, OAuth/PKCE S256, audience/resource validation, single-use codes, rotating refresh/replay revocation, project-scoped consent and current ACL rechecks. CIMD used exact administrator-approved URLs/public DNS/TLS host validation without redirects/environment proxies; a late DNS result did not begin an expired connection. Limits covered requests/pages/responses/tokens/concurrency. Public ChatGPT/HTTPS acceptance was deferred by the owner, no tunnel was started and MCP defaulted off. Current write capabilities are documented in [MCP](../development/MCP.md), not this historical scope.

The stopped live installation was backed up before migration (V45,2,458 files); later read-only health/config inspection observed ready on loopback 20134, schemaV47, MCP off/empty public URL. The private backup was not published; active audit payloads still used fixtures. Repeatable audit tools: `tools/run_security_checks.py`, `pnpm test:security`, `pnpm test:security:ui`.
