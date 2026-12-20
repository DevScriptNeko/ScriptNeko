# Dialogue reads, filters, and search — API v1

`DialogueQueries.read(actor, project_id, kind, args, document_id=None)` is the application entry point; `DialogueQueriesWork` manages the transaction and the repository executes SQL. HTTP maps the session to an `Actor`. The service checks the current account, member/admin access, or guest grant, including password changes. Permissions, change counter, total, and rows are read from one SQLite snapshot. The repository is not a public plugin SDK.

[OpenAPI](../../schemas/dialogue-queries.openapi.json), [pagination decision](../adr/0023-dialogue-query-pages.md).

## Routes and responses

Every path below has the prefix `/api/v1/projects/{project_id}`.

| GET | Response data | Scope |
|---|---|---|
| `/documents/{document_id}/entries` | `dialogues`: entries with project/document IDs and revision | One document |
| `/dialogue-search` | `results`: the same entry records | Project search |
| `/dialogue-matches` | `matches`: id, document_id, file_key | Matching dialogues |
| `/dialogue-matching-files` | `files`: document_id, file_key | Distinct files containing matching dialogues |
| `/hook-index` | `entries`: id, document_id, file_key, unit_order, speaker, source_text, target_text | All entries; [browser hook](BROWSER_HOOK.md) |

Shared fields: `success`, `project_id`, `total`, `limit`, `offset`, `snapshot`, `next_offset`. `next_offset: null` marks the last page. Entry order: file_key, unit_order, id; file order: file_key, document_id. An empty list is a valid result; an error never substitutes for it.

GET does not synchronize files, assign IDs, or write to the database. A known document with no entries returns an empty list. Unknown documents and documents from another project return 404. The file catalog returns existing document_id values; for an unsynchronized source the client explicitly uses [workflow/resolve](FILE_WORKFLOW.md), which verifies the source and assigns an ID without parsing/importing content.

## Pagination and concurrent changes

`limit`: 1–500, defaulting to 20 for search and 500 elsewhere. `offset`: 0–2147483647. Excessive limits return 400 rather than being clamped. `offset > 0` requires the first page's `snapshot`. The token is bound to the project, document, query kind, normalized criteria, and data counter. Page size may change. The token grants no access: the server rechecks current permission for every request.

Client algorithm: fetch offset 0, retain snapshot, and include it in subsequent requests using next_offset until null. Never publish a partial list as a complete document/filter/queue. On 409, discard collected pages and restart at 0. Do not combine old pages with a new snapshot.

V10 adds transactional `dialogue_query_clock` and INSERT/UPDATE/DELETE triggers on entries, editor_history, comments, editor_attachments, users, documents, and projects. Change and invalidation are atomic; rollback does not change the token. This also covers remaining legacy writes and import/deletion. The global counter is deliberately conservative: changing another project or an unused field may require refresh. The counter is not exposed directly.

No transaction, result cache, or lock is retained between requests. The token detects change; it cannot reread a historical snapshot. Under continuous writes, a large read may need to wait until writes finish before retrying. After restoring a backup, clients should begin a new query.

## Filters

| Parameter | Meaning |
|---|---|
| `document_id` | Optionally restricts matches/matching-files to one document |
| `with_comments=1` | The entry has an editor comment |
| `with_attachments=1` | The entry has an attachment |
| `edited_by=<username>` | History contains a change by this username |
| `unapproved=1` | Missing translation, not approval status |
| `char_limit=<n>` | The saved translation is longer than n |

Conditions are ANDed on **the same dialogue**. Booleans must be exactly 0/1; char_limit is an integer 0–2147483647. NULL, empty text, and ASCII-whitespace-only text count as missing translations. The limit counts Unicode code points, not UTF-16 units or graphemes. The UI requires a positive value when the limit is enabled.

Filters operate on saved data. The UI combines match IDs with local presence, file status, and assignment. One complete matches list drives both the tree and navigation; independent reads cannot produce different results. Writes/events refresh active criteria. Changing criteria invalidates the previous request.

## Search

`q` is a literal substring after trimming; fewer than three characters returns an empty result. `scope=source,target` limits text fields, while unit_id and speaker are always searched. An empty scope means both text fields. `%`, `_`, and backslash are not wildcards; regex is unsupported. Existing SQLite LIKE rules remain, without a promise of complete Unicode casefolding. Search does not inherit tree filters.

Unknown/repeated parameters, NUL, invalid Unicode, text beyond 4096 code points, and invalid numbers/scope/snapshot return 400. Validation also applies to too-short q values. Other failures: 401/403 for access, 404 for scope/identity, 409 for stale snapshots, and 503 for an unavailable database. SQL errors disclose neither paths nor driver details.

## Web client and migration

`static/dialogue-query-client.js` collects pages, validates the contract, and publishes only after the final page. On conflict it restarts once; another conflict is visible to the user. Once read ownership changes, it stops after the current request and discards its result.

The editor, filters, and queue no longer have 100000/5000-result caps. Transport reads at most 500 entries at a time; the complete list still occupies client memory, preserving navigation and drafts. Manual search pagination retains existing cards on conflict and offers a refresh button. Changing the file, query, scope, or closing the panel invalidates late pages. Content renders literally without interpreting HTML.

Removed: former `/editor/{folder}/api/dialogues`, `/search`, `/filter_entries`, `/filter_files`, and eight replaced db_mysql facades. No aliases remain. Clients must migrate to v1, document_id, pagination, and the new matches/files shapes. Hook_index and other editor writes have their own subsequent migration stages. SDK version and DOM/theme contracts are unchanged.

## Verification

R02/F19.1: the filter panel exposes aria-controls/expanded. Retrying an error moves focus to a persistent status message before reading, so removing Retry does not lose keyboard position. Checkboxes/reset retain focus; late results do not steal it from another element.

A result receives role=button and tabindex when its DOM is created, without waiting for the next shared-control enhancement frame. Enter/Space opens a dialogue and moves focus to its translation unless the user selected another control while the file was loading. Closing with the button returns focus to the query field. Retrying search moves focus there before removing Retry, without a later focus steal. Keyboard tests cover 390/1280 px, results from current/other files, retry/reset, and controlled file/filter read delays.

`test_dialogue_queries_http.py`: local/team, ACL/guest passwords, foreign documents, empty sources, read-only GET, literal search, validation, count/row consistency during concurrent writes, no entries lost between pages, and OpenAPI. `test_dialogue_query_client.cjs`: complete pages, conflict/restart, cancellation, interrupted/invalid responses. UI tests cover a 5105-dialogue filter/queue, mobile layout, changed queries, delays, errors, and conflict refresh. `test_migrations.py` checks V10 rollback, retained data, and V9 backup. Execution results: [Progress](../implementation/PROGRESS.md).
