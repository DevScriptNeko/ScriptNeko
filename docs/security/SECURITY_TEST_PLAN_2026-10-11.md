# Security test plan — 11 October 2026

Historical English summary prepared on 26 October 2026. Original entry `docs/security/SECURITY_TEST_PLAN_2026-10-11.md` is preserved in the maintainer archive `reference/documentation-history/2026-10-26/original-documentation.zip`, original-file SHA-256 `71c03259843e63ec2692ffb7190ddf8e0d16a2f6d924d9bd1fb6b61303cc1343`. This is a dated record, not new acceptance.

This plan was recorded before the historical audit. It covered V3 APIs/browser/Socket.IO/native client/plugins/themes/distribution, with anonymous users and authenticated users lacking authority. Opaque IDs and UI visibility were never treated as authorization. Results belong to the [audit](SECURITY_AUDIT_2026-10-11.md), not this planning document.

## Procedure

Inventory all current/untracked source and endpoints, not merely the latest diff. Use application factories, temporary SQLite and owned loopback servers. Prepare anonymous, guest-link/password, projectA/projectB member, nonmember, administrator, deactivated/revoked and correctly/incorrectly scoped device actors. Exercise local/team and synthetic HTTPS/proxy configurations. Use deterministic mocked outbound services for SSRF/redirects, never paid providers/private accounts. Construct payloads only in memory or owned audit directories and lower DoS fixture limits rather than exhausting disk/resources.

Do not upload code/databases to an external scanner. Dependency queries may reveal only package names/versions. Separate code review from execution, preserve intermediate failures, use positive controls and record actual skips/unavailable evidence.

## Test matrix categories

| IDs | Planned checks |
| --- | --- |
| INV | Source/route/method/policy inventory; classified public resources; outbound/files/processes/SQL/rendering trust boundaries. |
| AUTH | Login, account/password reset/create, mass assignment, session revocation/fixation/expiry, safe redirects, rate limits and forwarded-IP spoofing, hashes/admin bootstrap/secrets. |
| ACL | Deny by default, cross-project object swaps, parent-child identity mismatch, post/comment ownership/moderation, exports/stats/logs/diagnostics/secrets, revocation before mutation/publication. |
| HTTP | CSRF/Origin/Fetch Metadata, content types/JSON fields/types/body limits, CORS, cache/framing/cookies, Host/rebinding/proxy and secure transport. |
| SQL | Every dynamic query and value source; literal and second-order payloads; LIKE/ORDER/IN/column allowlists; pagination/unsafe integer/resource bounds. |
| XSS | Dialogue/project/glossary/notes/tasks/posts/chat/mentions/GIF/locales/metadata/URLs, innerHTML/linkification/tooltips/overlays, attachment HTML/SVG/polyglots. |
| FILE/UP | Traversal/UNC/ADS/device paths, Unicode/case aliases, symlink/junction containment, all upload surfaces, MIME/bytes/decoder mismatches, bombs/corruption/frames, executable downloads, shared quotas/races/rollback and thumbnail/current ACLs. |
| ZIP/EXP | Manifest preflight before publication, compression/entry/expansion/CRC/path checks, import/export packages/checksums and malicious XML/spreadsheet structures. |
| NET/GUEST/RT/NATIVE | Restricted outbound requests/cache, SSRF/redirects, guest grant TTL/revocation, transport parsing/budgets, local bearer/native launcher boundaries. |
| EXT/CONFIG/DEP/DOS/SEC | Trusted-code installation rights, config/bootstrap/locks/recovery, dependency provenance/advisories, resource exhaustion, local-file permissions and backup protection. |

For confirmed findings retain reproducible negative baseline and corrected-case evidence. SQL AST execute-like calls require manual tracing because some are service commands. Browser XSS checks use actual execution markers. Archives/images are validated without executing malware; no antivirus scan must be described as virus clearance. Advisory-service unavailability is not zero vulnerabilities.

The complete per-ID procedures, expected outcomes and original assignment remain archived. At plan creation no row was marked PASS. Historical/current results must be read with their dates and scope; no audit guarantees absence of future vulnerabilities.
