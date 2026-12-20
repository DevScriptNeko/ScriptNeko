# Translation memory — API v1 and cache ownership

M04u. Both browser clients use `TranslationMemory`. Matching lives
in `domain/translation_memory.py`, SQLite reads in `MemoryRepository/MemoryWork`,
and transport in `adapters/http/translation_memory.py`. The service receives a unit-of-work
factory from the composition root. It imports neither Flask, runtime nor `db_mysql`.

## HTTP contract

Both routes accept JSON POST:

- `/api/v1/projects/{project_id}/translation-memory/suggestions`—administrator,
  project member or guest with currently unlocked editor access.
- `/api/v1/projects/{project_id}/review/translation-memory/suggestions`—administrator
  or project member. Guest editor access does not open review.

This is a project ID, not a directory name. The editor client obtains it from bootstrap;
review uses the canonical entry's `row.project_id`. The server chooses the surface
from the route and identity from the session, never JSON. A device bearer does not replace the session.
Every read rechecks account activity, access and guest password, including
cache hits. Retired projects are inaccessible.

```json
{"source":"Hello there!", "limit":5}
```

`source`: required valid Unicode, up to 10000 characters; text is not trimmed.
Empty/whitespace text returns an empty list after access checks. `limit`: optional
integer 1–20, default 5 (bool/float/string rejected). Unknown fields,
query strings, invalid JSON or exceeded limits yield 400. There is no GET.
CSRF is required even for this read POST. Dialogue content does not enter URLs.

```json
{
  "success": true,
  "project_id": "project-id",
  "source_locale": "en",
  "target_locale": "pl",
  "suggestions": [{
    "source_text": "Hello there!",
    "target_text": "Witaj!",
    "usage_count": 4,
    "similarity": 1.0,
    "match_type": "exact"
  }]
}
```

Contract: [frontend.openapi.json](../../schemas/frontend.openapi.json).
No suggestions means 200 and `[]`; denied access means 401/403, unknown project 404,
SQLite failure 503 with a general message. Reads have `Cache-Control: no-store`.
POST neither increments usage_count nor requires operation_id: it writes no data.

## Matching rules

1. Exact source and nonempty target: one `exact` result, similarity 1.
   Uses the project/pair/source UNIQUE index without building a fuzzy index.
2. NFC, casefold and whitespace normalization: `normalized`, similarity 1. Preserves
   punctuation, tags and numbers. Order: more saves, then source.
3. `fuzzy` only from 5 normalized characters. `SequenceMatcher(autojunk=False)`
   with threshold 0.80 and a length-ratio check. At most 320 candidates
   selected from trigrams and nearest lengths, the query's 12 rarest lists,
   at most 48 index keys per source. Result order:
   similarity descending, usage_count descending, source_text ascending.

This is character similarity, not evaluation of meaning or translation quality.
The UI always shows a suggestion's source; application requires an explicit click
or keyboard button activation (Enter/Space).
The regression for “It's scorching out here...” / “What will happen tomorrow?” is retained.
`usage_count` counts saves, not suggestion views or applications.

## Transactions and cache

One transaction reads permissions, active project, `LanguagePair`,
`tm_generations.revision`, exact match and—without a current index—TM rows.
All these relations use the exact `project_id`; the folder remains a host
location. `language_pair(conn, project_id)` requires an active project record:
an absent project or retired metadata yields explicit `not_found`, without a substitute
language pair. Edits and suggestion reads use the same helper.
A database change during index construction does not mix generations: the current read sees
its snapshot, the next sees a new generation. Language pair belongs to the validity
key even when a metadata change does not modify the TM table.

Each runtime has an LRU cache of up to 16 projects, with one current index
per project. Published indexes are immutable; results are copied.
A service lock protects index reads/build/publication; expensive candidate
comparison runs outside the lock and transaction. The first fuzzy read loads
all memory for the current pair; this is not a per-project size limit.

Existing SQLite triggers update the generation on TM INSERT/UPDATE/DELETE,
in the same transaction as data. This covers another repository instance/SQL
connection; rollback does not invalidate a committed index.
There is no global cache/fallback or manual cache mutation from observe_edit.
Even if signal/outbox is unavailable, the next suggestion reads the new write.
V28 moves active memory/generations to the project FK, preserving IDs,
text, locales, usage_count, last_used_at, created_by and exact generation revisions.
Data copying precedes recreation of the three triggers, so migration alone
does not increment generations. Old unused TM tables remain frozen evidence;
the current service neither reads nor writes them.

## Writes and client migration

The sole production TM writer remains `EditsRepository.memory`, invoked
by shared `EditService` writes (browser/review/native/batch/jobs). Target,
history, revision, memory and outbox belong to one transaction. Source import
does not automatically populate TM; import/shared-edit rules apply.
Do not restore direct UI/plugin TM writes outside an edit command.

Removed without aliases:

- GET/POST `/editor/{folder}/api/tm` and POST `/tm/{folder}/suggest`;
- POST `/tm/{folder}/save`—no production consumer remained, only tests;
- `db.tm_suggest`, `db.tm_save` and global/standalone `_tm_cache*` and `_tm_lock`.

Integration authors move to the suggestions above and [edit commands](EDITS.md)
with revision/operation_id. Tests may seed synthetic records through
`tests/memory_fixture.py`; this is not a public write service.
Refresh open tabs after updating the host. No SDK or theme-DOM changes.

The editor retains its TM task with AbortSignal and dialogue identity. Review uses
the shared HTTP client, aborts the previous request, and checks generation and
active textarea before rendering/applying. Text is data, not HTML.
Review's optional `tm-suggestions` slot still depends on the theme.

R02/F36.1: applying a suggestion in the dialogue editor focuses the translation
field so editing can continue immediately. Readonly still rejects
application and does not move focus. A read changes neither draft nor focus;
the response is compared with current text, so a proposal matching a draft
typed while waiting is not displayed. Read failure removes old
proposals without changing user text. Matchers/writes are unchanged.

## Verification

- `test_translation_memory.py`: matcher, Unicode, long/short sources,
  ranking, pairs/projects, rollback, concurrent writes/reads, snapshot, LRU and copies.
- `test_translation_memory_web.py`: both local/team endpoints, membership,
  guests/password/activity, CSRF, limits, schema, failures and absent old routes.
- `test_project_languages.py`, `test_edits_http.py`, `test_bootstrap.py`:
  language change/return, writes during outbox failure, instance isolation.
- `test_translation_memory_ui.cjs`: mobile/desktop light/dark, late responses,
  cancellation, literal text, real writes and both clients on a full fixture.

R02/F36.1: four TM scenarios in Chromium/Firefox/WebKit (12 executions),
selected by `--grep "TM rejects|canonical saves|TM keyboard"`.
The first scenario uses the fixture browser, not its own Chromium, and the full
application on 20136 instead of an obsolete generic mock on 20135. The suite covers
360/390/1280 px light/dark, optional review slot, keyboard at 390/1280 px,
Enter/Space, field lock, focus and draft during delayed/failed reads.
The review-slot test adds its container as an extension point; this does not claim
the feature exists in current Neko. Suggestion-quality evaluation with
representative data and phone/screen-reader acceptance remain. Neither full backend
regression nor two unrelated scenarios in this file were run.

```powershell
$env:PYTHONPATH='tests;src'
.venv/Scripts/python.exe -m unittest test_translation_memory test_translation_memory_web test_project_languages test_edits_http test_bootstrap
pnpm exec playwright test test_translation_memory_ui.cjs
```

Full gate results and next scope: [PROGRESS](../implementation/PROGRESS.md).
