# ADR 0021: File groups with revisions and durable operation receipts

Accepted 25.09.2026, M04j.

Groups have durable identity. Their form supports creation, renaming, list
changes and deletion. Upserting by name and last-write-wins are insufficient
with multiple administrators or lost HTTP responses.

FileGroups owns these operations through project_id-based API v1. Add a revision
counter to groups and a separate file_group_operations table in SQLite V8.
The service checks actor, project and CAS and saves the write and receipt in
one BEGIN IMMEDIATE. It owns its receipts rather than storing another contract
in edit_operations/task_operations. This is not a universal operation framework.

A receipt preserves the original result and survives group deletion. Replay
requires current permissions and a matching fingerprint. It neither repeats
effects nor promises current group state. There is no automatic retention.
The table grows with writes; changing that policy requires a separate retry
contract.

Reads preserve existing data, order and missing files. The old upsert, four
routes and three facades are removed after panel/tree migration. UI conflicts
preserve drafts; users explicitly reload data. SDK and DOM are unchanged, with
no mandatory realtime events or new plugin capability.

[Full contract, limits and examples](../development/FILE_GROUPS.md).
