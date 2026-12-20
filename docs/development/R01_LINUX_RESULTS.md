# R01 — Linux package acceptance

> **Historical checkpoint — reviewed 27 October 2026.** Dates, versions, counts and acceptance results below describe the original recorded scope. They are preserved as history and do not certify the current package, provider availability or every platform. Where an execution date was not recorded, this review date does not supply one. Use current implementation files and release-specific evidence for present behavior.

2026-10-01: **server profile PASS on fresh Ubuntu/WSL2**. This closed R01's Linux installation scope; the later [new Windows-account acceptance](R01_WINDOWS_RESULTS.md) completed R01. TLS, team load and physical devices remained separate R02 gates. Exact original retained in the maintainer's 2026-10-26 documentation archive.

## Environment and evidence

Separate ScriptNeko-Test Ubuntu 24.04.5 LTS x86_64, WSL3.0.1.0, kernel 6.18.40.1-microsoft-standard-WSL2. Root installed OS dependencies; ordinary scriptneko-qa UID 1000 installed/tested the app. ZIP extracted on ext4 outside checkout under a path with spaces. Fresh venv, managed CPython 3.14.3, uv 0.12.12 bootstrap venv; locked no-dev/server profile and local interpreter/cache directories, only-managed preference. No Google SDK; server import did not load Tk.

Package r01-linux-reviewed.zip, 847 files, 0.1.0.dev0. ZIP SHA-256 1c907b879668a2a63a3bccd3aaf371709f10dc9272021022dc9d8246c31e60af; RELEASE.json 092eb62890c547147541ecee24ac96d8f223a59db133e19ad011cece3b7b3d87. All file hashes, interpreter/import origins verified. Final receipt: **passed**, five steps exit 0. Smoke covered project/offline provider/edit/export/backup/upgrade/restore/preferences. Operations: **11 PASS, 1 SKIP**, only Windows-specific socket exclusivity skipped. Recovery: **21 PASS**, including WAL, identity, extensions, malformed archives, locks and process failure. Actual local/team restarts both PASS: two restarts, session continuity, obsolete-command rejection, port/data-lock release. Private allowlisted evidence: r01-linux-reviewed-receipt, without synthetic databases/configuration/backups.

## Real Linux failure and correction

Initial candidate passed smoke/Operations/Recovery and preserved sessions through restart, but final port probing raised EADDRINUSE. Tracing/ss showed TIME_WAIT rather than a live listener. verify_restart now bind/listens using POSIX SO_REUSEADDR or Windows SO_EXCLUSIVEADDRUSE; live listeners still fail. No ignored error, cleanup skip, arbitrary delay or production-server change. [Python socket contract](https://docs.python.org/3/library/socket.html#socket.create_server). Focused restart tests: **5 PASS Linux; 4 PASS+1 Linux-only SKIP Windows**, including real TIME_WAIT reproduction and live-listener rejection. Checkout Windows local restart regression PASS; this was not clean Windows installation evidence. Ruff/diff PASS. Failed r01-linux-first-receipt retained; corrected package installed anew without overwriting prior evidence. Only documentation changed after acceptance.

## Limits

WSL runs real Linux, but does not establish every kernel/distribution, ARM64, Windows native or public TLS. No remote CI or full backend/Node/UI rerun; tests targeted installation/recovery/TCP behavior. Synthetic accounts/projects only, no paid APIs or 20133 access. apt/systemd reported binfmt write denial on WSL readonly filesystem; package installation still exited 0 and native Linux/application tests passed. No binary-execution rules were changed; setup log retained. Test processes stopped. Start the retained environment with wsl -d ScriptNeko-Test -u scriptneko-qa; stop only it with wsl --terminate ScriptNeko-Test. Do not use unregister as ordinary stop because it deletes distribution data.

## Recorded command examples

```sh
.venv/bin/python -I tools/verify_installation.py --profile server \
  --output '/home/scriptneko-qa/ScriptNeko reviewed reports/checks'
```
