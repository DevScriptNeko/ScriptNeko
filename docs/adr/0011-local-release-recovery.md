# ADR 0011: Local installation, one data owner and recovery pairs

## Current reading — 2026-10-27

The lock, stopped-data recovery pair and one-process Waitress/polling decisions
remain. The source-bootstrap-only delivery description below records E10.
The product also has reviewed bundled Windows/Linux runtime packages. Current
user packages keep the complete source capsule beside `app.py`; their generated
flat code inventory includes it, so existing backup/preflight/restore/upgrade
operations preserve the source together with runnable code. See the current
[distribution](../en/operations/distribution.md) and
[backup guide](../en/operations/backups-and-updates.md).

Status: accepted, E10. Environment acceptance is a separate gate.

Source already separates data and the factory, but the old launcher used a
development server and migration assumed manually stopping writes. The wheel
does not contain all presentations/plugins. Updating code alone may also run
migrations incompatible with an older release.

Distribution is a deterministic allowlisted ZIP and an online installer, with
SHA-256-pinned uv 0.13.0 and managed Python 3.14.8. This does not claim an offline
package or EXE installer. Code/themes/plugins are versioned together; new
installations create data outside the code. The server/desktop/Gemini/dev
profiles are explicit.

Waitress uses threads and Socket.IO polling. It runs on Windows/Linux without
monkey-patching modules or depending on gevent. The trade-off is no WebSocket
transport and a limited scale of long-lived connections. The team profile
disables local-device features; changing the host alone does not silently switch
policy.

The factory acquires an OS lock before configuration/migrations and releases it
only after successful close. A close timeout retains the lock. Backup/migration
uses the same lock. Old code and external programs require manual shutdown.
A multiprocess server or network filesystem for one installation is unsupported.

Backup retains the complete code/data pair, installation-id, plugin state and
native state. DB+WAL are consolidated on a private copy while writes are stopped.
Restore does not merge data. Upgrade works on a new copy and runs migrations
with the candidate; the original and rollback stay untouched. This is simpler
and safer than promising that every SQL/plugin migration is reversible or
replacing a live venv.

Support reports allowlist counters/versions. They do not attempt to recognize
every possible secret in arbitrary plugin logs. Health reveals readiness only.

Contract and limitations: [OPERATIONS](../OPERATIONS.md).
