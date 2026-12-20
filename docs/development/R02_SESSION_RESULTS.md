# R02 — sustained HTTPS work and idle connections

> **Historical checkpoint — reviewed 27 October 2026.** Dates, versions, counts and acceptance results below describe the original recorded scope. They are preserved as history and do not certify the current package, provider availability or every platform. Where an execution date was not recorded, this review date does not supply one. Use current implementation files and release-specific evidence for present behavior.

2026-10-04: **both recorded trials PASS**. Separate synthetic team/Waitress/nginx 1.24.0 deployments on Ubuntu 24.04.5 x64/WSL2 ScriptNeko-Test, Python 3.14.3, ext4 data and Windows-checkout source. Actual certificate-verified HTTPS, login, Secure cookies, CSRF and Origin; no test_client/transport mock, paid provider or public tunnel. Exact original retained in the maintainer's 2026-10-26 documentation archive.

## Eight clients for fifteen minutes

verify_team_load: 8 accounts, 1000 historical files, requested 900 s. Barrier-started clients have separate cookies/documents and repeatedly read dashboard/dialogue, edit, retry identical command and verify result. Measured work 901.793 s, total preparation/cleanup 932.705 s. Client rounds 297,297,297,296,297,297,297,297. **2375 edits+2375 identical retries**, 2375 dashboard reads, 4758 dialogue reads, **11,883 measured work HTTP responses, all 200**. Login/health/deliberate certificate rejection excluded. Final text/revision/author/audit address matched; one history record/edit and no retry duplicates. SQLite quick_check/foreign_key_check PASS.

Latency p50/p95/max seconds: dashboard 2.537/3.975/7.448; dialogue read 0.0156/0.0244/0.0631; save 0.0956/0.1446/0.5419; retry 0.0228/0.0358/0.5643. Host diagnostics, not SLA; separate Windows job-history fixtures ran concurrently. Dashboard filesystem scanning still holds a lock; not maximum capacity or proof of no bottlenecks.

## Two Socket.IO clients after fifteen-minute idle

verify_team_tls requested 900 s; measured 900.027 s without application commands, total 923.628 s. Real polling heartbeats continued through nginx; this is not phone sleep or network silence. Nine criteria passed: verified team/TLS health; untrusted certificate rejection; two genuine logins with Secure/HttpOnly/SameSite cookies; CSRF/Origin/admin/foreign-project denials and native disabled; two polling sockets/presence/project scope; both survive idle and resubscribe; concurrent same-revision saves yield 200/409, one revision, same retry receipt, correct audit despite forged forwarded headers and realtime to both; disconnect/edit/reconnect/current HTTP read/further realtime; revoked membership blocks read/write/join/select while account session remains valid and only administrator receives later private edit.

Tool validates 30–3600 s before scenario; default 30 s remains short CI gate and receipt stores requested/measured idle. **7 tool tests PASS**: load 3, TLS 4. No full regression rerun. Both trials ended ports_and_data_lock_released; owned processes/four ports closed. TLS keys, cookies/databases not copied. Evidence: r02-team-sustained log/receipt/workload, r02-team-idle log/receipt, r02-team-tools-final; complete private fixtures retained in WSL. Active trial binds 987 pre-job-projection-fix source hashes; idle binds 989 and includes that fix. Both precede model-default changes/final docs; later changes are not attributed retrospectively.

This extends [180 s REST](R02_TEAM_LOAD_RESULTS.md) and [30 s idle](R02_TEAM_TLS_RESULTS.md), not hours/overnight sessions, mixed UI/providers/Socket.IO under load, phone sleep, Wi-Fi change or public deployment. Physical devices/game/DPI/representative sources remain [R02](FUNCTIONAL_ACCEPTANCE.md); active-installation change requires separate R04. Tools accept neither an existing server URL nor its data directory.

## Recorded command examples

```sh
.venv/bin/python tools/verify_team_load.py \
  --output '/tmp/neko-new-sustained' --nginx /path/to/nginx \
  --clients 8 --files 1000 --duration 900
.venv/bin/python tools/verify_team_tls.py \
  --output '/tmp/neko-new-idle' --nginx /path/to/nginx --idle-seconds 900
```
