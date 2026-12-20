# Job reads — M05b.3a

10.10.2026. [Jobs OpenAPI 1.10](../../schemas/jobs.openapi.json),
[execution](JOBS.md), [control](JOB_CONTROLS.md).

HTTP uses JobQueries independently of the runner. The service authorizes
the current administrator session in local/team. Credentials, project catalog,
counters, status, attempts and optional results are read in one SQLite
transaction. Read transport contains no SQL or additional runner reads.

## List

`GET /api/v1/jobs?page=1&per_page=50`

Optional filters: `project_id` and `state` from the Jobs enum. The list includes
the latest job per document_id, then filters state. Detached
terminal jobs are separate historical items; they do not inherit a new
document with the same key. [V30 relations and migration](JOB_IDENTITY.md).
An older cancelled job does not replace a newer queued job under a cancelled filter.
Order: most recently added first. It does not filter by project
active/paused status; retired projects (metadata NULL) are excluded.
A missing/retired project_id filter yields 404.

Response: `{items,total,page,per_page}`. Total counts matching latest
jobs, not every historical run. Default 50, maximum 100
records. Page 1–100000. An out-of-range page has empty items and current total.
Lists read neither batch requests nor results. Counters remain correct
after payload compaction through durable unit_count.

Each response is consistent; successive pages are new reads and may
shift under concurrent starts. This is an operational list, not a historical
export or multirequest snapshot. Clients must handle total/pages,
not assume one response contains the whole installation.

## Details and explicit results

`GET /api/v1/jobs/{id}?page=1&per_page=50`

Retains public status/revision fields. Adds `compacted_at`
(timestamp or null), `attempts_total`, `page`, `per_page` and an
`attempts` page. Attempts order by batch position, attempt number and ID.
A historical job is readable by ID while its project still exists.
A missing job or retired project yields 404. Reading neither invokes
models, imports source nor writes history/TM/receipts.

`GET /api/v1/jobs/{id}?include_result=true&results_page=1&per_page=10`

Only exact `include_result=true` enables stored parser results.
Adds `results`, `results_total`, `results_page`. Results order
by batch position and ID. Results_page is independent of attempt page; per_page
limits both collections. Results_page without include_result=true yields 400.
Without the flag or with false, result fields are absent and batch payloads are not
decoded. Request snapshots, prompts and provider settings are not returned.

Before retrieving results, the SQL adapter checks the UTF-8 byte sum of stored
JSON payloads for the selected page. Limit: 2 MiB raw payloads (not the entire
serialized HTTP response). Larger pages yield 413 without partial
text; reduce per_page. A single batch above the limit is not
exposed through this read. After compaction result is null;
compacted_at distinguishes removed payloads from responses not yet received.
Attempts/counters stay available.

## Errors, security and client migration

Duplicate/unknown parameters, out-of-range numbers and noncanonical
booleans yield 400. Identity is 1–128 ASCII letters/digits/underscores/hyphens.
401: no current credentials; 403: no role; 404: unavailable resource;
413: oversized result; 503: infrastructure, without arbitrary exception text.
Responses are no-store. Repeated reads have no side effects.

Authorization applies to the request snapshot. Access revocation committed after
its start applies to the next read and does not erase already-returned data.
The service checks credentials even when invoked without HTTP.

Read URLs stay the same; old unbounded handlers were removed.
New page metadata/limits replace the earlier unbounded contract.
There is no alias/fallback. Dashboard retains its own projection; internal
TranslationJobs.list/get remain for host/SDK and do not serve these routes.
The original reads required no DB migration. Exchange details below use
V37. `test_job_queries.py` local/team and existing
Jobs/control/submission/dashboard/queue-UI tests check this boundary.

## Exact exchange for one attempt — V37

`GET /api/v1/jobs/{id}/attempts/{attempt_id}` accepts no query.
It authorizes administrator and attempt/job membership in one transaction.
Content is fetched only when UI details open; ordinary lists/feeds
carry neither prompts nor response text.

Response without another wrapper:
`{job_id,attempt_id,batch_id,request,response,result,compacted_at}`.
Request is null or `{system,user,source_locale,target_locale,provider,model,
settings,timeout,attempt}`. System/user are exact SDK texts;
settings is public plugin configuration frozen at job creation;
attempt is the zero-based SDK attempt number. Model may be null for plugins without that option.
Response is null or `{text,tokens}`; text retains SDK content before parsing,
including malformed formats. Tokens is the SDK counter; zero means
the plugin supplied no usage. This is not a full HTTP-transport capture.

Result separately contains parsed UID → text translations only for that
`received` attempt; an earlier failure does not receive a later retry's result.
Older records have response=null because raw responses were not stored then.
They are neither reconstructed from translations nor obtained by calling the provider again.
Retention removes all three contents and sets compacted_at, preserving
attempt metadata. The 2 MiB limit sums private UTF-8 SQLite payloads before
decoding. Cross-job attempts, retired projects and missing records yield 404.
Offline tests: `test_translation_exchanges.py`.

## Dialogue rows for one batch — V38

`GET /api/v1/jobs/{id}/batches/{batch_id}?page=1&per_page=100`
requires the same administrator session. The batch must belong to that job
and have a call attempt; entries merely accepted from earlier translation
do not pretend to be newly dispatched batches. This performs neither import nor model calls.

Response includes the [batch-history](TRANSLATION_DIAGNOSTICS.md) header,
`project_id`, `rows`, `attempts`, `page`, `per_page` and `compacted_at`.
Rows contains all batch rows (at most 1000), not a dialogue page.
`page/per_page` applies only to attempt metadata: default/max
100, page 1–100000; `attempts_total` provides access to further attempts.
Attempts order from the newest number. Header `latest_attempt`
always identifies the globally latest attempt, even on older pages.

Each row: `{unit_id,speaker,character_name,source,target}`. Source is the exact
segment of the real frozen request.user after splitting input
by `::` into three parts and binding by UID. Current editor entries are not read.
Target is parser output bound by the same UID, never model-response
position. Null target means no saved result; empty string
remains distinct. Saving state explains a result not yet
applied to the editor.

New snapshots freeze raw speaker and character display name only for
an unambiguous speakers mapping after NFKC/casefold normalization. Missing
mapping, collision or narrator yields null character_name; UI may then
show raw speaker or narrator. Old snapshots preserve raw speaker
without reconstructing historical characters from today's project settings.

SQL checks 1000-row/2 MiB private UTF-8 payload limits before
decoding. Compaction yields rows=null and compacted_at; it never
reconstructs content from the current document. Batch/attempt numbers and metadata remain.
Offline results: `test_translation_batches.py`.

04.10.2026: a [10 000-job test](R02_JOB_HISTORY_RESULTS.md) passes pages,
latest, explicit results and detached terminal history with a new ID for the
same file_key. The archive variant checks all 100 pages without duplicates
or omissions. Dashboard/SDK SQL scope neither removes that evidence nor
changes public pagination. The provider is an offline example;
large real AI payloads are outside this measurement.

## Retention — M05b.3b

[JobRetention](JOB_RETENTION.md) replaces the old compactor: confirmed
scope/cutoff, atomic write and durable V18 receipt. It preserves all
receipts, manifests and counters. compacted_at distinguishes removed
payloads from a response not yet received. Page contracts are unchanged.
