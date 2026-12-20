# Project statistics

M04i. [OpenAPI](../../schemas/statistics.openapi.json). ProjectStatistics controls access and consistent reads; StatisticsRepository aggregates canonical entries. Dashboard statistics are a separate module. An administrator controls [statistics visibility](PROJECT_FEATURES.md).

## API and access

- GET `/api/v1/projects/{project_id}/statistics/summary`: overview, files, speakers, and success/project_id.
- GET `/api/v1/projects/{project_id}/statistics/page`: project, leaderboard, user, username, activity, activity_today, and success/project_id.

Both routes reject all query parameters. They accept neither folders nor client-supplied user IDs. Projects resolve by stable ID and users come from the session; the service accepts an explicit Actor.

A public project (`stats_public=true`) permits anonymous reads. Private projects require an active administrator or an active member with a project grant. An unlocked guest password and text-edit permission do not authorize private statistics. Inactive/nonexistent account actors receive no data even through direct service calls. HTTP also verifies session validity.

Anonymous page responses have user:null and username:null. A signed-in reader of a public project receives their own counters even without a grant, preserving the previous semantics. The username comes from the current database record, not the session cache or request fields. The public leaderboard still includes contributor names under the existing statistics-publication feature.

```js
const result = await scriptNekoApi.request(
  `/api/v1/projects/${projectId}/statistics/summary`
);
console.log(result.overview.total, result.overview.translated);
```

200 denotes a snapshot; 400 an invalid contract/parameters, 401 a private read without a session, 403 insufficient current permission, 404 a missing/withdrawn project, and 503 a database failure. Service errors contain success:false, code, error; database details are not disclosed. The shared expired-session or server-shutdown gate may omit code. HTTP sets Cache-Control:no-store. These are reads, so retrying does not duplicate writes.

## Definitions and consistency

All queries for a view use one read transaction with initial authorization. StatisticsWork provides project/statistics repositories on the same connection. After aggregation, that transaction closes and a new transaction rechecks account activity/role, grant, and visibility. Revocation during computation blocks the response. Entry changes during counting do not mix two data versions within one response.

SQLite and the network are not one atomic operation: a permission change after the final check cannot withdraw data already sent. Each subsequent request checks current state. There is no cache, DDL, new table, or write during a read.

Preserved definitions:

The basis is translator_editor_entries. A file deleted from disk whose entries remain is still counted. Statistics do not scan disk, drafts, or output; disk-only files do not enlarge the denominator.

- summary.translated counts nonempty translations differing from the source; it is not a workflow-stage counter. files includes every canonical file; speakers includes up to 30 characters, sorted by entry count and name. Empty aggregates have zero counters; last_modified may be null.
- page.total_files counts distinct files with entries. completed_files requires entries in the file and status complete. Orphaned file metadata does not inflate results.
- pipeline_dialogues and pipeline_files are independent; file stages do not overwrite dialogue stages. Keys: untranslated, translated, edited, approved.
- total_words splits source text on Unicode whitespace; total_chars counts characters, not bytes. Existing summary counters use SQLite LENGTH; semantics for embedded NUL data have not been unified.
- History is restricted to entries of the project. The leaderboard includes the ten accounts with most edits; ties use case-insensitive name, then ID. Guest edits count toward total_edits but do not create a ranked account.
- Activity includes the current day and 29 preceding days using SQLite/UTC dates, excluding future edits. activity_today lets clients fill empty days.
- user.edits/comments apply only to the current user and project.

Word counting uses str.split(), not language segmentation or an LLM tokenizer; Japanese text without spaces counts as one word. Sources are streamed with cost linear in text length. History also includes nontext changes and accounts whose grants were later revoked; their names remain in the public leaderboard. Two separate requests have separate snapshots.

The complete summary file list is not yet paginated. Tests cover an empty project and a 1200-dialogue fixture; they do not replace performance acceptance for huge projects. No arbitrary truncation was introduced that would change existing results.

## Clients and migration

loadStats in dialogue-editor.js uses projectApi('/statistics/summary'). The separate page retains `/editor/{folder}/stats`; its HTML handler uses ProjectStatistics.page_context and passes project_id to shared `templates/runtime/editor_stats_2.html`. The page-bootstrap payload contains projectId, folder, and isLoggedIn. Neko and Plum use the same fragment, keeping application logic out of theme files.

editor-stats.js reads by projectId; folder remains in HTML/avatar links. Both controllers retain retry handling and stale-response rejection. Removing public visibility clears data on the next page read. A private page without a session redirects to login; a missing project returns 404. The SVG chart remains independent of external libraries/network access. The 7/30-day and file/dialogue selections survive refresh; dates use UTC from activity_today regardless of browser timezone.

Neko uses a compact six-KPI layout: 3 × 2 on desktop, 2 × 3 on phones. Dialogue/file stages sit beside a separate file-completion ring; below are the activity chart, ranking, and personal activity. The ranking scrolls its complete list within the card. Anonymous public reads still omit personal activity. Detailed tables are collapsed by default; an independent read error expands their section with a message and retry. Layout and formatting do not change counter definitions or APIs.

R02/F34.1: file/dialogue and 7/30-day buttons expose aria-pressed matching the visible selection. Rebuilding after a read retains focus on the current filter. An error moves focus from the replaced control to Retry; another error retains Retry, and success restores the previous filter. Focus is read immediately before rebuilding: selecting another control while waiting is not undone. Reading while focus is outside the content does not move it into the page.

Removed: `/editor/{folder}/api/stats`, `/api/page_stats`, both handlers, db_mysql.editor_get_stats/editor_get_page_stats, and redundant _stats_public. There are no aliases or secondary facade reads. Former callers must use API v1 or the service with an actor and ID. SDK/DOM 1 are unchanged; statistics require no SQLite schema migration. Direct consumers of the host statistics fragment must supply project_id.

Evidence: test_statistics_http.py protects counters/history isolation; test_statistics_service.py covers roles, guests, actors, revocation during aggregation, one snapshot, schemas, errors, and removed routes; test_statistics_ui.cjs covers both views, mobile layout, errors/retry, late responses, Neko/Plum. R02/F34.1 includes seven UI scenarios in Chromium/Firefox/WebKit: keyboard at 390/1280 px, Enter/Space, both filter groups, range/focus preservation after reads/retry, and active-control changes during delayed reads. This is desktop-engine acceptance with a 1200-dialogue fixture, not physical phones/screen readers or multimillion-entry performance acceptance. Results: [E11 results](E11_RESULTS.md).
