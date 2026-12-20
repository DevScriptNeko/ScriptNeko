# 0041 — Restart addressed to a process instance

Status: accepted, 28.09.2026, M04ak.1.

## Context

The old client ignored the /admin/restart response status and polled the dashboard.
A live old process could be mistaken for a new one; HTTP errors did not stop polling.
Retrying a restart after a lost response could stop an already-new process.

## Decision

Operations/v1 provides a protected instance read and a restart command with
instance_id and operation_id. The process remembers one operation under a lock.
A replay by the same actor only returns the receipt; a different command
conflicts. A new instance rejects commands addressed to the old one.
The CLI connects an adapter that schedules shutdown/exec. A separate service checks the
administrator session on read and again under a writer reservation when scheduling.

The client persists the intent before POST, uses one loop, and does not retry mutations
automatically. Product-level success requires a new ID and readiness; accepting the command
only acknowledges scheduling. Read errors are also subject to the deadline.

## Consequences

There is no database receipt because an old command, by definition, cannot run
in a new process. A restart by another administrator/supervisor can
satisfy the new-ready-instance condition; we do not guarantee causality.
A replacement failure requires the launcher because resources of the old process may
already be closed. A port change requires manual navigation. The model does not cover
a multiprocess load balancer. We remove the old API and extension without aliases.

Boundaries, migration and tests: [PROCESS_OPERATIONS](../development/PROCESS_OPERATIONS.md).

## Windows acceptance — 30.09.2026

The real Start.ps1 exposed the main thread exiting during process replacement
and Windows CRT exec splitting paths containing spaces.
The restart worker is now non-daemon; the CLI waits for it to finish before
its own cleanup. Before Windows exec, every argument is quoted using CRT rules
through subprocess.list2cmdline, without changing the list on POSIX or using a shell.
The HTTP contract, receipt and new-ready-instance condition remain unchanged.
[Evidence and boundaries](../development/R02_RESTART_RESULTS.md).
