# ADR 0022: Document workflow with a shared revision

Accepted 25.09.2026, M04k.

A file's stage determines who is eligible for the next assignment. Separate
last-value writes let an old menu overwrite a newer assignment/status. Commands
move to project_id/document_id and a shared status/assignment revision. Entry
statuses remain the separate Edits aggregate.

FileWorkflow checks current ACLs/ranks and CAS and saves the write and receipt
in one UOW. V9 adds a document counter and a separate file_workflow_operations
namespace. Historical status/assignment tables stay in place, preserving authors
and dates. Receipts return the original result after rechecking the actor;
they neither restore old state nor require re-execution. There is no automatic
retention; changing this requires a new retry guarantee.

Sources do not always have IDs before sync. FileCatalog GET remains read-only
and returns nullable document_id and workflow_revision. POST resolve registers
only a verified source, scanning outside SQLite and rechecking ACL/configuration
inside the transaction. Existing IDs are retained regardless of file presence.
Registration neither parses nor imports content.

Four old routes and five facades are removed after migration of the UI, speaker
catalog and fixtures. UI retry preserves intent; conflicts require explicit
reload. The revision of a stale command is never raised automatically.
[Contract, examples and limitations](../development/FILE_WORKFLOW.md).
