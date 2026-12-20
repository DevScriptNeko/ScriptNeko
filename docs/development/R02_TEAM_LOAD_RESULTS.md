# R02 — concurrent HTTPS reads and writes

> **Historical checkpoint — reviewed 27 October 2026.** Dates, versions, counts and acceptance results below describe the original recorded scope. They are preserved as history and do not certify the current package, provider availability or every platform. Where an execution date was not recorded, this review date does not supply one. Use current implementation files and release-specific evidence for present behavior.

2026-10-04: **PASS**, 8 real sessions/accounts, 1000 historical files, requested 180 s. Separate WSL2 ScriptNeko-Test Ubuntu 24.04.5 x64, Python 3.14.3, team/Waitress/nginx 1.24.0 on loopback. New ext4 QA data/accounts, Windows-checkout source; no 20133/private project/public tunnel/paid model. Supplements [two-client TLS](R02_TEAM_TLS_RESULTS.md) and [historical progress](R02_BASELINE_RESULTS.md), not maximum-user capacity or all E11.1. Later same-day [900 s trials](R02_SESSION_RESULTS.md) are separate evidence; large history has its own [report](R02_JOB_HISTORY_RESULTS.md). Exact original retained in the maintainer's 2026-10-26 documentation archive.

## Scenario and measurements

One shared supervised TLS runner owns server/certificate/proxy/cleanup; load scenario/preparation are injected rather than duplicating deployment code. Each client has its own Requests Session, real login, Secure cookie, CSRF/Origin, verified certificate. Untrusted clients fail separately; no Flask test client/HTTP mock. Barrier-started clients read only granted project/dashboard 1000 files at 50% historical progress, read distinct dialogues, save Unicode/multiline with revision/operation_id, retry same command and reread. Text/revision/author/audit address and identical receipt/no extra revision are asserted. Final histories equal successful edit counts; SQLite quick_check/FK check PASS. Ports/data lock released after owned processes stop.

Requested 180 s, measured 181.82 s, total 214.85 s. Per-client rounds 68,69,68,69,68,68,68,69. **547 edits+547 retries**, 547 dashboard reads, 1102 dialogue reads, **2743 work requests, all 200**. Login/HTML/health/certificate-negative checks excluded. Latency p50/p95/max seconds: dashboard 2.451/2.741/7.170; dialogue 0.015/0.018/0.036; save 0.090/0.113/0.478; retry 0.021/0.026/0.535. p95 is observed nearest-rank; includes real local-nginx HTTPS, not SLA. Dashboard filesystem scan remains serialized; measurement does not identify every latency source or eliminate bottlenecks.

## Tool verification and failures

**6 tool cases PASS**: bounds, unique canonical targets, permission scope, latency aggregation, previous TLS fixture, actual listener release. Clarified-median rerun 1 PASS overlaps that set. Ruff, architecture 324/0, HTTP 142/164/151v1/0, diff PASS. No production/API/SQLite V31/user-data changes or full backend/Node/UI rerun. Preflight 2 clients/3 files/10 s: 130 edits/retries PASS, total 41.408 s. Initial generator tests incorrectly added recipe files after catalog initialization and used a wrong get-response field; fixture now creates canonical Recipes records with revision/operation_id. Failed logs retained; these were fixture defects, not grounds to restore obsolete file reads.

New output required; external URLs/existing installations rejected. Bounds 2–16 clients, at least as many files, max 5000, duration 10–3600 s. TLS private permissions retained; key not copied and system trust/services unchanged. Accepted/preflight receipts/workloads/logs bind 986 source hashes each at launch; later documentation is not part of that run. Full fixtures retained privately in WSL.

Only small sources, eight distinct dialogues, three-minute REST work. No large jobs/batches, active providers, Socket.IO load, multiple writers of one revision, browser UI or phone. Conflict/ACL/reconnect belong to earlier two-client evidence. Longer sessions/background, representative projects, public deployment and physical devices remain separate R02/R04 gates.

## Recorded command examples

```sh
.venv/bin/python tools/verify_team_load.py \
  --output '/tmp/neko-new-team-load' --nginx /path/to/nginx \
  --clients 8 --files 1000 --duration 180
```
