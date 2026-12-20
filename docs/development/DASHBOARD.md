# Dashboard: projects, files and progress

K07e, 3 October 2026. The aggregate has one entry point: `GET /api/v1/dashboard`. Former `GET /status` and its handler were removed without aliases. The v1 project list remains a separate paginated catalogue, not the file aggregate. [Contract](../../schemas/dashboard.openapi.json).

Project filters derive from data: All (including drafts), Recently opened (last 10 visits), With open tasks (`tasks.total > tasks.done`) and Drafts. Visit history stores only ID/time in browser storage scoped to installation/account. API cards must still be currently authorized; history grants no access and cannot reconstruct cards. Direct links also record visits. Recent sorts by opening time; other filters combine with search/sorting/dashboard updates without changing project status.

## Ownership and authorization

`DashboardService` composes projections through injected repository, scanner and default-provider selection; it imports neither Flask, SQL, runtime nor files. `DashboardUnitOfWork` opens one SQLite read transaction for current account, visible projects, chosen document recipes, latest-job summaries and historical progress with confirmed units. HTTP registers the route, reads session actor and maps SQLite failure to safe 503.

Job summaries are SQL-limited to project IDs from the same authorized snapshot and existing document_id. Detached terminal history is not materialized for dashboard or attached to a new document reusing the key; authorized Jobs archive reads retain it. [10,000-job acceptance](R02_JOB_HISTORY_RESULTS.md).

An active account is required (missing/inactive: 401). Administrators see registered projects; members see granted projects only. Only their metadata reaches the scanner. `is_processing` considers queued/running jobs within that visible set. Former `/status` leaked another project's activity through this flag even when the project list was empty. Each read rechecks access; revocation does not erase history.

Response `projects` is indexed by stable ID, with `id`, folder label, name/status/engine, files, statistics, `download_allowed`, `draft_import`; it also returns `user`, `is_admin`, `is_processing`, `dry_run:false`, `unassigned`. The last field is empty for every actor. Orphan cache rows are not visible projects; unknown directories are not exhaustively scanned.

`draft_import` is required and nullable, exclusive to dashboard DTO. A native import draft returns `{kind:"native", operation_id}`. Ordinary source import returns `{kind:"sources", operation_id}` only for a valid complete receipt owned by the current actor. Active project, absent or invalid receipt returns `null`. This connects a browser draft with the same server import before the final response arrives. Name/folder do not identify an import. The field exposes no hash/configuration/raw metadata and grants no authority: read/resume/cancel remain endpoint-authorized. Before import response/`ready`, UI shows one local draft card for the same operation, preserving resume without rebinding projectId or mutating the journal. Different/ambiguous operations hide nothing.

File/job fields are allowlisted; no configuration snapshot, payload, export path or raw worker error returns. Errors have a generic message; details stay in authorized diagnostics. Latest document job overlays disk status/progress in the response only, without adding jobs to shared cache: queued/running → processing; failed/uncertain/export_pending → error; cancelled → paused; completed/paused keep their file states. Empty files do not increase total/done/error/processing.

## File adapter and consistency boundaries

`DashboardFiles` owns the projection used by authorized HTTP reads. Runtime
startup no longer warms every project classification before listener readiness;
classification runs on the first authorized dashboard request. Required data
recovery and migrations remain synchronous before startup succeeds. See
[startup boundaries and measurements](BOOTSTRAP.md). The separate historical startup scanner and former legacy_web scanning helpers
were removed. Project retirement invalidates its projection through an after-commit factory callback.

The scanner uses existing recipe/format-assignment registry. Chosen recipes come from the authorized DB snapshot without per-file selection transactions. Shared `match_file` serves individual and snapshot selection. Removing a project's assignment does not silently switch a stale selection to another recipe. Unrecognized/unassigned empty files are excluded. It skips project metadata, output directories, directory symlinks/junctions and escaping paths. Scan I/O failure returns 503, never a partial snapshot. Stale project rows are pruned outside processing, including removed recipes.

Runtime no longer reads `.done`/`.progress`; one-time [queue migration](QUEUE_MIGRATION.md) records a verified baseline. Classification cache keys include (project_id, file_key), current location, mtime/size and recipe hash. Source changes update empty/pending. Baseline/Job are response overlays; explicit baseline release cannot persist an old completed state. Baselines and confirmed-unit sources come from the authorized transaction, with no per-file DB reads. Released evidence and documents with their own job are excluded. Hash/recipe/unit validation is shared with job creation. Empty target is confirmed; NULL is not. Changes after the snapshot appear on the next read, without mixing transactions.

The DB transaction spans scanning, but is not an atomic SQLite/filesystem snapshot. An already authorized operation may finish after concurrent revocation. Adapter locking orders scan/invalidate, without promising an atomic application-wide progress read. Large trees can slow polling; there is no disk-change index. Synthetic read scale/measurement limits: [R02_SCALE_RESULTS](R02_SCALE_RESULTS.md), [R02_BASELINE_RESULTS](R02_BASELINE_RESULTS.md). [Large-history testing](R02_JOB_HISTORY_RESULTS.md) bounds summary materialization; it does not replace disk scanning with an index.

## Consumers and verification

`fetchStatusSnapshot` and post-restart readiness in `script.js` use the new route. Late-response protection, filters and ID-based project mutations remain. Projects API's `/status` suffix is a different valid operation. Realtime hints trigger authorized reads rather than replacing cache with event content. Reads coalesce; a newer poll does not continually invalidate slow-tree responses.

Identical projections preserve DOM while still performing authenticated API reads and updating command targets. Data/language/draft changes update the view; expansion state synchronizes independently. Translator compares its own project only. These are neither virtualization nor offline response caching.

`test_dashboard_http.py` covers local/team with real sessions/SQLite/files: progress, explicitly assigned empty input, done/pruning, malformed sidecars, activity visibility, grant/revoke, allowlists, job states, DB/disk failure and former 404 s. `test_project_list_ui.cjs` covers listing/mutations/restart readiness on the new route. Restart POST is a stub; the test does not restart the server. Fixtures are isolated, never production.

Queue start/stop and wizard have separate service contracts. Jobs/cache relations and V30 acceptance: [JOB_IDENTITY](JOB_IDENTITY.md). Dashboard acceptance does not complete application migration or physical-device acceptance.

## R02/F01 — project list and consistent indicators (30 September 2026)

Search is literal/case-insensitive across display name and folder. It survives snapshot reads, as do expanded cards/file filters. No matches has a separate `role=status` message (EN/PL/KO); an empty installation keeps its create-project prompt. Search does not change global totals. Neko wraps long names, including unbroken strings, with content-height cards.

Host `summarizeFileItems` calculates card summaries, global counts, dashboard ring and ETA sum together. It reads all rows/cards, including filtered ones, excluding `empty`. Only `completed` increases completed count. 100% in processing/error does not prove completion: aggregate stays at most 99 until all nonempty files are completed. A last file becoming empty clears card/old completed label. Project pause takes label precedence. Ring/counts update together after snapshots/events, without a second 1.2-second DOM scanner. API/SDK/DB/consistency boundaries are unchanged.

`test_dashboard_list_ui.cjs`: 101 projects created through the real service in a temporary installation, one file each; Unicode/HTML-like name near 200-character limit; search/no matches/refresh; 320/390/844/1280 px light/dark. Another scenario supplies controlled status/percentage snapshots/events without providers. [Results/artifacts](../implementation/PROGRESS.md). This is not a thousands-of-projects benchmark, physical-phone/long-session/screen-reader acceptance. Lists still render full DOM.
