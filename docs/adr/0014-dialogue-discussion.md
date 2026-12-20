# ADR 0014 — Comment and mention transaction

Status: accepted, 24.09.2026. Scope: M04a, local/team.

Each comment and notification was committed separately. Failure left partial
results, while a lost response let clients duplicate comments. HTTP and db_mysql
held rules scattered outside an application service.

DialogueDiscussion takes ownership of history/comment reads and comment writes.
One SQLite UnitOfWork covers current authorization, entry membership, the
comment, mentions of active recipients and the operation receipt. V6 adds the
separate comment_operations table. Receipts do not share edit_operations because
a comment is not a dialogue-text edit. The actor+operation_id key resolves retries
even for two concurrent requests. Clients do not retry unknown outcomes
automatically.

Existing comments/IDs and history, guest authorization and review separation are
preserved. SDK and DOM versions do not change. Superseded HTTP routes/facades
are removed after caller migration, as the owner decided. The new bootstrap
provides the durable project ID to authorized clients. UI tokens live in tab
memory; durable comment drafts are outside this change.

History breaks ties consistently, but offsets do not create a snapshot across
pages. Notifications remain records in the existing module, with no new external
delivery channel. Receipts are not deleted automatically; backup and downgrade
include V6. Contract, boundaries and tests:
[DIALOGUE_DISCUSSION](../development/DIALOGUE_DISCUSSION.md).

Addendum 30.09.2026 (R02/F29.1): comment reads are always paginated. The
limit/offset/last/around selection and global total/latest are computed in the
same transaction as ACL checks and page selection. Shared neutral validation
with Tasks does not combine repositories or access rules. OpenAPI 2.0.0
replaces the complete GET without an alias; SQLite V19 needs no migration.
History already had a limit of 20 and is unchanged.

Dialogue read markers remain browser-local. The highest observed ID replaces
comparisons between SQLite timestamps and client ISO timestamps. The old time
marker is conservatively adopted and retained. No table or account sync is
added. View generation protects drafts even across A→B→A; after a receipt,
the client selects the saved comment's page. The contract above defines token/
draft durability, snapshot and adoption limits.
