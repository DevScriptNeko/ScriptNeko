# ADR 0051: Recovering interrupted project retirement

Status: accepted, 01.10.2026. Scope: R02/F04.1.

## Problem

ProjectsService deleted files through rmtree before committing the transaction.
A separate process terminated with os._exit immediately before commit left an active
project with grants but without files. A SQLite rollback could not repair that loss.

## Decision

Authorization and the active-job check remain in the service. The storage port
wraps the transaction and is implemented by ProjectRetirements. Before
retiring metadata, it writes an intent (atomic write, file flush/fsync) and
renames the directory to project-retirements/{project_id}/files.
SQLite retains the existing metadata=NULL tombstone; we introduce
neither a second retirement source of truth nor another table.

After the transaction closes, a fresh database read chooses between restoring an active
project and deleting a retired project's quarantine. A commit exception does not resolve
the outcome. The same algorithm runs at startup under DataDirectoryLock.
The adapter lock covers the change and reconciliation; a long rmtree does not
block the SQLite writer. Initial and transactional reads repeat the ACL check.

The durable intent uses strict version 1 format, the project UUID, folder and device/inode.
We require DB/folder/ID consistency and the actual directory identity. We do not
infer ownership from the name alone. Cleanup does not delete the original location,
so a new unrelated folder with that name remains untouched.
We check containment and nested links before rmtree. Damaged or
unrelated evidence is retained for review. An unresolved active-project rollback
blocks startup; deferred deletion of a retired project does not.

204 confirms logical retirement. A file lock after commit leaves an intent
for startup retry and a diagnostic entry; it does not return the project to the list.
DELETE still requires an explicit boolean, and a repeat returns 404. After a 503 error,
the client reads current state. There is no automatic HTTP retry, new
endpoint or alias. Behavior/grants/history retain the previous
contract apart from improved interruption resilience.

Migration/backup reconciles the operation in a private copy before creating the manifest.
It requires matching intents, source identity and a complete source-to-copy inventory.
It uses only the copied database; the source remains byte-for-byte unchanged.
The archive need not transfer quarantine identity between machines. Unknown
evidence aborts copying and never receives permission automatically.

## Consequences and alternatives

Direct rmtree before commit was rejected because of demonstrated data loss.
Merely moving deletion after commit without an intent would leave files without
a safe way to finish. A full user trash and an asynchronous
public operation resource are unnecessary for this contract.

Rename is brief, but an active project's files may be temporarily absent
before commit. The operation is not an atomic DB+filesystem transaction. It requires
one filesystem for source and quarantine. It does not cover power failure,
disk corruption or a hostile process modifying directories during
checks. It neither restores files after completed deletion nor erases history.

Evidence: test_project_retirement, test_project_retirement_recovery,
test_recovery and related migration/startup/import tests, plus the deletion UI.
