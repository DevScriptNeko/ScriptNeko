# Tasks and replies

## Mentioning people in descriptions and replies

The shared new-task, description-edit, and reply composer has an @ icon and autocomplete after typing @. Search uses current project /workflow/members and excludes inactive accounts. Selection inserts a mention at the cursor; @all is a separate final option. Cursor movement closes autocomplete; IME composition cannot select a person through Enter. The server owns final recipient authorization.

Mentions are ordinary text in the same command, without mention_ids or client-declared recipients. Unicode-letter/digit/underscore usernames use @username; other names use @"Person name" with JSON escaping, such as @"fixture-member", @"Jane Doe", or @"Nick\"quoted". Matching uses Unicode casefold. Only unquoted @all addresses the group; @"all" addresses the individual account named all. Emails, escaped \\@username, doubled @@username, and fragments of unquoted hyphenated/dotted names are not mentions. Unknown mentions remain text.

The server selects only active accounts with current project access: global administrators or translator_project_access members. It neither reads nor exposes people outside that projection and ignores the sender/duplicates. CREATE reads body; replies read text; PATCH with body notifies only newly mentioned people compared with the former description. Status/checklist/priority-only changes do not mention again. Assignment and mention of the same person in one command produce one notification.

Mentions, posts, files, activity, and receipts share one task transaction. Write failure also rolls back notifications; exact operation_id retry returns the same result without another mention. Current sender authorization is rechecked on retry. Notifications use existing target_kind:"task", task_id, task links, sender, and plain title/post excerpts. Recipient feed visibility still requires current access. Parser: scriptneko.domain.mentions; evidence: tests/test_task_mentions.py (local/team).

Dialogue discussion uses the same parser/syntax with its own transaction, comment receipt, and target_kind:"entry" notifications. Both modules recognize usernames identically, including hyphens/spaces. Integration: tests/test_dialogue_discussion.py.

## Posts, files, reactions — SQLite V44, contract 5.3.0

Files belong to posts: task_attachments.comment_id=null denotes task description; comment IDs denote replies. Composite FK (task_id,comment_id) prevents linking another task's reply. Reply deletion cascades files/reactions; task deletion removes the thread. Migration retains former IDs, exact bytes, author provenance, dates, AUTOINCREMENT high-water. Older files belong to descriptions.

POST /tasks, PATCH /tasks/{id}, POST /tasks/{id}/comments accept JSON or multipart/form-data with one command field containing serialized JSON plus multiple files parts. Commands are capped at 512 KiB. Description/reply, all files, activity, and receipt commit atomically; any file/limit/write error rolls back the post. Replies may have empty text only with at least one file. Receipts include attachment_ids; fingerprints bind filename, size, SHA-256, verified MIME, order, and post owner. Retry creates no duplicate post/files. Limits: 8 MiB/file, 20 files/32 MiB total per task across all replies.

Editing atomically saves metadata/new description files under the same expected_revision. Existing attachments remain; each addition records standard attachment activity under that edit revision. There is no second upload after form save. Revision/quota/receipt-storage failure rolls back metadata/history too. Exact PATCH retry returns original attachment_ids even after later revision changes. Changed bytes/names/order under the same operation_id return 409. Forms retain files/text on failures/uncertain replies and clear only receipt-acknowledged files. Conflict reload/cancel explicitly discard forms and are disabled during active saves. JSON/multipart are representations of one command, not separate APIs.

Detail task.attachments contains description files only; each comments item contains its own attachments. Aggregate attachment listing remains an administrative API, without a separate UI box. Standalone upload accepts comment_id only within the task and only for the reply author/administrator. Upload policy/current access/sign-in are rechecked on exact retry.

GET /api/v1/projects/{project_id}/tasks/{task_id}/attachments/archive downloads only main-post files (comment_id IS NULL), excluding reply files. No queries; empty posts return 404. Current task ACL is checked before reading and download delivery. File-set changes during construction return 409. Limits: 20 files, 8 MiB each, 32 MiB original bytes. The adapter reads SQLite BLOBs in 64 KiB chunks from one read-only snapshot, verifies size/SHA-256, and builds disk-spooled ZIP with at most 1 MiB RAM buffer, never the whole package/file in memory.

ZIP names are flat, without paths/Windows devices; case-insensitive collisions receive deterministic " (2)", " (3)" suffixes. Names are capped at 180 UTF-8 bytes without splitting Unicode characters and retain normal extensions. Response: task_{task_id}_attachments.zip, application/zip, Content-Disposition:attachment, no-store, nosniff, CSP sandbox. Read/access/delivery errors close spools, as do normal completion/interruption. Evidence: tests/test_task_attachment_archive.py.

Shared PNG/JPEG/WebP/GIF decoding determines MIME. Known extensions with corrupt/different bytes fail. SVG/HTML/other files remain downloads. /attachments/{id}/thumbnail returns WebP up to 256 px; /preview returns validated originals, preserving GIF animation. Generic files return 404 for image representations; /content always forces attachment/application/octet-stream. Current authorization and bounded byte reads precede decoding outside DB transactions. Responses use no-store/nosniff/CSP sandbox. Newly validated images need no complete revalidation at preview; thumbnails use bounded regenerable cache. Historical images without MIME validate before display. Shared limits: 8192 px/edge, 16 million pixels, 100 frames, 64 million animated pixels. GIFs are local files; post content is never sent to external GIF search.

Text emoji are plain UTF-8, without HTML/executable markup. Reactions set explicit state instead of toggling:

| Route under /tasks/{id} | Command/read |
|---|---|
| POST /reactions | {reaction,operation_id} for description |
| POST /comments/{comment_id}/reactions | Same command for replies |
| GET either route | reaction, limit 1–50, offset 0–1000000 |

reaction is one of 👍 ❤️ 😂 😮 😢 😡 🎉 🙏; null removes it. Identity comes from active session accounts; guests cannot react. Reactions/receipts commit atomically without changing metadata revisions. Exact retry returns original outcomes; changed content under operation_id returns 409. task_updated emits post-commit.

Task details/replies/reaction receipts expose {reaction,count,mine,users,users_truncated}. users contains up to 50 {user_id,username}; GET paginates full lists. Names are text, never HTML. Historical people retain names; deleted accounts retain reactions with nullable user_id/persisted name. Partial UNIQUE indexes enforce one current account reaction/post. Imported origin:historical records preserve distinct people even if mapped to one account, without index collisions. Reads/imports preserve evidence; only explicit mapped-account reaction changes/removal replace all their earlier attributed reactions. package_people/package_attributions retain people history; portable packages include reply files/reactions.

Evidence: tests/test_task_posts_v3.py, tests/test_task_posts_security.py, tests/test_task_attachments_v3.py, schemas/tasks.openapi.json.

## Thread polls — SQLite V39

Tasks have immutable kind task/poll. CREATE retains command_version:2; polls add kind:"poll" and poll_options: 2–10 nonempty texts, at most 200 characters each, trimmed/unique under Unicode NFKC/casefold. Task title is the question. Kind/options cannot change after creation; description/comments/other metadata work normally. Closing polls closes neither discussion nor task status.

Details expose task.poll:null for ordinary tasks, otherwise {closed,total_votes,my_option_id,can_vote,can_manage,options:[{id,text,votes}]}. Lists expose kind only, not results/voters. Voter identities/lists are private. Percentages are votes/total_votes, zero when total_votes is zero.

| Command under /tasks/{task_id} | JSON |
|---|---|
| PUT /poll/vote | {option_id,operation_id}; null withdraws |
| PATCH /poll | {closed,expected_revision,operation_id} |

Votes belong to current active session accounts, never body user_id. Current project access also applies on exact retry. Accountless guests cannot vote; editor capability links do not grant task access. Existing task-read policy remains. Signed-in participants have one changeable/withdrawable vote while open. Thread creators/administrators can close/reopen. PATCH checks/advances metadata revision; votes do not.

Vote/closed-state changes and actor-scoped receipts share BEGIN IMMEDIATE. Concurrent close/vote transactions have defined ordering; votes after committed closure fail. Composite FK (task_id,option_id) rejects options from other polls; PK (task_id,user_id) prevents duplicate account votes. Task/project deletion cascades votes/options; account deletion removes that account's vote. Unacknowledged writes retry the same operation_id. Receipts preserve historical results after closure/deletion, but not after current access loss. Post-commit task_updated refreshes other open views; delivery failure does not change committed results.

V39 preserves older tasks/comments/revisions/receipts and assigns kind:task. Normalization adds fields only when supplied, preserving historical receipt fingerprints. One service/writer remains. Contract: schemas/tasks.openapi.json 4.1.0 at that migration. Evidence: tests/test_task_polls.py, tests/test_tasks_polls_ui.cjs.

## V3 — complete task workspace, SQLite V32–V33

V3 extends the same Tasks service/routes, not another collection/writer. Current documented OpenAPI is 5.3.0; transport uses /api/v1/projects/{project_id}/tasks, and CREATE explicitly requires command_version:2.

Additional CREATE/PATCH fields:

| Field | Contract |
|---|---|
| priority | low, normal (default), high, urgent |
| due_date | Valid YYYY-MM-DD calendar date or null |
| labels | Up to 20 nonempty labels, at most 40 characters, unique by Unicode casefold |
| progress | Integer 0–100, default zero; no booleans |
| checklist | Up to 50 {id,text,done}; unique 16–128 ASCII [A-Za-z0-9_-] IDs, text 1–200, boolean done |

PATCH also changes title/body/assigned_to/assign_everyone. All metadata changes require expected_revision/operation_id. Checklists are aggregate values replaced under CAS; their completion never changes manual progress automatically. resolved stores progress=100; explicitly supplying another progress with that status fails. Reopening retains progress until changed. Migration gives existing resolved tasks 100 without changing revisions/content/receipts.

Guests retain read/status/category capabilities; other metadata, creation/replies require sign-in. New assignments validate current membership. Self/everyone/unassigned produce no assignment notification. Assignee change, notification, activity, receipt commit together. Switching person/everyone requires a coherent assigned_to/assign_everyone pair.

Lists/details return all these fields. Lists provide bounded pages plus the seven global counts metrics below. Additional filters:

| Parameter | Values |
|---|---|
| priority | all, low, normal, high, urgent |
| assignee | all, me (personal assignment), unassigned, everyone, or positive signed64 account ID |
| label | Exact case-insensitive label up to 40 characters |
| due | all, overdue, scheduled, unscheduled |
| sort | default, newest, oldest, updated, priority, due, title |
| entry_id | Optional positive signed64 current-dialogue ID; only tasks linked to that dialogue in the accessible project |

Dialogue task markers use the same GET /tasks?entry_id=…&limit=5, including resolved tasks and independent pagination. total applies to filters/dialogue; counts remains project-wide. Missing/deleted/foreign-project dialogues return empty pages. Filtering bypasses no task ACL, searches no textual #number mentions, and exposes no tasks to editor capability-link visitors. Clients cache at most 64 small pages. Dialogue changes, realtime, and lifecycle invalidate old reads; task create/update/delete invalidate the projection. This filter originated in OpenAPI 4.2.0.

overdue means unresolved tasks due before today's UTC date. Priority sorts urgent→low; due dates earliest first/NULL last; titles use Unicode casefold. Every order has an explicit ID tiebreaker. SQL combines all filters before page reads. Boards paginate three statuses separately; they are neither another writable projection nor a first-100-task subset. Categories add translation/proofreading/testing while preserving typo/code/story/ingame/other meanings.

GET /tasks/{task_id}/activity accepts limit 1–100 (default 50), offset nonnegative or last (default), never around. Output {success,activity,total,limit,offset} is ascending by ID. Activity records include id, task_id, nullable user_id/username, action created/updated/replied, revision, changes, created_at. Changes are {field:{before,after}}; replies identify comment_id. Body changes retain 240-character previews, lengths, and SHA-256 per version, not restorable full description history. No fictional events are generated for old tasks; new activity starts with V32. Task deletion cascades activity while retaining receipts.

V32 is append-only/atomic. New defaults enter existing records; old IDs, targets, replies, receipts remain. New command fields normalize only when explicitly supplied, preserving valid historical fingerprints. There is one writer, without alternate hash/replay paths. Evidence: tests/test_tasks_v3.py plus existing Tasks/pages/replies tests.

### Task attachments

V33 adds task-scoped SQLite files. Bytes, metadata, activity, receipts share one transaction/backup boundary. They use neither folder paths, dialogue-image storage, nor a separate writer.

| Path under /tasks/{task_id} | Action |
|---|---|
| GET /attachments | Up to 20 metadata records, no bytes |
| POST /attachments | Multipart with exactly file/operation_id; current post ownership additionally permits the comment_id described above |
| DELETE /attachments/{attachment_id} | JSON {operation_id} |
| GET /attachments/{attachment_id}/content | Full-byte download |

Uploads require accounts/current project access. allow_user_uploads restricts members; administrators may upload. Uploaders/administrators delete. Any currently authorized task reader, including valid guests, may download. Reads use no historical access scope/snapshot. Foreign attachment/task/project IDs return 404; revoked access blocks exact retry. All writes require same origin/CSRF and share task_operations idempotency.

Limits: 8 MiB/file, 20 files/32 MiB/task. Bounded reads follow authorization; writer-locked totals prevent concurrent-upload quota bypass. Empty files fail. Filenames are at most 180 Unicode characters valid as UTF-8, without path separators, colon, control/formatting characters. Names determine no server path. List records: id,task_id,user_id,username,filename,size,sha256,created_at,can_delete.

Arbitrary content is an untrusted download, not implicitly an inline image. /content always uses application/octet-stream, Content-Disposition:attachment, nosniff, no-store, CSP sandbox. It neither executes HTML/SVG nor opens documents automatically. Download bytes are unchanged by image normalization. The later validated raster preview/thumbnail routes above are separate representations.

Upload/delete update task timestamps/activity, not metadata revision. Task deletion cascades BLOBs/activity; receipts remain. Exact retry can recover earlier acknowledgements after task/file deletion without treating upload as new intent or recreating removed files.

SQLite BLOB trade-offs are explicit: attachments enlarge databases/backups; deletion may not immediately shrink physical SQLite files. This is the atomic boundary for bounded working files, not a multigigabyte asset store or installation-wide quota. Monitor free space under OPERATIONS. Evidence: tests/test_task_attachments_v3.py.

M04b + R02/F30.3, 30 September 2026. [OpenAPI](../../schemas/tasks.openapi.json), [ADR 0015](../adr/0015-project-tasks.md), [ADR 0049](../adr/0049-task-pages-and-read-state.md). One Tasks service owns reads/writes; HTTP contains no independent rules/SQL.

## API and access

| Method/path under /api/v1/projects/{project_id} | Action |
|---|---|
| GET, POST /tasks | Bounded list page, creation |
| PUT /tasks/read-state | Idempotently mark tasks read for current reader |
| GET, PATCH, DELETE /tasks/{task_id} | Details, status/category/metadata, deletion |
| GET, POST /tasks/{task_id}/comments | Bounded reply page, append reply |

Durable project IDs come from Projects API/editor bootstrap. Foreign-project task/entry IDs return 404. Every read/write checks current account/project access transactionally. Administrators/members have access; active accounts may also use currently offered guest access. Guests must pass the current password gate. Password rotation/revocation blocks retries too.

Guests may read tasks/replies and update status/category as before. Creation/replies require sign-in. Only authors/administrators delete; can_delete is current-reader-derived and enforced by services as well as UI. Assignments require active project members/administrators; assign_everyone:true excludes assigned_to.

Writes require same origin/CSRF. Native/plugins should not impersonate browser sessions; this stage added neither task SDK permission nor another plugin hook. Application code may call the same service with an actual Actor, retaining authorization.

## Validation and context

Titles are nonempty up to 300 characters; body up to 100 000; replies nonempty up to 10 000, except the file-only reply case above. Limits apply before trimming. Status: todo/in_progress/resolved. Categories: typo/code/story/ingame/other/translation/proofreading/testing. Unknown fields, incorrect types, missing required fields return 400. Numeric IDs/revisions reject booleans/strings; IDs use positive signed64. Text must encode as UTF-8; unpaired JSON surrogates fail before hashing/writing.

CREATE requires command_version:2. Optional document_id/entry_id provide context; entry_id requires an explicit document and matching current-project ownership. file_key/unit_id are derived labels, never command fields. Known empty documents and context-free tasks are valid. Missing historical targets never fabricate documents/entries.

## Transactions, versioning, retry

Create/reply/PATCH/DELETE require operation_id: 16–128 ASCII [A-Za-z0-9_-]. task_operations binds tokens to actor/project/task/operation/normalized payload. Identical retries return earlier results; changed payloads return 409 operation_conflict. Actor tokens share a namespace across operation types in this module.

PATCH updates V3 metadata described above. PATCH/DELETE require read expected_revision. Mismatches return 409 conflict; UI displays errors/current state without automatic overwrite. Successful PATCH increments once even for identical values. New/migrated tasks start at revision zero. Replies update updated_at, not metadata revision, permitting independent concurrent replies.

Inline-row edits use the same PATCH/CAS/receipt as detail forms. expected_revision comes from the loaded row; operation_id is generated once per intended change. Assignment pairs remain coherent. No alternate endpoint bypasses revisions.

Unacknowledged writes retain exact payload, original expected_revision, immutable operation_id. Explicit Retry save checks that same command. List refresh cannot substitute base revision or generate automatic-retry tokens. Confirmed conflicts require current reads and deliberately renewed intent under new tokens. Changed data under old tokens returns operation_conflict, not overwrite. New reads/filters/pages do not prove prior write success.

```js
const url = `/api/v1/projects/${projectId}/tasks/${task.id}`;
const change = {
  status: 'resolved', expected_revision: task.revision,
  operation_id: scriptNekoApi.operationId()
};
await scriptNekoApi.request(url, {method: 'PATCH', json: change});
// For uncertain outcomes, manually retry the identical change/token.
```

Authorization, write, assignment notification, receipt share one transaction; SQLite/commit failure rolls back everything. Concurrent retries create one record. Assigning another person creates one notification; self/everyone/unassigned do not. Replies do not create separate automatic assignment notifications; explicit mentions follow the first section.

Project authorization precedes receipt lookup, which precedes current-task lookup. Lost DELETE/reply acknowledgements can therefore be recovered after task deletion. Replay proves earlier writes, not current existence. New operations on deleted IDs return 404. Deletion cascades replies without removing receipts/notifications.

Post-commit task_created/task_updated/task_deleted/task_comment_added events hint current-state reads without guaranteed delivery. Publication failures are logged, not turned into HTTP write failures. This stage added no task outbox; reopening reads DB. Retry emits no duplicate signal.

## UI, links, limits

editor-tasks.js receives the v1 client and a separate entry-search callback. Detail revisions are independent of refreshing lists. Reopening invalidates stale responses; old writes cannot clear new-window drafts. Parallel submit is blocked; errors retain text. Tokens live in tab memory until success/payload change, without durable draft/retry after tab restart. After uncertain writes/reload, read tasks/replies before submitting under a new token.

Assignment notifications contain task_id and open the right task even without dialogue context. /editor/{folder}/?task={id} supports other projects/reentry. Old NULL-task_id notifications retain entry links. Deleted tasks show read errors.

Lists render selected bounded summary pages; servers own filters/global counters. Replies are ascending-ID pages, initially the last page, under F30.3 below. Read errors are displayed rather than disguised as empty results.

Statuses: 400 validation; 401 no available session/guest; 403 permission/sign-in/CSRF/origin; 404 absent/foreign project/task/entry; 409 token/revision conflict; 413 oversized read-state request; 503 database unavailable. Raw SQLite exceptions never enter HTTP responses.

## Migration and ownership

Historical V7 adds translator_tasks.revision, nullable translator_editor_notifications.task_id, task_operations, preserving IDs/content/authors/replies/notifications. Receipts have no task FK/automatic retention and belong in backups. V7 notification task_id was textual evidence; V29 separates immutable snapshots/nullable live FKs.

## K07d — current identity and historical context

V29 stores project_id FK and optional live document_id/entry_id FKs. Target deletion nulls live FKs without changing task revisions/timestamps. Private immutable context_snapshot retains original IDs/location with closed keys version(1), project_id, folder, document_id, entry_id, file_key, unit_id. It is neither public projection nor another current target model. Project/snapshot cannot be swapped; deleted targets cannot automatically reattach. Detail/summary return project_id, nullable document_id/entry_id, current derived labels, never private snapshots.

Historical task_operations bytes remain unchanged. Former CREATE hashes included folder-location fields; results did not contain original commands. Current tasks cannot safely reconstruct them, nor can SHA-256 be reversed. CREATE without version 2 returns unsupported_command without legacy writers/alternate hashes. Reusing old tokens in new CREATE cannot bypass historical fingerprints. UPDATE/reply/DELETE retain original hashing and current authorization → receipt → live target order.

Version-2 clients use separate in-memory CREATE draft scopes. Old/unknown contexts retain visible title/body but block sending. Users inspect tasks and explicitly begin new intent after reconciling uncertain writes. No automatic migration/resubmission of old commands occurs. Tasks have no durable draft journal; reload is not recovery and tab restart cannot promise draft restoration.

- services/tasks.py: rules and authorization/receipt/write ordering.
- adapters/persistence/tasks.py: SQL repository/TasksWork.
- adapters/http/tasks.py: HTTP; project_session.py: shared task/dialogue-discussion session/error mapping.
- bootstrap/factory.py: runtime.tasks composition/realtime publisher.
- static/editor-tasks.js: private list/window/retry state.

Removed: former /editor/{folder}/api/tasks, /{id}/status, /{id}/category, /{id}, /{id}/comments and db_mysql facades. No aliases. External clients must use v1 with required tokens/revisions; SDK/theme DOM versions remain unchanged.

Before upgrade, stop writes, make consistent backups, and test copies under [Operations](../OPERATIONS.md). At the V33 checkpoint, code supporting at most V31 refused V33; current requirements follow the migration registry, including later task extensions. Downgrade restores matching code/data backups, never edits ledger entries. This historical work batch did not migrate the private instance.

Evidence: test_tasks.py (local/team/schema/ACL/retry/rollback/conflict), test_migrations.py (V6→V7/interrupted DDL/data/backup), test_tasks_ui.cjs (mobile light/dark, filters/categories/delete, lost/late replies, member links), existing frontend tests. Results: [E11](E11_RESULTS.md). Physical phones, clean installations, other M04–M06 areas remain separate acceptance scopes.

## Lists and mobile (R02/F30.1–F30.2)

Lists default to 20 rows; page-size selection offers 10/20/50, with a 50-row UI cap. Boards independently load ten tasks per column regardless of list size. List navigation has first/previous/next/last buttons. #tasks-summary renders project-wide counts; filters/pages do not change its scope. details#tasks-summary-disclosure collapses metrics. The controller saves tasks-summary-collapsed through account/project preferences without API mutation; refresh/filters/return preserve it.

Counters show filtered results and all tasks. Title/body search covers the whole database project regardless of page. Status/category/text filters combine; changing filters resets to page one. Refresh retains filters; disappearing final pages clamp to existing pages. Page numbers stay in range.

Optional theme #tasks-refresh-btn is handled by the host controller. Loading is explicit and blocks repeated refresh clicks. Errors remove stale cards/badges and offer retry in #tasks-pagination; changing filters does not hide errors. Older GETs cannot overwrite newer results; filters apply to the latest list even after background refresh.

Opening UI details marks tasks through separate PUT; list/detail GETs never write read state. Markers mean ever opened, without becoming unread after status/reply changes. The server is authoritative; local Set holds only current-page state. Write errors show messages and another opening safely retries.

Neko supplies native filter buttons, Tab/Enter/Space cards, navigation labels, 44 px page buttons. Card titles occupy at most three lines; full text remains accessible names/details. Long/literal names cannot expand mobile panels. Required DOM/API versions remain; older themes without Refresh still read when opened/after events.

test_tasks_list_ui.cjs uses 1205 actual tasks in a separate fixture database: pages 1/121, last page, complete details, read state, combined filters, body search, empty results, metadata changes/page disappearance, 503/retry, delayed GET after new writes. Chromium/Firefox/WebKit, 320/844 px, light/dark. This accepts that fixture functionally, not maximum-scale performance/physical phones. Details: [Progress](../implementation/PROGRESS.md).

## Bounded list reads — Tasks OpenAPI 5.3.0

GET /tasks accepts these base parameters plus V3 filters above. Each parameter appears at most once:

| Parameter | Default | Range |
|---|---|---|
| limit | 50 | ASCII integer 1–100 |
| offset | 0 | ASCII integer 0–1 000 000 |
| status | all | all, todo, in_progress, resolved, unread |
| category | all | all, typo, code, story, ingame, other, translation, proofreading, testing |
| q | empty | Up to 300 UTF-8 characters before trimming |

Filters combine with AND. q is a literal title OR body substring with Unicode casefold on both sides; percent/underscore are not wildcards. This scans SQLite text without full-text indexing or scalability claims. Historical empty categories count as other. unread includes every task without this reader's marker regardless of assignment.

Response: {success,tasks,total,counts,limit,offset}. tasks contains summaries only, without body/project_folder, with is_seen/current can_delete. Detail GET supplies full body. Reply counts are computed only for returned rows. total is filtered count; counts describes the entire currently accessible project with exactly seven required fields:

| counts field | Type/meaning |
|---|---|
| total | integer ≥0; all project tasks |
| open_count | integer ≥0; todo_count + in_progress_count |
| relevant_unread | integer ≥0; unopened tasks assigned to everyone/current account, including resolved |
| todo_count | integer ≥0; todo status |
| in_progress_count | integer ≥0; in_progress status |
| resolved_count | integer ≥0; resolved status |
| average_progress | integer 0–100; arithmetic mean of manual progress, half-up rounding; zero for empty projects |

Three status counts sum to counts.total; paused is not a task status. Average progress comes from neither checklists nor file translation. TasksRepository.counts owns SQL aggregation; Tasks checks current ACL before reading. Table filters, entry_id, sorting, pagination never change global metrics. relevant_unread remains personal to accounts/guest sessions and controls badge emphasis; open_count supplies the number. Empty projects return all zeroes. UI never derives global counts from visible rows. Evidence: tests/test_task_counts.py and counts cases in tests/test_task_pages.py.

Default sorting: unresolved before resolved, then created_at/ID descending. Offsets past the last page clamp to its start; empty results return zero offset. Authorization/counters/rows share one read transaction. Separate page requests are not durable snapshots; concurrent additions/deletions/status changes can shift rows.

```js
const query = new URLSearchParams({limit: '10', offset: '0', status: 'unread', q: 'dialog'});
const page = await scriptNekoApi.request(`/api/v1/projects/${projectId}/tasks?${query}`);
// Render page.tasks; navigate using page.total / page.limit.
// Global badge: page.counts, never page.tasks.length.
```

This changes collection contracts without an unbounded-read alias. Routes remain API v1; Tasks document version is 5.3.0. Version 2.0.0 introduced task pages, 3.0.0 reply pages, 4.0.0 the V3 workspace, 5.3.0 expanded project metrics. External consumers must paginate/read descriptions through details. Host JS migrated in the same stage; SDK/required theme DOM remain unchanged.

## Durable read state and V19 migration

V19 adds task_reads(actor_key,task_id) and read/list indexes. Existing tasks, descriptions, revisions, replies, receipts stay unchanged. Task FK cascades its markers. Accounts share read state across sessions (user:<id>); guests use their own session identity (guest:<hash CSRF>). Guest-session expiry/change starts a new read identity. Markers have no separate retention and belong to DB backups; they are neither activity history nor access grants.

PUT /tasks/read-state accepts exactly {task_ids:[...]}, 1–500 positive signed64 IDs. Middleware sets the 32 KiB body limit before parsing. No query/reader identity is accepted. Current access/origin/CSRF are checked; unknown/deleted/foreign-project IDs are ignored without disclosure. The transaction adds only current-actor markers. {success:true} may safely be retried after lost replies: marking is monotonic, needs no operation_id, changes neither task revision/time nor realtime events. Other account sessions see it on their next refresh.

K06c (2 October 2026): controllers read only current-actor server state. Historical editor_task_seen_<folder>_<id>=1 records lack verified owner/installation and are not adopted during list load. They remain untouched; their presence/localStorage errors neither block lists nor mark read. Detail opening explicitly acknowledges the specific task through this API. New clients write no browser task markers. Existing DB markers remain actor data; earlier provenance is neither guessed nor deleted.

Tests: test_task_pages.py local/team (limits, Unicode/literal filters, global metrics, account/guest isolation, ACL/CSRF/origin, rollback/retry), test_migrations.py V18→V19, test_tasks_list_ui.cjs (1205 tasks, no adoption of 501 historical markers, lost acknowledgements, reload state, bounded HTTP). Results: [Progress](../implementation/PROGRESS.md).

## Reply pages (R02/F30.3)

GET /tasks/{task_id}/comments replaces former unbounded reads. It accepts only limit, offset, around, each once. limit is ASCII 1–100, default 50. offset is nonnegative signed64 or last (default). around is positive signed64 comment ID and excludes explicit offset. Response: {success,comments,total,limit,offset}; offset is numeric, comments retain former fields/full body, ordered ascending by ID. There is no second whole-thread route. External clients must paginate and honor returned offset/total.

last returns the final aligned page: 203 replies with limit20 yields offset200/three rows. Out-of-range offsets clamp; empty threads return total0/offset0/comments[]. around locates the page containing that reply; foreign-task/missing IDs return 404. Current project ACL/task ownership apply. Authorization/task read/ID position/count/rows share one transaction; separate page requests are not frozen snapshots.

Example after writing/recovering an acknowledgement:

```js
const saved = await scriptNekoApi.request(`/api/v1/projects/${projectId}/tasks/${taskId}/comments`, {
  method: 'POST', json: {text: draft, operation_id: token}
});
if (saved.success) {
  const query = new URLSearchParams({limit: '20', around: String(saved.comment_id)});
  const page = await scriptNekoApi.request(`/api/v1/projects/${projectId}/tasks/${taskId}/comments?${query}`);
}
```

Do not automatically select the last page after retry; many replies may have arrived since the original write. Receipts return the same comment_id; around reveals the actual saved reply without duplicate POST. Successful POST followed by failed GET means saving succeeded: retry reading, not message creation. POST/receipt/permission contracts remain unchanged. This paging stage retained SQLite V19 and used existing (task_id,id) indexes.

The controller fetches/renders at most 20 replies. Opening/Last follows the thread end through refresh/realtime. Selected older pages retain offsets even after status/category changes. After POST, around opens/focuses the saved reply; later refreshes retain that page. Drafts survive errors, page changes, refresh. One-page navigation is hidden. Views show neither a reply-range counter nor manual Refresh; existing events/lifecycle update them. Read errors offer text Retry.

New task openings create new form lifetimes; prior-window replies cannot overwrite them. GET errors show a message/Retry. During loading, old cards may remain, aria-busy announces updates, and buttons disable. After keyboard pagination, focus returns to the proper enabled control unless the user moved to the form.

After reply save, automatic scrolling requires Discussion still active and no newer interaction. This is checked after GET: newer drafts, manual scrolling, tab changes cannot be interrupted by delayed acknowledgements. Explicit page/comment-link choices still scroll to selected entries.

The controller creates .tasks-comments-pagination beside existing #tasks-comments-list; required theme DOM/SDK remain unchanged. Neko provides 44 px mobile buttons and long-word wrapping. Descriptions/replies have natural height and scroll with the whole task page, including long text, without separate vertical scroll areas. Keyboard access remains. Data renders literally; description #ID links expose keyboard button roles. Full content is not truncated.

Evidence: test_task_replies.py (local/team, 205 large replies, bounds/clamp/around/ACL/guest/foreign IDs/concurrent writes), test_task_replies_ui.cjs (203 replies, approximately 80 000-character description, long replies, pages/refresh, older-page realtime, keyboard, mobile light/dark, 503/retry, late GET/lost ACK after 22 more replies). See [Progress](../implementation/PROGRESS.md). Physical phone keyboards, screen readers, sustained load require separate acceptance; row limits are not database benchmarks.

## Opening from notifications (R02/F31.1)

The bell opens tasks in current/other projects even without dialogue context/files. Creation policy/acknowledgement ordering: [Notifications](NOTIFICATIONS.md#opening-a-task-r02f311).

Internal renderTaskDetail, also through openTaskDetail, returns true after display, false for absent tasks/read errors, and undefined when superseded by another view/newer read. Callers must not treat cancellation as opening failure. The same generation checks follow detail GET, read-state writes, and reply loading. This is a client-internal contract, without HTTP/SDK/theme-DOM changes.
