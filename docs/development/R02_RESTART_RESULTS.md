# R02 — actual source-installation restart

> **Historical checkpoint — reviewed 27 October 2026.** Dates, versions, counts and acceptance results below describe the original recorded scope. They are preserved as history and do not certify the current package, provider availability or every platform. Where an execution date was not recorded, this review date does not supply one. Use current implementation files and release-specific evidence for present behavior.

2026-09-30, F15/E10/E11.1 subset after M06. Existing Windows x64 account; not a clean machine, Linux or physical-device acceptance. Exact original retained in the maintainer's 2026-10-26 documentation archive.

## Reproduced failures and fixes

Initial harness omitted required login challenges; only fixture request changed, not production validation. Actual Start.ps1/login/CSRF then returned accepted but never produced a new ready instance; old launcher exited 0. Root cause: daemon restart worker raced main-loop exit/cleanup after close_server. Worker became non-daemon; CLI waits for replacement before its own cleanup. Next actual restart exposed unrecognized arguments: data for a spaced directory: Windows CRT exec joins arguments without quoting. Each argument now receives CRT quoting; POSIX keeps the list. No shell/hand-built command. Real roundtrip covers spaces, quote, empty argument, Unicode, trailing backslash. Sources: [Microsoft exec](https://learn.microsoft.com/en-us/cpp/c-runtime-library/exec-wexec-functions), [Python Windows argument rules](https://docs.python.org/3/library/subprocess.html#converting-an-argument-sequence-to-a-string-on-windows).

## Acceptance contract

verify_restart requires new report/data directories. Random password travels by stdin, never argv/receipt; real login reads form CSRF. Two restarts require new instance_id/ready, session continuity, 409 for obsolete command, free port/data lease after cleanup.20133 excluded. Windows Job Object captures descendants even after parent exit; server cannot start before assignment. Cleanup waits for job empty; POSIX uses an owned process group. Tests cover surviving port-owning child. argv probe redirects to devnull to avoid asynchronously held log handles; result is closed JSON. verify_installation executes smoke, Operations, Recovery, restart-local, restart-team independently and retains later results after one failure; CI stores allowlisted logs/receipts without DB/configuration. Added Linux CI definition is not execution evidence.

## Recorded results

ProcessOperations+Bootstrap 34 PASS 39.096 s; harness/receipt/ProcessControl 12 PASS 2.262 s, including 4 overlaps: **42 distinct tests**, not 46. Initial harness log-cleanup failures retained. Restart client Node 10/10. Actual current Start.ps1 two-restart/cleanup PASS, r02-restart-quoted/receipt.json. New 803-file package, server Install.ps1 without Google SDK, managed 3.14.3 outside checkout/spaced path: manifest 90ffc5bae6bc8322d4c32e8125d4b8d87e49789fab942f4cb71ea752002996ae. All steps PASS: smoke 32.572 s, 12 Operations 25.366 s, 14 Recovery 15.716 s, restart-local 15.966 s, restart-team 15.935 s. Same-package direct Python launcher also passed two restarts/session/fence/cleanup. Receipts bind the same manifest; repetitions are not new tests. -I interpreter/data isolation retained.

Ruff/architecture 280 modules 0 violations. Final source checkpoint/restoration 804 files byte-matched; application/tool/test code equals accepted installation, only results docs added. Private logs: r02-restart-diagnosis, focused-python, harness-final, node, quoted, receipt, direct-receipt, finalize. No full backend/Node/UI rerun; M06 remained baseline. No user data, paid API, public tunnel or game. At this date missing-environment R01/R02 gates remained open.
