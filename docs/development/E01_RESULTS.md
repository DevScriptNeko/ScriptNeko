# E01 — access-boundary remediation results

> **Historical checkpoint — reviewed 27 October 2026.** Dates, versions, counts and acceptance results below describe the original recorded scope. They are preserved as history and do not certify the current package, provider availability or every platform. Where an execution date was not recorded, this review date does not supply one. Use current implementation files and release-specific evidence for present behavior.

Date: 2026-09-11. Historical status: **complete**; next E02. Exact original retained in the maintainer's 2026-10-26 documentation archive.

## Delivered scope

Legacy HTTP/editor paths share access checks and path resolution. Configuration omits secrets, sessions recheck current accounts, web writes require CSRF and hook/native clients use revocable credentials. Confirmed review/tree interpolation issues were fixed while guest access, download settings, plugins and local launcher generation remained available. Contract: [ACCESS_POLICY](ACCESS_POLICY.md); decision: [ADR 0002](../adr/0002-transitional-security-boundaries.md). The original [audit checks](../ARCHITECTURE_AUDIT_CHECKS.json) remain historical.

| Audit case | Verified behavior |
|---|---|
| anonymous_project_read | 401, no content read |
| anonymous_sibling_prefix_read | Unauthorized; even administrator receives 400 for an outside-project path |
| anonymous_status_write | 401, no write; administrator status change still works |
| ungranted_user_file_list | 403; ACL-authorized member receives list |
| admin_config_contains_server_credentials | 200 allowlisted configuration without SECRET_KEY, ADMIN_PASSWORD or provider keys |
| hook_accepts_forwarded_loopback_request | 403 even with token; 401 without token; valid direct client 200 |

## Recorded verification

Windows/CPython 3.14 Python: 129 tests, 128 PASS, 1 skip, 12.462 s. Node SDK 7/7; Chromium 3/3,18.8 s. TM layout: 390/1280 px light/dark, 9 behavior checks per variant/no overflow; review 3 checks. Review/tree rendered HTML payloads literally and fetch included CSRF. Generated selfbuild.py was compiled without execution; BAT environment carried Authorization/token, not native URL/arguments. Six plugin manifests/setup/cleanup passed; Neko/Neko Light each had 23 validated tokens. Configured Ruff rules passed for tools and modified security/backend modules; this was not full legacy lint. AST inventory: 31 Python files, 159 route/event decorators, 98 write candidates. `git diff --check` passed.162 SHA-256-verified source files restored without private data.

The skip required unavailable Windows symlink privilege; an independent real Windows junction escape test passed. Commands were the README baseline plus focused Ruff,`tools/inventory.py` and diff checking. Private logs:`.artifacts/e01-regression.log`, e01-ui.log, e01-before.log. Source checkpoint e01-source-checkpoint.zip restored to e01-source-verified; the full E00 environment installation was not repeated. Final state was recorded in local Git without remote/publication/global-identity changes. Mock plugin failures were expected.

## Limits

No active-application restart or private-data tests; behavior required restart. No DB schema change. Native/tunnel coverage was HTTP/SSE, authorization, mocked launch, adapters and generators; no game or real public tunnel. Chromium used a partial synthetic fixture, not complete product acceptance; separate Flask/Socket.IO tests covered positive login/guest/proxy paths. Linux and remote CI were not run; this was not a full penetration test. Single web process, stateless cookies, local limiter and trusted plugins remained. Atomic import, durable sessions, repositories/services and reproducible lifecycle belonged to later stages. E02.1 had not begun at closure.

## Recorded command examples

```sh
uv run --locked ruff check tools access_policy.py http_security.py local_devices.py project_storage.py realtime_access.py app.py editor_bp.py db_mysql.py auth.py native_overlay.py
uv run --locked python tools/inventory.py
git diff --check
```
