# ADR 0049 — Bounded task list and durable read state

## Current reading — 2026-10-27

Bounded task/reply pages and durable account read markers remain. The V19 guest
marker description below records that migration's storage behavior. Current
editor capability links do not grant access to Tasks; every read and marker
write still requires current task-module authority. See
[ADR 0055](0055-project-editor-capability-links.md).

Status: accepted, 30.09.2026. Scope: R02/F30.2, local/team.

Card pagination bounded the DOM but still transferred every project description.
Moving LIMIT alone into SQL would break the local unread filter
and badge. We therefore move the list, filters, counters and read state together.

Tasks returns a summary page and global counters in one transaction
with the current ACL. Literal Unicode search covers the whole project.
Offset pagination was chosen for the existing first/last navigation; separate requests
do not guarantee a stable snapshot under concurrent changes. Full descriptions
come from the detail read. We retain no alias for the old full GET.

V19 stores user/guest markers in task_reads. An idempotent PUT adds
them only for an authorized reader, without changing the task or creating receipts.
GET remains side-effect free. The browser imports old localStorage
in batches, with retry and without deleting keys. Account state is shared across
sessions; guest state lasts only for that session identity. Markers are not
event history and do not mark a task unread again after a new reply.

Consequences: Tasks OpenAPI 2.0.0, SQLite V19 and a coordinated host update;
no SDK or required theme-DOM change. Search still scans text,
and F30.3 extends the bounded reply read below. We do not claim unlimited
scale. Contract, migration and tests: [TASKS](../development/TASKS.md).
This decision supersedes the full-list behavior described in [ADR 0015](0015-project-tasks.md).


F30.3 extension, 30.09.2026: reply GET also returns a bounded page,
ascending by ID, defaulting to the last page. `around=comment_id` selects the page containing
an own write after a lost ACK, even if the thread has grown. An older page does not jump
on realtime updates; explicit last follows the end. All reads share one transaction
with ACL. Tasks OpenAPI 3.0.0 replaces the full read without an alias; SQLite remains
V19. The existing POST receipt suffices; there is no new writer or migration.
