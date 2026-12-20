# ADR 0017: Review migration without merging comment and history namespaces

## Current reading — 2026-10-27

Review remains separate from dialogue discussion, with current authorization and
paginated reads. The adapter resolves canonical IDs before looking up the retained
review namespace; it does not merge review and dialogue history. The DOM 1
statement below describes the M04 checkpoint. Current web packages use API 4
and optional DOM contract 2.

Status: accepted, 24.09.2026, M04d.

Review used folder/file and an external unit_id, separate from dialogue comments
under __editor__. EditsRepository writes canonical history and its historical
translation projection in one transaction. Combining reads automatically would
duplicate newer events or lose older ones.

Introduce ReviewDiscussion and API v1 with complete project, document and entry
scope. Only the repository maps that identity onto old SQL keys. Preserve both
stores and the history projection without DDL. Reads do not migrate data.
Orphaned historical records remain; mappings are not guessed.

Shared CommentReceipts stores comment-creation results. Review fingerprints
include the namespace and complete identity. Replay does not recreate deleted
comments. DELETE is idempotent without a receipt because IDs are never reused;
every attempt requires current project and entry access. Author/administrator
authorization for existing records, the write and receipt share one transaction.
Guest access does not grant review access.

Callers move to new paths; old endpoints and superseded facades are removed.
The missing panel is restored on both Neko pages, with separate per-entry drafts
and tokens and protection against late responses. SDK rights and mandatory
DOM 1 are not expanded.

The trade-off is that review history remains limited to translation changes
and 20 records. Reusing a source key in the same file inherits old relationships.
Pagination, identity versioning and durable drafts are separate decisions,
not hidden effects of this change.

Contract and evidence: [REVIEW_DISCUSSION](../development/REVIEW_DISCUSSION.md).

Addendum 30.09.2026 (R02/F12.1): comment GET always returns a
limit/offset/last/around page and global total, computed in the same transaction
as ACL and anchor resolution. The neutral discussion_pages parser is shared
with other discussions, while the review repository and policy remain separate.
No DDL is needed: V19 stays unchanged, and OpenAPI 2.0.0 replaces the complete
GET under the same v1 route. Both web views migrate together; no full-collection
alias remains.

After DELETE, offset is clamped to the last existing page. After a POST receipt,
select the saved ID's page; if the record was deleted, a last-page read and
message explain the situation without another write. Opening generation protects
the selected page even across A→B→A. History and draft durability are unchanged.
