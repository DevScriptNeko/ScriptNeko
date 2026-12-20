# Review preparation and reads — M04af

[OpenAPI](../../schemas/review-documents.openapi.json),
[ADR 0034](../adr/0034-review-document-preparation.md),
[writes and drafts](REVIEW_EDITS.md).

## Ownership

ReviewDocuments separates explicit file preparation from canonical-entry
reads. The HTTP adapter passes session actor, project/document IDs and parameters.
ReviewDocumentsWork reads SQLite in one transaction. Preparation uses
existing DocumentTransfers, format registry and EditService, without another
parser or translation writes outside history/TM/outbox. It calls neither legacy_web
nor Editing.import_units. State belongs to runtime, not a global module.

## Preparation

POST `/api/v1/projects/{project_id}/review-documents` requires an active account,
current membership/admin, session, CSRF and permitted origin. Guests (including
an account with guest-editing grant but no membership) have no access.

The body contains exactly one selector: `document_id` or `source_key`.
Optional `recipe_name` chooses an assigned recipe. IDs have 32 lowercase hex characters;
source_key is a project-relative key up to 1024 characters, without backslashes,
traversal, reserved names, absolute paths or filesystem links.
There are no query parameters or client-supplied actor/role/surface/folder.

```javascript
const prepared = await scriptNekoApi.request(
    `/api/v1/projects/${projectId}/review-documents`,
    {json: {source_key: 'dialogue/intro.json'}}
);
// prepared.document_id identifies subsequent reads and writes.
```

Preparation parses source/output and creates a plan with current revisions,
file/recipe hashes, language configuration and baseline. It adds only
unknown unit keys. Their targets come from the shared source/output parser;
EditService validates and saves history, TM, event and receipt atomically.
It replaces neither source nor translation of an existing entry, including a deliberately
cleared target. It does not delete entries missing from source.

When new units exist, the shared plan applies `import` for new items and `keep`
for existing differences. Baseline/receipt record that choice. Without new
units, apply is skipped; explicit recipe_name selection is the exception,
allowing recipe persistence without entry changes. Differences still appear
on later preparation, even if a previous baseline retained them.
Deliberate adoption remains a [DocumentImports](DOCUMENT_IMPORTS.md) operation.

200: success, project_id, document_id, filename, added and conflicts.
A conflict contains only key and kind: source_changed/target_changed/missing.
The list is neither an overwrite command nor a copy of private author data.
Missing source yields 404; output alone is not silently selected. GET by ID may
still read the canonical document without a source file.

For an ambiguous format, 400 ambiguous_recipe returns current.recipes.
The client presents a choice and retries with recipe_name. It does not select
the first recipe automatically. Parser/storage errors reveal no raw paths or exceptions.

Access is checked before parsing, when saving the plan, in the apply transaction
and before responding. A review plan is bound to review surface;
the general import endpoint cannot apply it. Edits or source,
output, recipe or baseline changes between preview/apply yield 409 without partial
unit writes. Conflict requires new preparation, not forcing a revision.

**Retry recalculates state.** Preparation POST has no own operation_id
or promise of identical added after a lost response. A previously acknowledged
import uses the shared receipt; a new attempt neither duplicates keys nor
overwrites existing entries. If an external file changes between attempts,
the new attempt can add further new units. Revocation after commit can reject
the response but does not undo the committed transaction. Timeout/tab closure
also does not cancel commits. Post-commit cache-invalidation failure is logged.

## Page reads

GET `/api/v1/projects/{project_id}/documents/{document_id}/review`
touches neither parser nor project disk and imports nothing. Parameters:
limit 1–500 (default 200), offset 0–10000 (default 0), snapshot.
Unknown/repeated parameters are rejected. A positive offset requires the first page's
snapshot (missing: 428). A changed snapshot yields 409.

Response: success, project_id, document_id, filename, data, snapshot, total,
next_offset (null at the end). An entry contains format-key id, entry_id,
project_id, document_id, revision, source, target, speaker and is_translated.
IP, SID, write commands and internal import payloads are not exposed.
Order: unit_order, entry_id. An empty document has data:[], total:0.

Snapshot is SHA-256 of document identity and ordered entry IDs,
revision, unit_order, unit_id and speaker. A canonical text change increments
revision. Each page checks current ACL and computes snapshot/content
in the same read transaction. This detects changes; it is not a historical
snapshot retained on the server: after 409 the client discards collected pages and offers reload.
Direct SQL bypassing revision is not a supported editing interface.

## Limits and client

Review accepts up to 10000 entries and 16 MiB total UTF-8 text
(source/target/speaker/unit_id) per document. Existing data and
new units are checked before writing, and DB size before reading. The parser retains
its 64 MiB per-file and 100000-unit limits. Exceeding them yields 413;
neither text nor lists are truncated. Document/plan registration may precede
limit rejection, but entries are not appended then.

Host advanced_features retains openReviewEditor(fileKey) and existing DOM.
It resolves folder/path from the tree to a project ID through the current project catalog;
preparation returns a document ID. currentReviewDocument state and all further
read/write APIs use identity. Filename remains a view label.
The client validates preparation acknowledgement, every page's scope, revision,
entry count, unique entry_id and contiguous offsets. It does not show a partial
set. Only after fetching everything does it pass entries to the draft controller.
View generation rejects late results after document changes or closure.
Errors show a visible retry button; local drafts/CAS are preserved.

The UI still renders the whole bounded document table; API pagination is not
DOM virtualization. Performance near the maximum on a physical phone
requires separate acceptance. Reads verify whole-document metadata on every
page. Existing importer apply rereads files during the write transaction;
large imports can wait on SQLite. A hash does not lock an external file editor
after byte verification. We claim no power-failure resilience.

## Migration and evidence

POST /review/get_data, its LegacyWeb handler and access rule were removed
without aliases. Dashboard, translator and tests migrated. Refresh tabs after
updating the process. At this checkpoint, SQLite remains V12, SDK 1.1 and DOM 1 unchanged; import plans
have a surface field. Old saved plans without surface mean import, never review.
There is neither DDL nor private-data rewriting.

Tests: test_review_documents (local/team, ACL after I/O, new/existing/output,
history/TM/hooks/rollback, snapshot, limits, schema and retry), test_review_edits_ui
(both mobile surfaces, malformed ACK, late read, recipe selection and 501 entries),
test_document_imports/transfers and existing write/conflict/discussion tests.
Results and remaining gates: [PROGRESS](../implementation/PROGRESS.md).
