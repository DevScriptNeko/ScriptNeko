# R01 — clean Windows-account installation

> **Historical checkpoint — reviewed 27 October 2026.** Dates, versions, counts and acceptance results below describe the original recorded scope. They are preserved as history and do not certify the current package, provider availability or every platform. Where an execution date was not recorded, this review date does not supply one. Use current implementation files and release-specific evidence for present behavior.

2026-10-01: **PASS on a new standard Windows 11 Home x64 account**. Together with [Linux acceptance](R01_LINUX_RESULTS.md), this closed R01/E10.1. Historical E10.4 licensing and R02 devices/game/team/TLS remained; this was not whole-release readiness. Exact original retained in the maintainer's 2026-10-26 documentation archive.

## Isolation and package

New nonadministrator SNQA_ceed73bb account; token checked administrator: false. Windows PowerShell 5.1.26100.9444, Windows 11 build 26200; system PATH without python/python 3/py/uv/node/pnpm/git and application/Python/uv configuration cleared. No author venv/cache copied. Package extracted outside checkout into a spaced public QA path with ACL limited to QA account, owner, Administrators and SYSTEM. Install.ps1 desktop+Gemini downloaded verified uv 0.12.12, managed CPython 3.14.3, locked dependencies, own .runtime/.venv; Tk 8.6.14, google-genai 1.75.0, Flask 3.1.3, Waitress 3.0.2. Package 849 files, 0.1.0.dev0; ZIP SHA-256 c1ccf241995333fdbdf0e0d3e46fa324d10c93ad7cf58f4fce18d2350c2c7be3, RELEASE.json 8ec59d08f92ee99669a6a1a7a52488543fb3b1d20e3568008860504e2fd40657. This was a clean account on the existing machine, not a fresh OS.

## Failure and fix

First installation finished dependency setup but failed Tk verification: PowerShell 5.1 stripped nested quotes from python -c, producing truncated print(Tk/SyntaxError and a misleading missing-runtime message. Verification moved to tools/check_desktop_runtime.py invoked by path with -I. No PowerShell 7, new library or overlay window was required. CI explicitly uses 5.1 and a separate stdout/stderr-preserving process so uv stderr does not become a shell redirection failure. Remote CI was not executed; that path ran locally. Original failure retained in r01-windows-first-receipt. A new ZIP, new account and new directory were used after the fix, not an in-place repair of failed evidence.

## Accepted results

Installer exit 0; full smoke PASS; Operations**12 PASS**; Recovery**21 PASS**, no skips. Actual Start.ps1 local/team flows each passed login, two restarts, session continuity, obsolete-command rejection and process/port/lock cleanup. verify_installation verified all hashes/interpreter/imports and exited 0; five receipt steps passed. Private evidence: r01-windows-reviewed-receipt, including environment, installer, stdout/stderr, checks/receipt.json and restart receipts; no passwords/databases/configuration/backups copied. Ruff/document checks/diff PASS. Full backend/Node/UI and Linux were not repeated for this Windows installer-only fix. Only documentation changed afterward.

## QA account lifecycle and limits

Administrator/UAC created accounts; standard users installed/ran the app. Automation used one-shot no-trigger RunLevel Limited tasks. Initial batch-logon refusal0xc000015b was resolved by temporarily granting SeBatchLogonRight only to the new SID after checking deny rules; other accounts/groups/denials were unchanged. This right belongs to QA automation, not ordinary installation. Random credentials were not logged or passed in arguments; task deletion removed stored credentials. account-cleanup.json confirms task deletion, right revocation and account removal, including earlier QA accounts. Artifacts/synthetic profiles remain without active accounts; test server stopped. No reboot, paid API, public tunnel or private 20133 access. No game/native interaction, DPI, physical mobile, TLS deployment or long-duration load acceptance.

## Recorded command examples

```powershell
.venv\Scripts\python.exe -I tools\verify_installation.py --profile desktop --gemini --output 'NOWY KATALOG RAPORTU'
```
