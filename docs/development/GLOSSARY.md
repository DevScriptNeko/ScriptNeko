# Shared glossary

M04v, 25 September 2026. [OpenAPI](../../schemas/glossary.openapi.json), [ADR 0025](../adr/0025-shared-glossary.md).

## Ownership and reads

`Glossary` owns terms per project/language pair. Dialogue editor, optional review panel, configuration and translator-provider context read one model. Service imports no Flask/SQLite/former db_mysql. Factory injects project UOW; repository supplies current rights in the project transaction. Since K05b, service reads neither files nor historical table.

Active glossary is a bounded project-metadata aggregate:

```text
_glossaries.version = 2
_glossaries.pairs[LanguagePair.key] = {  // e.g. en:pl
  terms: [{id, term, translation, notes}],
  conflicts: [{term, previous, selected}]
}
```

This is private host representation, not plugin API. V24 adds one-time adoption registry/separate evidence archive. Back up DB with matching code; returning to CSV-reading code needs the complete matching backup.

## Earlier-data adoption

GET neither writes nor adopts. Bootstrap migrates all known pairs once to v2. Saved v1 glossary, including empty, takes precedence. Other pairs combine translator_glossary with saved configuration seed or CSV. Terms unique to either source remain. For identical terms, seed translation wins and table notes remain. Different translations enter conflicts, shown as both variants. These are persistent adoption facts, not current inter-client conflicts.

context_import_attempts retains evidence/former seed/full SQL rows including authors/notes. Active aggregate does not duplicate sources. Original files/tables remain unchanged and unsynchronized; later CSV changes have no effect. New pairs in valid aggregates begin empty without historical-file search.

CSV requires two columns per nonempty record, UTF-8/UTF-8-BOM, at most 4 MiB. Duplicate/empty terms, bad format or read failure block adoption rather than becoming empty glossary. [CONTEXT_MIGRATION](CONTEXT_MIGRATION.md) specifies repair/report/explicit retry/concurrency.

## HTTP contract

- Editor: GET/PUT `/api/v1/projects/{project_id}/glossary`.
- Review: GET/PUT `/api/v1/projects/{project_id}/review/glossary`.

Stable project ID, not folder; no query parameters. GET returns success/project_id/source_locale/target_locale/revision/terms/conflicts, never archived sources.

Each term has exactly id/term/translation/notes. Opaque ID: nonempty ASCII letters/digits/`_`/`-`, up to 64 characters. Initial IDs deterministically derive from project/pair/term. New clients can use scriptNekoApi.operationId() for row IDs, but these are not operation IDs/receipts. Glossary editor retains identity when renaming. Old numeric table IDs remain in archive only.

PUT replaces full list with `{revision, terms}`. Limits: 10,000 rows, 100,000 characters/text field, 4 MiB combined UTF-8 values. IDs/exact term spelling unique; terms cannot be whitespace-only. Case-sensitive; invalid Unicode rejected.

Revision is SHA-256 over project/pair/full ordered list including IDs/notes. PUT checks current rights/revision and writes in one SQLite transaction. Stale revision returns 409/current unless desired list already exactly equals current, then 200. This is convergent retry, not historical-response replay. Returning to identical data reproduces revision. No automatic retry.

Editor retains project guest policy; review requires authorized account. Role/membership/session stamp rechecked in service including retry. Writes require session/CSRF/permitted origin. OpenAPI errors: 400 validation, 401 session, 403 access/CSRF, 404 project, 409 revision, 413 limit, 503 unavailable/invalid stored data.

## Configuration and translator

ProjectConfiguration still exposes `{term, trans}` and delegates writes to shared aggregate. Unchanged spelling retains ID/notes. Configuration-table spelling changes are delete/add; use glossary editor to rename while preserving identity/notes.

Configuration exposes read-only glossary_revision; main revision includes it. Note-only changes invalidate older forms even though settings table does not show notes, preventing silent deletion of another person's updated term. Configuration/pair/prompt/characters/glossary commit atomically.

Translator runtime/jobs/preview obtain context through project_configuration.context. Translator page uses same runtime, no alternate CSV read. CSV serves migration/explicit transfer. TM has separate service and is not merged with glossary.

## Clients and migration

static/glossary-client.js keeps revision, ignores late reads and retains exact request after uncertain response. Concurrent submit is blocked. Conflict preserves draft/offers explicit fresh glossary load. Highlight refresh cannot replace translation draft. Terms/notes/differences render literally.

Former folder editor `/api/glossary*`, review `/glossary/*` routes and old CSV CRUD/sync in db_mysql/editor_bp/legacy_web were removed without aliases. Refresh tabs after update. SDK/theme DOM versions unchanged.

Evidence: test_glossary.py (local/team/adoption/rollback/conflict/retry/concurrent authors/notes/pair changes/bad sources/ACL/CSRF), test_glossary_ui.cjs (real editor/config/review/lost response/conflict/draft), settings/frontend viewport/theme regression. [Results](../implementation/PROGRESS.md).

## V3 transfer and large glossaries

The V3 editor's Glossary tab is the only manual project-transfer interface; former settings popup is not an alternative. static/editor-glossary.js uses canonical GET/PUT, not whole-config writes. After validation/confirmation, import immediately submits full aggregate. Replace (default) and append are explicit; no automatic merging.

CSV transfers term/translation only, without header/ID/notes/revision/language pair. JSON scriptneko-glossary version 1 transfers term/translation/notes. New rows receive new IDs; append retains existing IDs/notes. Export does not replace DB/history/permission backup.

Input: UTF-8/UTF-8-BOM, comma or semicolon, exactly two fields/nonempty record. Quotes/separators in cells/multiline supported. CRLF/CR normalize to LF in draft. Blank lines skipped; missing term/extra columns/unclosed quote/invalid UTF-8 reject entire import. Delimiter validation covers whole file; two distinct valid interpretations are ambiguous and rejected. No header heuristic/silent bad-row skipping.

File limit before read: 4 MiB. Combined aggregate: 10,000 terms, 100,000 Unicode code points/field, 4 MiB text values. Exact duplicate terms in file/draft are errors, never overwrites. Preserve case/whitespace of valid terms; empty translation allowed. Server still validates full aggregate including notes/IDs and remains authority for limits/permissions. UI never bypasses conflict/ACL/pair checks.

Export includes every aggregate page, or full unresolved-import payload including original existing rows. glossary.csv is UTF-8-BOM/comma/all-fields-quoted/CRLF. Cells are literal; app neither evaluates nor converts formulas. 4 MiB limit includes output quoting overhead. CSV omits notes; JSON preserves them.

static/glossary-csv.js has no DOM/transport and receives Papa Parse. Host exposes parseCsv/serializeCsv through explicit ports in docs/editor-glossary.d.ts. View renders 10 rows and at most seven page buttons; save/export model covers full glossary. No compatibility wrapper/second popup CSV owner.

Before async file read, owner captures revision/mode, then locks edit/save/reimport. Separate generation rejects late results after tab close/reopen/document suspension. Mode changes cannot alter an in-flight command. Read failure unlocks form and permits choosing file again.

After 409/unconfirmed result, immutable import intent retains original rows/IDs/revision. Export rescues all payload; retry sends identical payload/CAS without rebasing. New mutations cannot replace unresolved import. Discard and reload needs confirmation plus successful GET; read failure preserves import. Intent exists in current-document memory, without durable journal/receipts; close/reload can lose it, so export first. Closing view/discarding local payload cannot undo submitted writes.

Evidence: test_glossary_csv.cjs (roundtrip/10,000-term boundaries), test_glossary_transfer_ui.cjs (four real V3 flows: 1,001 saved terms/Unicode/multiline/all pages/12 invalid-file classes without writes/late-failed read/409/import export/exact retry/failed explicit reload), test_v3_glossary_transfer_ui.cjs (CSV/JSON/limits/captured CAS-mode/lost ACK). Current targeted acceptance/logs: [V3 GLOSSARY](../v3/GLOSSARY.md). PROGRESS contains old-popup history, not new-interface acceptance. Physical picker/mobile download/keyboard/long sessions need device acceptance.
