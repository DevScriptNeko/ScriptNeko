# R02 — two clients over actual HTTPS

> **Historical checkpoint — reviewed 27 October 2026.** Dates, versions, counts and acceptance results below describe the original recorded scope. They are preserved as history and do not certify the current package, provider availability or every platform. Where an execution date was not recorded, this review date does not supply one. Use current implementation files and release-specific evidence for present behavior.

2026-10-01: **two-client team/TLS scope accepted**. Separate app process, nginx, two accounts; no Flask test client or transport mocking. Closes this E11.1 subset, not all R02/team capacity. Later 2026-10-04 [eight-client load](R02_TEAM_LOAD_RESULTS.md) and [900 s sustained/idle trials](R02_SESSION_RESULTS.md) are distinct; the 30 s/37.520 s values below remain the original run. Exact original retained in the maintainer's 2026-10-26 documentation archive.

## Environment and isolation

Separate Ubuntu 24.04.5 LTS x86_64/WSL2 ScriptNeko-Test, ordinary scriptneko-qa user, reviewed R01 managed 3.14.3/server dependencies. New allowlisted source extracted on ext4; tool inserts that code ahead of older import paths. Privately extracted apt nginx 1.24.0-2ubuntu7.18, package SHA-256 6a169148442f2180cd9676f92e033ec8411d3a82d39c5613d380aaab06226f5b, no service installed. Both servers bind 127.0.0.1/assigned ports. Per-run SAN certificate lasts 2 days, explicit client trust, no verify=False/system-trust changes; key stays private. New output required; tool creates synthetic accounts/project/DB/certificate/processes and rejects existing-installation paths/external URLs. Exit 0 requires scenarios and port/data-lock release.

Proxy preserves Host, overwrites scheme/client address, strips forwarded Host/Forwarded, disables buffering, sets 65 s timeout. App trusts scheme only from loopback proxy and uses Secure cookies. Primary configuration references: [nginx proxy](https://nginx.org/en/docs/http/ngx_http_proxy_module.html), [TLS](https://nginx.org/en/docs/http/ngx_http_ssl_module.html).

## Nine accepted criteria

Final **PASS, 37.520 s**: actual team/Waitress behind certificate-verified nginx and ready health; untrusted certificate rejection; two real logins with different Secure/HttpOnly/SameSite=Lax cookies; missing-CSRF/foreign-Origin/cross-site/admin/foreign-project denials without revision changes and Local Device disabled for both; two independent long-polling sockets/session identities/foreign-project join denial; 30 s idle surviving 25 s heartbeat then next command; same-revision saves 200/409, current text, one revision, correct audit, identical retry receipt, realtime to both; disconnect/edit/reconnect/resubscribe/HTTP current-state/further realtime; revocation denies active-session reads/writes/socket join/select and private edit reaches administrator only while member account session stays valid.

Forged forwarded Proto/For/Host cannot change proxy-established scheme/audit address. Final cleanup ports_and_data_lock_released, no app/nginx processes. No production-app fix required. Initial trial passed behavior but probed immediately after SIGKILL; POSIX descendants release resources asynchronously. Tool now waits≤5 s for real bind/listen, still rejecting live servers. Focused tests **2 PASS Windows+2 PASS Linux** with live/delayed-close listeners. Shared restart tool/server unchanged; Ruff/diff PASS.

## Evidence and limits

852-file r02-tls-reviewed.zip, SHA-256 ce37fbf1bb8d741f5dde247a393e4dde8c9e2e38c47e20c196ef5bdbde061803. Reviewed receipt includes source hashes, app/nginx/openssl logs/proxy config; first failure retained separately. All 852 source bytes matched checkout; only documentation changed afterward. No DB, cookies/key copied.

Transport/service test, not browser UI or large-team benchmark. Reconnect is controlled disconnect/connect with current HTTP reread, not Wi-Fi/network-loss automatic retry. Post-revoke nondelivery observed 1 s after administrator delivery/member ACK, not long-load proof. Local nginx does not accept a public domain, production certificate, firewall or other proxies. No full UI regression, paid API, public tunnel, reboot or 20133 requests. Other [matrix](FUNCTIONAL_ACCEPTANCE.md) items remain open.

## Recorded command examples

```sh
.venv/bin/python tools/verify_team_tls.py \
  --output '/tmp/neko-tls-new-run' --nginx /path/to/nginx
```
