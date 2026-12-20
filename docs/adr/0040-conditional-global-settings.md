# 0040 — Conditional installation configuration writes

Status: accepted, 28.09.2026, M04aj.

## Context

Configuration is one file also used by plugins and themes.
The old get_config/save_config did not detect changes from a second window; the client
mutated the preset list before acknowledgement. An additional receipt in SQLite or
a sidecar would introduce a non-atomic write to two stores.

## Decision

GlobalSettings/v1 provides a public allowlist and a partial PATCH with a revision and
operation_id. The service authorizes the current administrator session; the store port
publishes the values and latest receipt together through Config.update/os.replace.
The revision combines public content with a random marker, providing ABA protection.
The receipt is limited to the latest operation. A replay does not overwrite
a later write; private changes do not invalidate the public revision.

Publication follows this order: reserve the SQLite writer, check the session/role,
lock Config and write the file. SQLite is not modified: the reservation only
orders permission revocation relative to the write. There is no two-commit coordination.
We retain the existing one-instance-per-data-directory model.

## Consequences

Secrets and themes retain their own contracts. Old unused fields remain
on disk without public editing. Removed routes have no aliases. Plugins should not
write public settings directly while holding Config.lock.

The client persists an uncertain command before sending it, does not retry automatically,
does not change the revision during editing, and checks the ACK. Presets and the general form
are sections of one aggregate; we deliberately accept conflicts between sections
instead of implicitly merging lists. A receipt does not replace history or an audit.

The guarantee covers atomic publication on a functioning filesystem;
full recovery after a power failure depends on the platform and backups.
A write neither reconfigures frozen jobs nor restarts the server.
The limitations, port contract and migration are described in
[GLOBAL_SETTINGS](../development/GLOBAL_SETTINGS.md).
