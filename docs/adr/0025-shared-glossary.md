# ADR 0025 — One glossary aggregate

Status: accepted, M04v, 25.09.2026.

K05b update, 01.10.2026: continuous seed reads and the archive inside the active
aggregate were superseded by a one-time
[context migration](../development/CONTEXT_MIGRATION.md). Active aggregates are
version 2; SQLite V24 stores migration evidence separately. The original
rationale follows.

The editor synchronized CSV with a table during GET, review used the table,
and adopted configuration stored another dictionary in project metadata.
A change visible in one module could disappear or never reach the provider.

Introduce one Glossary service and a bounded aggregate per language pair in
existing project metadata. It shares ProjectConfiguration's transaction, so
changing the pair and complete configuration does not require coordinating two
writers. Size limits and a full revision permit conditional dictionary
replacement. No separate event store or receipts are added: retrying the
identical current list is convergent, not historical.

The old table is not the sole source because it omits already adopted translator
settings. CSV alone cannot preserve notes/identity or participate in configuration
transactions. A new normalized table is possible at a larger scale, but the
current bounded dictionary does not justify another DDL migration and multirow
CRUD protocol. The trade-offs are complete-aggregate reads/writes and whole-
dictionary conflicts when different terms change concurrently.

Adoption merges unique terms and preserves notes. The configuration/CSV seed
resolves different translations of the same term; both variants remain visible.
The first accepted write archives sources in the aggregate. Reads do not mutate
data. Old sources are neither removed nor additional writers. Configuration
preserves IDs/notes by exact name; the full revision also protects fields hidden
from its projection. SDK and V10 are unchanged.

Clients use durable project IDs for GET/PUT v1. Old routes and facades are
removed without aliases.
[Contract, migration and limitations](../development/GLOSSARY.md).
