# Document import and synchronization

[OpenAPI](../../schemas/document-imports.openapi.json), [batch/retry decision](../adr/0029-document-import-batches.md).

`DocumentImports` owns preview/apply and synchronization. `DocumentTransfers` uses existing recipes/format registry, bounded reads, durable plans, baseline and write transaction. There is no second parser. `EditService` still writes existing-text changes/history/TM/outbox. `project_session` determines actor/current project.

## Source selection and transport

All operations below are POST under `/api/v1/projects/{project_id}`, requiring session/CSRF/permitted origin. No query parameters or client actor/project-folder/role fields.

1. Read `/files`. document_id identifies a registered document; a source discovered only on disk may have document_id: null.
2. Call `/import-plans` with `{"document_id":"..."}` or `{"source_key":"dialogue/file.json"}`. Optional recipe_name selects an assigned recipe; null retains previous selection or detects format. source_key is project-relative, not an arbitrary server path. Use `/`, no `..`, absolute paths or filesystem links.
3. Each preview change has a key, kind, incoming values and current values. The kinds are `new`, `source_changed`, `target_changed` and `missing`. The current snapshot exposes id, source_text, target_text, speaker, unit_order and revision. A speaker or order change counts as a source change. Preview may register a document and plan without editing dialogue. A null plan ID means there is nothing to apply.
4. POST `/import-plans/{plan_id}/apply` with `{"choices":{"key":"import"}}`. Supply a decision for every key. Choose `import` to accept the proposed values or `keep` to skip them. Missing keys only allow `keep`. When an existing row has changes on both sides, `source` accepts only the source and its metadata, while `target` accepts only the translation. A blank string is an explicit translation.
5. The receipt contains success, operation_id equal to plan_id, and entries with changed values. Refetch the catalogue and entries for new source-only rows.

Example for new source:

```javascript
const preview = await projectApi('/import-plans', 'POST', {source_key:'scene.json'});
const plan = preview.plan;
// The product must show differences and collect the user decision.
const choices = Object.fromEntries(plan.changes.map(change =>
    [change.key, change.kind === 'new' ? 'import' : 'keep']));
if (plan.id) await projectApi('/import-plans/' + plan.id + '/apply', 'POST', {choices});
```

Multiple matches return 400 `code:ambiguous_recipe`, with current.recipes for explicit choice; never silently choose first. Other format/storage errors expose no raw exceptions/paths. HTTP: 400 validation/format; 401/403 current access; 404 missing/cross-project target; 409 stale plan or changed choices after execution; 413 format limit; 423 entry lock; 503 DB/I/O.

## Identity, authorization and conflicts

Plan belongs to actor and project/document ID. Authorization precedes I/O, plan persistence, apply transaction and old-receipt reads. Cross-project document IDs cannot select targets. Identity change during preview conflicts. Existing policy permits members/unlocked guests to add units/import targets; replacing existing source requires administrator. EditService locks/roles remain. Deactivation/grant removal/guest-password rotation also deny retry.

Plan binds source/output bytes, recipe, every entry revision, project languages/recipe assignments and entire preceding baseline. Any change invalidates apply, including keep decisions without text revision. After conflict create/review a new preview; never blindly transfer choices.

Receipt/baseline commit with changes. Identical replay returns saved result; changed choices return 409. Historical receipt proves prior write without overwriting later changes or granting a role. Outbox may publish later. Hook-cache invalidation failures are logged without turning committed writes into apparent failures; retry reattempts invalidation. HookLookup clears cache before signaling native; emission failure cannot restore stale index. Earlier failure needs retried invalidation or cache reconstruction on restart.

## Batch synchronization

POST `/document-sync` accepts `{"sources":[{"document_id":"..."},{"source_key":"new.json"}]}`: 1–25 selectors, no identical duplicates. Client chooses missing: false catalogue files and sends successive batches. Service previews without reproposing previously reviewed differences. It auto-applies only when every change is new; any conflict leaves the whole document for explicit review.

Each results element has source/status:

- synchronized: file_key/document_id/count of source units, not new writes.
- review: file_key/document_id/plan_id/count:0.
- error: code/safe error/optional recipes.

Outer success: true means completed batch response; partial: true means element errors. Inspect every result. Commit scope is one document; a later failure does not roll back earlier files. DB/transport failure may interrupt response after partial commits. Re-sync recomputes state without duplicates or forced conflict overwrite; it does not replay one historical whole-batch result.

Browser permits one synchronization at a time. Stop waits for in-flight batch, prevents next request, and never rolls back commits. Timeout does not prove server cancellation. This is not a durable job promising resume after tab closure.

## Client and acceptance boundaries

Preview binds view owner/generation; late results cannot open over another dialogue. Apply blocks repeated clicks/closing. Uncertain/malformed ACK freezes choices and retains plan for identical retry. Closing uncertainty needs explicit discard. Tab memory is not a durable reload queue. Post-import catalogue refresh does not switch files after user navigation; existing editor draft protection remains.

R02/F18.2 native review/recipe dialogs have accessible names. Mobile drawer delegates Escape/Tab to open dialog, so cancellation does not close the underlying drawer. Recipe selection transfers original trigger to review; cancel/Escape/apply return focus there even after intermediate dialog removal. Escape removes selection dialog like Cancel. Before disabling controls, saving focuses dialog; errors focus retry only when focus remained on dialog. Frozen choices/uncertain ACK semantics remain.

Keyboard acceptance covers 390/1280, cancellation, recipe selection and lost-response retry. A 26-change fixture checks two pages of 25, preserved choices, two writes/24 keeps. This is paging, not large-file benchmarking. Ambiguous-format error is stubbed; following preview/writes use real API/test DB.

Original M04aa added no DDL (then SQLite V11), extending plan JSON with project ID/context. Old contextless plans need new preview, never current-language assignment. Entries/baselines remain. Three folder endpoints were removed without aliases; update process/refresh tabs.

Formats support up to 64 MiB and 100,000 units per document. Import submits edits to EditService in batches of at most 10,000 within one transaction. Source-only inserts do not consume an edit slot. Local and team tests force a veto in the second batch and check rollback of new rows, history, receipts, pending events and the baseline. Retrying the whole plan returns one public receipt and preserves the exact choices.

## Reimporting generated output

When the exporter fills an untranslated row with source text, the artifact records its digest and entry revision. A partial save records the hash of the physical file it inherited. A ZIP download writes a separate artifact and leaves the local file alone. Import follows the local file's history even after later downloads and unrelated edits. The parser and field mapping determine how to read a row. A change to the recipe description still requires a new preview and preserves the evidence for each generated value. Unapplied plans from before import version 4 require a fresh preview. Committed receipts remain replayable.

The importer preserves explicit translations, including empty strings. A missing separate target field supplies no translation. For text-based IDs a known export of an older source cannot supply translations by row position. If the order cannot be verified after both files change, review the output or use stable IDs.

Older artifacts can lack the base hash or the distinction between local saves and downloads. Import checks available entry revisions, source history and generated values. An external edit byte-for-byte identical to a generated value can be indistinguishable from that value. Record intentional translations in the editor.

Portable projects carry their history and reviewed baseline. During restore, the built-in JSON, CSV and MSG parsers can recover generated values for bounded documents containing both translated and untranslated rows. An explicit translation can be empty or identical to its source. When the current projection differs from the archived output, its actual rows determine which earlier values to check. Each candidate must trace back through consecutive revisions with a null translation. The entire document must reproduce both the reviewed output hash and the archived output hash. This avoids trying combinations of older revisions.

For unsupported formats or unverifiable files, review proposed changes manually. A preview change may carry `possible_previous_source: true` when a proposed translation for an untranslated entry matches an earlier source. The dialog shows a warning and defaults to keeping the database version. An intentional external translation can still be imported.

Run `python tools/audit_import_pairs.py path/to/translator.db` on a consistent local copy of an earlier database. The tool opens SQLite read-only. It checks retained history and applied import receipts for an old source that entered an untranslated row during the same or a later import. JSON lines include the revision span (`steps`), whether the pair remains in the entry (`still_in_entry`) and matching translation memory IDs by language pair. Use `--include-text` only if you need private dialogue text. Keep the report private and review matches manually, since an intentional translation can equal an earlier source. The tool makes no corrections and cannot recover missing history.

The `category` field distinguishes `applied_plans` (receipts for both changes) from `missing_source_plans` (a continuous untranslated history with a missing earlier receipt, as can happen after a transfer). Both require an applied import for the translation itself. A missing receipt alone cannot establish that a transfer occurred.

Arrow keys within a native dialog do not navigate the editor beneath it; navigation resumes after close. Gallery shortcuts without native dialog remain. Evidence: test_document_imports.py local/team, test_document_transfers.py, test_document_transfers_ui.cjs, test_file_catalog_ui.cjs; [results](../implementation/PROGRESS.md). Private data are not fixtures.

Since M04af, internal DocumentTransfers surface is import or review; plans bind it and apply verifies it before replay. Public import clients cannot choose surface. ReviewDocuments uses member policy at all boundaries and imports only new units, leaving existing conflicts. Old plans default to import. [Review preparation](REVIEW_DOCUMENTS.md).

## R02/F18.3 measured fixture — 1 October 2026

Isolated ImportLarge: 1,001 entries, 332,123 UTF-8 source bytes with Polish/Japanese text, 41 pages of up to 25 selects, 1,000 changes/one keep. Local Windows, test server 20136, one worker, one attempt per engine/width, height 844. Functional measurement only, no percentiles/SLA.

| Engine | Width | Plan HTTP (ms) | Plan → DOM (ms) | Page median (ms) | Apply HTTP (s) |
|---|---:|---:|---:|---:|---:|
| chromium | 390 | 227.8 | 287.9 | 1.5 | 9.27 |
| chromium | 1280 | 213.0 | 266.3 | 1.6 | 9.36 |
| firefox | 390 | 227.0 | 274.0 | 3.0 | 9.81 |
| firefox | 1280 | 237.0 | 281.0 | 3.0 | 9.46 |
| webkit | 390 | 203.0 | 239.0 | 3.0 | 11.28 |
| webkit | 1280 | 197.0 | 236.0 | 3.0 | 10.90 |

Plan HTTP includes request/response; Plan→DOM includes openImportReview form construction, not visible-pixel time. Page median covers 40 synchronous DOM rebuilds, excluding paint. Apply HTTP excludes later editor refresh. Plan is about 1.47 MB JSON, apply response about 1.04 MB: client pages DOM but downloads entire plan. Format limits do not bound response size/memory. Values depend on machine/load/tests; 390 viewport is not a phone. All six trials confirmed 1,001 choices, 1,000 changes/revision increments and unchanged kept entry. F18.4 profiles write cost below. Atomicity is not bypassed through hidden batching. Full local evidence: PROGRESS, `.artifacts/r02-import-measurements.json`.

## R02/F18.4 write profiling and improvement — 1 October 2026

[profile_document_import.py](../../tools/profile_document_import.py) builds a temporary synthetic app, profiles real apply HTTP-test-client request, and never connects to active server/installation data. Run from repository root in development environment:

```powershell
.venv/Scripts/python.exe tools/profile_document_import.py --edits 1000 --profile local --output .artifacts/import-profile
```

Output directory must be new; creates apply.prof/profile.txt/summary.json. Optional team uses fixture administrator. Fixture: 1,001 sources, 317,112 bytes, 1,000 changes/one keep; verifies result/history/event counts. No background worker: request delivers first 100 events to two core recipients, leaving 900 queued. This measures response, not full outbox drain. UI fixture has extra example plugins/different keys, so its timings are not directly comparable with cProfile.

Before: 4.672 s/request, including 3.607 s post-commit publication. 202 SQLite commits covered import/recipient registration/200 individual ACKs. ACK groups of at most 25 reduced this to 10 commits and 1.401 s on identical fixture. Callbacks remain outside DB transaction. Import/history/TM/receipt atomicity and queue limits are unchanged. Group-failure retry: [EDITS](EDITS.md), [JOBS](JOBS.md).

Repeated F18.3 UI fixture: same 1,001 entries/1,000 changes, 390/1280, three Windows engines. Individual synthetic measurements:

| Engine | Width | Before apply (s) | After apply (s) |
|---|---:|---:|---:|
| Chromium | 390 | 9.27 | 2.42 |
| Chromium | 1280 | 9.36 | 2.57 |
| Firefox | 390 | 9.81 | 2.66 |
| Firefox | 1280 | 9.46 | 2.79 |
| WebKit | 390 | 11.28 | 1.81 |
| WebKit | 1280 | 10.90 | 1.93 |

These are observed response times under variable machine load, neither SLA nor engine ranking. Profiling/commit-count regression establish cause. Payload/client behavior remain. Logs: `.artifacts/r02-import-profile-{before,after}/`, `.artifacts/r02-import-fast-{chromium,firefox,webkit}.txt`, `.artifacts/r02-import-fast-measurements.json`.

Acceptance: 54 editing/import/transfer/export-independence tests, including commit failure/restart/callback interruption/per-recipient backoff; four UI scenarios per engine (large fixture twice, lost response, malformed ACK). Not full regression/physical phones/private projects/power-loss testing. API/SDK/schema unchanged.
