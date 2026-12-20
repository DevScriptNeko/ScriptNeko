# ADR 0015 — Tasks as a transactional project service

Status: accepted, 24.09.2026. Scope: M04b, local/team.

Old endpoints committed task creation and notification separately. They did not
resolve lost responses or concurrent status/category changes. Access and context
rules were scattered.

`Tasks` owns one unit of work for current permissions, the task, notifications
and receipt. SQLite V7 adds a task-metadata revision, operation receipts and an
explicit notification task_id. Revision-conditional PATCH/DELETE protects newer
state from overwrite. Adding a reply does not change the metadata revision.
Actor-scoped tokens resolve retries for every write, even after task deletion,
after the current ACL is checked.

Existing guest/owner permissions and historical IDs/data are preserved. The UI
owns its details state and window lifetime. Callers use API v1 only; superseded
endpoints/facades are removed as the owner decided. The shared project_session
adapter belongs to HTTP, not the core or an alternative access rule.

Post-commit realtime delivery is a hint; the write and receipt are the source of
truth. No outbox or new public task SDK/hook is added. Lists retain existing
client-side pagination; scalability is not claimed without measurements. UI
tokens are not durable drafts. Receipt retention is not automatic, and downgrade
requires a compatible backup. Contracts, limits and tests:
[TASKS](../development/TASKS.md).

Update 30.09.2026: complete list reads were replaced with pages and durable
read state in [ADR 0049](0049-task-pages-and-read-state.md).
