# Frontend and HTTP client

E08, 20.09.2026. The host supplies behavior; the theme supplies HTML/CSS. No
bundler/framework is required. Browser dependencies remain pinned
in package.json/pnpm-lock.yaml. Running the application does not require Node.

## Where to change code

| Area | Owner |
|---|---|
| JSON HTTP, errors, timeout, abort | `static/api-client.js` |
| Host-client initialization and form CSRF | `static/request-security.js` |
| Focus, Escape, modal scrolling; submit/options/message | `static/ui-components.js` |
| Dialogue selection, navigation, autosave, response validity | `static/dialogue-controller.js` |
| Drafts, revisions, identical operation retry | `static/edit-drafts.js` |
| TM/AI suggestions and application | `static/dialogue-suggestions.js` |
| Tasks and replies | `static/editor-tasks.js` |
| Entry comments/history | `static/editor-comments.js` |
| Glossary, highlighting, pagination | `static/editor-glossary.js` |
| Presence subscriptions, ACK, ordering/reconnect | `static/presence-client.js`, [PRESENCE](PRESENCE.md) |
| Editor composition, canonical navigation and public theme API 4 | Closed IIFE `static/dialogue-editor.js` |
| Entry writes, conflicts, locks; rendering/transient effects | `static/editor-editing.js`, `static/editor-entry-view.js` |
| Files, search, workflow and file groups | `static/editor-files.js`, `static/editor-search.js`, `static/editor-workflow.js`, `static/editor-file-groups.js` |
| Import and media | `static/editor-imports.js`, `static/editor-media.js` |
| Realtime, presence view and chat | `static/editor-realtime.js`, `static/editor-presence-view.js`, `static/editor-chat.js` |
| Browser-local hook: WebSocket, index/text matching | `static/editor-hook.js` |
| Browser-overlay window, geometry/resources | `static/editor-overlay.js` |
| Pairing, native action and launcher generators | `static/editor-devices.js` |
| Font, spellcheck, focus, tabs, tags, account menu/toast | `static/editor-preferences.js` |
| Global panel and prompt presets | `static/global-settings.js` |
| Plugin/theme settings | `static/plugin-settings.js`, `static/appearance-settings.js` |
| Public plugin JS SDK | `static/plugin-host.js`, [PLUGIN_SDK](PLUGIN_SDK.md) |
| Dashboard, projects, queue, logs/accounts | `static/script.js`, `static/dashboard-summary.js` |
| Project/recipe wizard | `static/script2.js`, `static/editor.js` |
| Loose-source selection and import-retry identity | `static/project-intake.js`, `docs/project-intake.d.ts` |
| Game-recipe detection and native import | `static/game-assets.js`, `docs/game-assets.d.ts` |
| Streaming local file SHA-256 | `static/game-assets-detection-worker.js`, pinned `static/sha256.min.js` |
| Project tree and review | `static/advanced_features.js` |
| Translator view/summary | `static/translator-view.js`, `static/translator-summary.js` |
| Guest entry and statistics | `static/editor-access.js`, `static/editor-stats.js` |
| Mobile: element movement, drawers, touch | `static/editor-mobile.js` |

Only users select the dialogue-resource tab through the preferences
owner. `editor_resource_tab` uses existing account/project-scoped
storage; it is read at startup, not
on every dialogue, language change or view resume. Focus mode
preserves selection. A hidden/unknown tab does not replace the active one.
`editor-glossary.js` maintains the all-terms resource browser
and main glossary screen on one client snapshot. Dialogue reads
update only match indicators, not tab, search,
selection or scroll. Search covers term, translation and notes;
the DOM list is limited to 50 items per page.

Panel collapse is saved in `editor_files_collapsed` and
`editor_resources_collapsed` within the same account/project scope.
Preferences control existing nodes through `hidden` and workspace classes;
they neither unmount controllers nor reset drafts/resource tabs.
Saved file collapse applies only above 1024 px;
the matchMedia listener belongs to lifecycle and preserves the preference on
return from mobile. A focused field being hidden yields focus to the
expand button. Expanding again does not switch tabs.

R02/F12.1: the shared review-comment controller in `static/script.js` serves
dashboard/translator. It creates navigation at review-comments, fetches
20-item pages and global total. Refresh preserves an older page; DELETE clamps
offset; POST/receipt selects around. A deleted anchor causes one
last read with a message. Draft/write state is per entry; view/GET generations
reject late responses, including page changes after A→B→A. It adds no
DOM 2 requirement or script. [Contract](REVIEW_DISCUSSION.md).
R02/F12.2: Neko shares review-modal.html between dashboard/translator;
advanced_features assigns row labels/roles while the theme stacks cells
vertically on mobile. Writes, drafts and discussion controllers stay shared.

`script.js`, `script2.js`, `editor.js`, `advanced_features.js` remain
entry points for earlier API 4 themes. `editor.js` is the **recipe** wizard,
not the dialogue editor. Do not copy these libraries into themes.

`templates/runtime/editor_4.html` is a loading adapter: `application/json`
bootstrap plus external host files in a defined order.
The server serializes through Jinja `tojson`, not text concatenated into JS code.
Other large page scripts are external resources too. Small
pre-first-render theme-setting snippets and compatible GTR_USER/FOLDER
remain part of the page adapter.

Themes use `window.ScriptNekoEditor.version === 4` and frozen
`ScriptNekoEditor.actions`. Selection, drafts, command clients and private helpers
are not global APIs. Explicit action signatures are described in
[editor-theme-api.d.ts](../editor-theme-api.d.ts); DOM requirements/migration in
[APPEARANCE](../APPEARANCE.md). State, small-port and module-cleanup ownership
is described in [EDITOR_OWNERSHIP](EDITOR_OWNERSHIP.md). Every action is deactivated
by page lifecycle; resume does not repeat unresolved commands.

M04a: `editor-comments.js` receives a `/api/v1/projects/{id}` client.
Host bootstrap passes `PROJECT_ID` to every authorized user,
including guests. `projectApi` handles `/entries/{id}/comments`, `/history`
and `/activity`; old `/editor/{folder}` counterparts were removed.
Comment tokens remain in tab memory for manual retry; double
submit is blocked and read errors are visible. [Contract](DIALOGUE_DISCUSSION.md)
and [OpenAPI](../../schemas/dialogue-discussion.openapi.json).

R02/F29.1: comments have 20-item pages, newest by default; after POST/receipt,
the page around the saved ID is selected. Badge uses global metadata. Read
state remains local: ID rather than date, conservative adoption of old
UTC/ISO markers. Drafts are per dialogue in tab memory. comments-view
generation covers opening lifetime; comments covers only one GET;
old ACK after A→B→A is also rejected. Navigation is created at comments-list,
without a new required ID or DOM-contract change. History remains limited to 20.

M04b: `editor-tasks.js` uses the same v1 client, retaining a separate
entry-lookup callback. Opening details reads the task with
revision/can_delete. Status/category/deletion are conditional; every
task/reply mutation has an operation token. R02/F30.2: the list fetches
summary pages with filters/global counters. The server holds read
markers; idempotent read-state PUT needs no token. The controller
imports old localStorage keys in batches up to 500 with retry. F30.3 bounds
replies to 20 per page, newest by default; after POST/receipt it selects
the own comment_id page. Navigation is created at existing tasks-comments-list,
without another required theme node. Window/read generations reject late
results. Notifications with task_id and `?task=` query open tasks even
without dialogue context. R02/F31.1: a canceled detail read returns undefined,
distinguishing it from error (false) and success (true); Notifications reports no
error over a new task after a late response. [Contract and limits](TASKS.md),
[OpenAPI](../../schemas/tasks.openapi.json). Superseded old HTTP was removed.

M04c: settings/sidebar description uses `projectApi('/info')`.
Forms PATCH with their opening revision; sidebar reads do not
change it. Conflict retains draft and an explicit load-saved-description
(replace-draft) button with PL/EN labels. Repeating
an identical value is idempotent. [PROJECT_INFO](PROJECT_INFO.md),
[OpenAPI](../../schemas/project-info.openapi.json).

## Calling the API

`pnpm test:types` checks public declarations, actual quality/workbench browser
examples and positive/negative HTTP/SDK uses in
`tests/types/public-sdk.ts`. TypeScript is a pinned development tool;
`strict`, `checkJs` and `noEmit` add no application-start build.
`tsconfig.boundaries.json` has an explicit file list. Checking does not yet cover
the entire legacy frontend; add new editor ports to that list.
Mechanism: [checkJs](https://www.typescriptlang.org/tsconfig/checkJs.html)
and [noEmit](https://www.typescriptlang.org/tsconfig/noEmit.html).

Types: [frontend-sdk.d.ts](../frontend-sdk.d.ts). HTTP contracts:
[frontend.openapi.json](../../schemas/frontend.openapi.json),
[projects.openapi.json](../../schemas/projects.openapi.json),
[jobs.openapi.json](../../schemas/jobs.openapi.json) and
[dashboard.openapi.json](../../schemas/dashboard.openapi.json).
The wizard uses Projects API: POST `/imports`, finalization by ID;
[import/retry lifecycle](PROJECT_IMPORTS.md). Configuration/samples use
[project-configuration.openapi.json](../../schemas/project-configuration.openapi.json);
[revisions, PATCH and migration](PROJECT_CONFIGURATION.md). `templates` and
`engine` replaced `current_templates`/`current_engine`. The panel preserves read
revision throughout editing; the wizard persists it with its draft.
Dashboard and post-restart readiness use `/api/v1/dashboard`; old `/status`
was removed. Data scope/ACL: [DASHBOARD](DASHBOARD.md).
The first document covers extracted browser entry points; it does not declare
old device endpoints as a new public SDK. Remaining-adapter inventory:
[FEATURE_MATRIX](FEATURE_MATRIX.md).

```js
const abort = new AbortController();
try {
    const data = await window.scriptNekoApi.request(
        `/api/v1/projects/${encodeURIComponent(projectId)}/translation-memory/suggestions`,
        {json: {source: fullSource}, signal: abort.signal}
    );
    // Also check that the selected entry is still current before rendering data.suggestions.
} catch (error) {
    if (error.code !== 'aborted') showMessage(error.message);
}
```

`request()` returns JSON or throws `ApiError`. `result()` adapts existing
controllers that check `success`; it also returns safe
`error`, `code`, `current`, `uncertain` and `request_id`. `request()` retains
older successes without `success`, such as configuration reads. It rejects HTTP errors,
`success:false` even with HTTP 200, HTML and invalid JSON. New controllers
should use these methods instead of duplicating fetch/json/catch.

Projects API membership operations return 204. Use explicit
`{method: 'PUT', responseType: 'empty'}` (or DELETE): `request()` returns
`null` only after 204 and rejects other successes as invalid responses.
JSON errors still become `ApiError`; CSRF, timeout and prohibition of
automatic retry remain active. Default `json` mode does not accept
empty responses. In `empty` mode, `result()` returns null or `ApiFailure`;
do not check a `success` field to acknowledge the operation then.

The default 30 s timeout includes body reading. AI/plugin actions have 120 s.
`timeoutMs:0` disables the limit; use only for deliberately long flows.
An AbortSignal cancels client waiting. **It does not undo commit,
external webhooks or provider costs.** There is no automatic retry.

The JSON client requires same-origin and rejects redirects. It takes CSRF
from current meta and adds it to POST/PUT/PATCH/DELETE. It logs neither text
nor secrets. `X-Request-ID` identifies one attempt and is
regenerated; the server accepts 8–64 `[A-Za-z0-9_-]` characters or generates
its own ID, also returning it on CSRF rejection.

`operation_id` identifies a **write operation**, not a network request.
Keep it with the complete body until acknowledgement. Network errors, timeout, abort,
HTML/invalid JSON and HTTP 5xx have `uncertain:true`: the operation may have been
saved. EditDrafts then retains the old request despite further typing
and page reload. A 409 conflict supplies `current`; version choice is
explicit. Do not automatically replace an old draft's revision with the latest server revision.

`raw()` preserves Response, Request, FormData, signal and keepalive.
It is explicit binary transport; callers define timeout and check
response. Cross-origin it adds neither CSRF nor request ID. For JSON, use
`request()` or `result()` for shared error/timeout handling.
`request-security.js` creates `window.scriptNekoApi` and supplies CSRF for POST
forms. **It does not replace `window.fetch`.** Dependence on the former replacement was removed
on 01.10.2026 from all owned consumers while consolidating the unreleased
contract. Native fetch/XMLHttpRequest needs its own headers; extensions
should use the public SDK. [Foundations audit](FOUNDATIONS_AUDIT.md).

## State and module boundaries

State owners, ports, cleanup and acceptance at this checkpoint:
[EDITOR_OWNERSHIP](EDITOR_OWNERSHIP.md). R1–R4 are extracted from composition;
R5 moves writes/conflict/lock to `editor-editing.js`, rendering/transient
effects to `editor-entry-view.js`. Modules have strict/checkJS/noEmit and negative
contracts. Composition still coordinates canonical selection and R6 areas.

`DialogueController` knows neither DOM/Jinja/Flask. It accepts `drafts`, `send`,
optional scheduler/cancel and delay. `beginFile/acceptFile` protect against
late loading. `select/adjacent` provide normal/filtered navigation.
`input` saves a draft and schedules debounce; `save` updates the correct entry
without rolling back newer revisions. The view decides whether current textarea
text matches the acknowledged write.

`task(name)` binds a response to a specific selection/file. A new operation
in the same category or selection change cancels its predecessor. `isCurrent()`
remains required: mocks, transport or server can finish despite
cancellation. This covers TM, AI, comments, history and attachments. Old suggestion
buttons also check currentness on click.

Dialogue AI uses `/api/v1/projects/{project_id}/translation-suggestions`
through injected `aiApi`; it sends `source` and provider selection. Waiting
blocks another submit. Results change no draft until explicitly applied.
There is no automatic retry: another request may charge again,
and AbortSignal does not guarantee provider interruption. [Contract](DIALOGUE_TRANSLATION.md).


Tasks/comments/glossary/global-settings modules are factories with explicit
dependencies; form/filter state stays in closures. Entrypoint composition
exposes names used by existing inline handlers.
They are not public plugin APIs. New extensions use `window.ScriptNeko`,
`host.action/on/mount/onDispose`, not `dialogue`, `api` or Neko DOM elements.
Other old-panel state lives in their entrypoints; we do not create
another state copy or a new global store per button.

### Foundations refactor (04–05.10.2026, in progress at this checkpoint)

The map below documents the migration contract. Most owners already have
the modules listed above; device actions, mobile and consumer
consolidation still require R6 at this checkpoint. Individual acceptance results are in
[FOUNDATIONS_IMPLEMENTATION_PROGRESS.md](FOUNDATIONS_IMPLEMENTATION_PROGRESS.md).
Historical AST analysis collected 524 program-level bindings and 120 resource-creation/
handling sites. Text matches in 122 files form a review list,
not public-API evidence. Detailed artifact:
`editor_lexical_inventory.json` (private local audit artifact).

| Target owner | State moving into its closure | Other-owner ports / cleanup |
|---|---|---|
| Chat | Per-user/group windows, dock order, active conversation, separate drafts/history/read-state, chatCommands/client, contact cache/group-form generations | Project/account APIs keep separate scopes; one transport/receipt client; nonmodal windows, explicit receive/connect/disconnect, cleanup and late-history protection |
| Realtime | editorSocket, PresenceClient, presenceUsers, account subscription/stream/generation/versions, presence menu | One transport; direct chat/tasks/notifications/entry updates/catalog/hook ports; off every handler, close menu/disconnect at runtime end |
| Files | _allFiles, filesRequest, catalog availability, status/mine filters | Returns catalog/refreshes view; lifecycle owns native select/counters; DialogueController owns selection; no draft changes; pending startup is a composition callback |
| Search | appliedFilters, draft controls, _advFilter*, counter cache/generation/debounce, queueMode, searchQuery/scope/snapshot/offset/total/error/loading/generation, searchQueuePending | Apply approves a draft; refresh/retry/presence/resume use applied snapshot. QueryClient, read selection/catalog/presence, navigate; lifetime/generation protect late responses/clicks; no counter polling |
| Workflow / assignment | pipelineWrites, workflowAttempts, _projectUsers, assignmentSnapshot/generation/close handler/trigger | Entry commands through EntryEdits, file commands through existing API; explicit catalog refresh; remove open-menu click/key listeners |
| File groups | allGroups, sidebar request/groupsForm | File groups own revision/pending form; no chat-group state; late reads/writes do not replace a newer form |
| Imports | pendingImportFiles, reviewGeneration/session, syncRun | Preview/apply/sync through existing API; catalog refresh/selection notification; closure does not delete unresolved intent |
| Editing / entry view | Displayed-entry baseline, save/metadata observations, conflict/lock form; rendering, tags, caret, counters/keyboard | One Dialogue/Drafts/EntryEdits; readonly entry ports; receipt data reconciles outside view, resume observes without uncertain replay; dialog/retry/timer resources detach/rebind |
| Overlay | PiP request/window or one standalone frame, save/resize/autostart timers, geometry interval/window control | `editor-overlay.js`: readonly selection/bound entry, prepare/save through existing Editing; canonical OverlayWindowClient, owned listeners/pointer capture; suspend/resume/dispose and exact-frame guard, without own Drafts/store/writer |
| Hook | One browser-local WebSocket, owned reconnect/index/message/yield timers, history/dedup, immutable index/forms/private maps, latest text/backpressure, match options | `editor-hook.js`: readonly HookEntry, opaque navigation ticket/coordinator navigate; invalidate before off/close, fresh index/one socket after suspend; no Dialogue/Drafts/EntryEdits access |
| Media | attachments/entry/gallery; draw session/tool/history/attempt/pending/generation; avatar cache/IDs/revision/requests/uploads | Selection lifetime and separate project-avatar lifetime; late uploads do not change a new entry, but server writes are not undone |
| Download / device actions | editorDownloadPending, localDeviceActionPending | Current project ID/scope; existing exports/credentials/launcher APIs; waiting creates no new intent |
| Project tools | History state/navigation, info generations/revision/write, features/guest snapshots/writes, tunnel timer/status/request, stats request | Separate subpanel scopes; process client stays global; close/dispose stops polling/invalidates read callbacks |

Bootstrap first creates canonical clients/owners, then binds controls,
and only finally starts async startup/deep-link handling. Callbacks
pass operations or detached snapshots, not arbitrary mutable
whole-runtime objects. Shared DOM/formatting helpers are allowed only
for actually shared rules, without an event bus/new framework.

Neko/host templates, editor-mobile and inline-handler consumers move to
the correct owner's binding in the same wave. Private-global tests
move to DOM/HTTP or standalone controlled fixtures, without production
runtime-inspection APIs. Preserved public SDK/DOM/events listed above
stay canonical. Dispose does not delete durable pending intent; persisted
pagehide requires suspend/resume, and window closure has its own cleanup.

## Forms, popups and overlay

Notifications use GET/PUT `/api/v1/notifications` with the session account.
The panel fetches 10 records at a time with signed older-page cursors and loading
on scroll. Account events from one Realtime transport invalidate reads;
there is no separate periodic bell poll.
The client retains a signed snapshot for unresolved mark-all even
after closing/reopening the panel. List refresh does not expand that intent
to new records. Acknowledgement finishes the intent; the next click is a new operation.
There is neither automatic retry nor recovery after tab reload.
Without a valid snapshot, mark-all is disabled. [Contract](NOTIFICATIONS.md).

`ScriptNekoUI.submit(container, action)` blocks concurrent submission of the same
form and restores buttons in finally. `options()` creates text
options; `message()` uses textContent and status/alert roles. Ordinary HTML select
stays native: keyboard, touch and screen-reader support without a custom combobox.

Shared modal handling restores focus, closes through the existing button
(and its cleanup), traps Tab and locks background scrolling. The observer
checks only surface styles/classes, not the translation-text subtree.
Editor mobile retains one existing drawer/inert coordinator;
desktop/dashboard use ui-components. Native `<dialog>` retains its
top layer and is not intercepted by the older-modal coordinator.

R02/F20.1: when entering a nested popup, the mobile coordinator remembers
the parent panel's trigger. On return it releases inert first, then
restores focus; after node replacement it can find the trigger by stable ID.
File assignment uses a full-file_key-derived ID and retains focus
during list rendering. A desktop popup handles focus/Escape itself;
inside a mobile dialog it yields initial focus to the coordinator.

Browser overlay persists its draft synchronously before closure;
the write request finishes separately. Reopening restores the draft. Small writes
use keepalive. With unavailable sessionStorage, a draft remains only in page
memory—closing the whole tab/process does not guarantee retention.
CSS comes from the theme. Windows native/game integration have a separate E09 gate.
R6 moves window/resources into `editor-overlay.js`. Late PiP creation
after suspend closes the returned window. Dirty state is also reconciled
with a newer queued command after reopening the overlay. Modal
conflict does not trigger another save through its own blur. Markup/CSS remain
unchanged; simulated GUI proves neither actual Document PiP,
Win32 nor game operation. Targeted acceptance is described in progress documentation.

## Verifying a change

`pnpm test` runs SDK, HTTP client, drafts and independent controller tests.
`pnpm test:ui` runs two isolated fixture servers on 20135/20136,
Chromium and synthetic actions. Never point these tests at 20133.
`pnpm test:ui:matrix --reporter=list,json` runs the whole suite sequentially in
Chromium, Firefox and WebKit. Each engine starts fresh fixture servers
and databases; a Chromium-created project does not collide with the same
scenario's Firefox folder. Do not use `--browser=all` for the full suite
with mutations to shared fixtures. The matrix runs remaining engines
even after failures and exits nonzero if any failed.
JSON reports/attachments live in `.artifacts/browser-matrix/`, separately
per engine. `--output` changes their shared output directory.
Python: `uv run --locked python -m unittest discover -s tests -q`.

When adding a feature, change module owner and contract together.
Test delayed responses, not success alone; for writes, test lost
responses and identical-ID retry. Controllers can be imported
through require without DOM. Check UI at 360/390/1280 px and both themes.
Do not infer API contracts from text searches in Jinja.

E09: [theme contract](../APPEARANCE.md), [native client](NATIVE_CLIENT.md). Controllers still belong to the host; additional themes do not copy JS.

## Review panel M04d

Comments/history on both Neko pages share a partial/controller
in static/script.js's review-section closure. Advanced features passes
records with project_id/document_id/entry_id. GET/POST/DELETE use the
v1 HTTP client; old fetch /comments and /history were removed. Drafts/tokens and
submit/delete state are per entry; read generations protect row changes
and reopening. Identical text after an uncertain outcome retains its token;
changed text creates a new operation. The panel sends neither mentions nor realtime.
Details, limits/tests: [REVIEW_DISCUSSION](REVIEW_DISCUSSION.md).


## File list M04e

Tree, groups, sync and queue exit read FileCatalog/v1; Tasks
resolves entry references through /entries/{id}/location. loadFiles
rejects late responses and preserves tree/form on error.
The host creates #file-list-status with status role and retry button.
Startup waits for an accepted list. After failure, retry or successful background sync
finishes the same file/deep-link/overlay-start selection procedure.
Tests cover drafts, races, error recovery and navigation from tasks.
[Contract](FILE_CATALOG.md). DOM 2/SDK module are unchanged.


## Downloads M04f

Both controllers use /api/v1/projects/{id}/exports/{kind}. The editor uses
bootstrap; dashboard uses full Projects API pagination. Both check ZIP
MIME, reject redirects, have 120 s timeout and duplicate locking. Panel errors
retain retry selection; old-operation completion does not close a new window.
Panel innerHTML is not replaced during operations. [PROJECT_EXPORTS](PROJECT_EXPORTS.md).


## Guest policy M04g

One GuestAccess/v1 read replaces three. loadGuestAccessState/saveGuestAccess
protect window generation and password draft. Controls lock before reads
and during writes; failures provide retry/reload in #guest-access-status. Conflicts
require explicit reads. SDK/DOM 2 are unchanged. [Contract](GUEST_ACCESS_ADMIN.md).


## Feature flags M04h

One loadProjectFeatures replaces three reads; saveProjectFeatures
sends complete flags/revision. Controls stay locked until read and throughout
saving, including after reopen. #project-features-status handles retry/reload;
conflict needs an explicit read. DOM 2 handler names remain.
[Contract](PROJECT_FEATURES.md).


## Statistics M04i

Both views read ID-based API v1. Host editor_stats_2.html supplies
projectId in page-bootstrap; Neko/Plum contain no controller-logic copies.
Late responses/retry retain existing safeguards.
[Bootstrap/API contract](STATISTICS.md).


### M04m — Single edit commands

`static/entry-edit-client.js` supplies ID-based PATCH v1 transport, UTF-8-counted
keepalive and durable status/lock attempts. DialogueController delegates
translation writes through saveDraft; EditDrafts retains pending-attempt
identity even when updating an old session or receiving its own event before ACK.
Late results neither roll back revision nor change selected dialogue. Retry messages
are outside mobile's collapsible options panel. [Contract and limitations](EDITS.md).


### M04n — Batch preview and application

`static/batch-edit-client.js` stores unapproved plans/durable commands
per project/user/tab. Body is retained before dispatch; uncertain
responses do not produce new preview/operation_id. Options lock during
writes; changing fields/closing invalidates old previews. Copy needs Preview/Apply.
The static/editor-batch-edits.js view shows shortened text literally, retry state and browser-storage
limitations. One edits copy in sessionStorage. [Contract](BATCH_EDITS.md).


### M04o — Review writes

`static/review-edit-client.js` retains drafts/exact pending commands
separately per account/tab/project/document. advanced_features binds the model to both pages'
popups. Further typing does not change an uncertain attempt; after acknowledgement,
newer drafts need a separate save. Receipts neither roll back newer reads nor
replace another document. A role=status message shows outcome, retry
requirements and unavailable storage. [API, migration and limitations](REVIEW_EDITS.md).


### M04y — Speaker images

`dialogue-editor.js` uses projectApi('/speakers') and IDs received
in list rows. Image GET/multipart PUT share a v1 address with durable
project/speaker IDs. Names serve presentation/mapping, not URL paths.
Missing valid list IDs yields a retryable error. avatarRevision,
panel generation and per-speaker upload locking survive reopen.
Uploads update only images, not another dialogue's draft.
R02/F24.1: visible text/upload aria-label use the same Upload/Change action,
including after PUT response and panel reread. The accessible
name retains the full speaker name; Enter/Space respect upload locking.
The flow uses existing DOM/theme. [Contract](SPEAKER_AVATARS.md).


### M04z — Attachments and image editor

List/image/POST/DELETE use projectApi with project/entry/attachment IDs.
The editor binds a selected image to dialogue before asynchronous decoding.
Upload retains Blob/operation_id until resolution; uncertain outcomes
neither unlock editing of submitted images nor create new IDs on retry.
Canceling uncertain intent requires confirmation; tab reload does not restore it.
DELETE has per-attachment intent; late success does not change another entry.
Lists distinguish errors from no images; generation protects draft/gallery.
R02/F25.1: thumbnails are buttons with image IDs/accessible names; dialogue
preview opens the visible latest image. Mobile/desktop modal coordinators
can find triggers by stable ID if list rendering replaces nodes
while open. Gallery retains selected images across list refresh.
The shared API client supplies CSRF/operationId on local HTTP too.
[Contract](ATTACHMENTS.md).


### M04aa — Import and sync

dialogue-editor uses `/import-plans`, `/{plan}/apply` and `/document-sync`
through projectApi. Catalog supplies document ID or source_key. One sync
queue sends up to 25 sources/request; stop ends it after the current batch without
pretending to roll back. Partial errors/unresolved acknowledgements are explicit.
Preview has view generation; apply has immutable choices and the same plan on
lost/malformed-ACK retry. Tab memory only, without reload durability.
File refresh checks view ownership after await loadFiles. Existing draft
protection applies. DOM contract remains 1; new endpoints need no
theme changes. [Contract and acceptance](DOCUMENT_IMPORTS.md).


## Chat — M04ab

The dialogue-editor.js controller calls only Chat v1 through projectApi
and global /api/v1/chat/unread. Every conversation read has a generation;
history/socket data merge by ID, and next pages use before_id.
GET is side-effect free; visible conversations send a specific through_id.
Reconnect refreshes history while preserving form text.

Send/create/update/delete commands have one operation_id and fixed payload.
Uncertain results stay in per-project/account sessionStorage and retry
on request; contacts expose group-operation retry, including delete.
Ordinary drafts stay in memory per conversation. Another conversation's acknowledgement
does not clear the form; duplicate messages do not create extra elements.
Group-name events refresh canonical data instead of trusting old payloads.
A revision conflict retains the form and an explicit current-group read button.
Details, limitations/example: [CHAT](CHAT.md).



## Guest-password gate — M04ac

Host editor_access_1.html bootstrap supplies projectId alongside folder.
editor-access.js uses POST /api/v1/projects/{projectId}/guest-session,
blocks concurrent submit and requires success:true/matching project_id.
Uncertain/invalid acknowledgement retains the form and resets challenge through
scriptneko:challenge-reset. There is no automatic retry or password/token storage.
Project HTML addresses remain folder-based. [GUEST_ENTRY](GUEST_ENTRY.md).
When submitting from a focused button, editor-access.js focuses
the form before disable. Failure restores the button only if focus remains
on the form; it does not steal focus from fields/links or after challenge reset.
Themes link labels to password-input and provide an accessible form name.
Submitting with Enter from the field preserves its focus/password after error.


## M04ad — System-overlay-window state

The host loads overlay-window-client.js before dialogue-editor.js. The controller
registers window instances through v1, serializes style/movement and retains the latest
pending value. Retry only for window_pending, at most 10 times.
Close sends a CSRF/keepalive command and immediately closes the popup; pagehide
releases the binding; BFCache pageshow registers anew. Late responses do not
recreate closed instances. Window title/ID is not persisted.
Themes still supply overlay-editor.css, without controller/Win32 copies.
[Contract and tests](OVERLAY_WINDOWS.md).


## Presence v1 — M04ae

Presence client separates protocol control from editor DOM. The host supplies
projectId and onSnapshot/onJoined/onError callbacks; onJoined restores current
document/entry. Do not send selection before a valid join ACK. The controller rejects
unrelated/late snapshots and previous-connection callbacks, and addresses greetings
by participant_id. Names are presentation-only. Timeout
does not automatically retry wave. [PRESENCE](PRESENCE.md) describes the full contract.


## Review preparation and reads — M04af

openReviewEditor retains its public DOM name but calls POST
/review-documents by project ID, then GET documents/{id}/review.
currentReviewDocument stores identity; folder/key from the tree resolve
project/source selector. readReviewPages collects only
a consistent, complete bounded snapshot before passing data to
reviewEdits.observe. Late responses do not replace another document. Errors
show reload without clearing drafts; ambiguous_recipe offers explicit selection.
[Contract, retry and limits](REVIEW_DOCUMENTS.md).

### Recipe-wizard samples (M04ag)

`editor.js` selects projects by ID through listAccessProjects and reads recipe-sources. `prepareEditorWithFiles(projectId)` opens the same selector from a ZIP draft; the former second form/loadServerFileToEditor no longer exist. recipeReadVersion invalidates file/project/encoding selection and closure. Effective encoding from ACK enters config.encoding. A separate generation protects storage-folders in the project wizard. [Contract](RECIPE_SOURCES.md).

### Shared samples and preview (M04ah.1)

Local FileReader was replaced with bounded samples/decode. Encoding now applies to both sources; for local input it rereads the selected file. Preview uses RecipePreviews/v1 and scriptNekoApi, preserving configuration generation. Reset removes old mapping fields before a new read. [Contract](RECIPE_PREVIEWS.md).

Recipes/v1: [catalog, CAS, retry and old-route migration](RECIPES.md).


## Translator-view adapter — M06.4a

Host script.js selects ScriptNekoTranslatorView when translator bootstrap
exposes GTR_FOLDER. Existing @host/runtime/translator_3.html loads its factory
before deferred script.js executes. Preserve this include/script order.
The adapter receives document, folder, createSection, bindRunButton, jobLabel,
openLogs and openReview. It returns renderProjects, updateFile and updateSummary;
it neither opens sockets, reads global caches nor replaces host handlers.
It is a host implementation detail, not another plugin/theme API.

Socket file_update belongs to script.js. After changing cache, the host updates
the adapter summary and reapplies the active filter. updateFile returns false
for an unknown file in its project (snapshot needed), ignoring other projects.
createProjectSection accepts an optional file renderer: tables are created
directly without first creating trees. Dashboard retains tree/cards.

Pass file data through textContent/dataset and event handlers;
do not append keys into onclick code. This includes apostrophes, quotes,
ampersands and HTML-like strings. Clamp percentages to their range.
Existing table classes/public host actions remain available. Removed
unused handlers and open scope: [M06_REMAINDERS](M06_REMAINDERS.md).


## Dashboard files — M06.4b

The tree uses Map so __proto__, constructor and __file__ segments
remain names. renderProjectAsTree accepts optional isUnassigned:
keys in that section are already complete and get no unassigned/ prefix.
Do not manually build buildTreeDom's internal nodes; pass file maps to
renderProjectAsTree. The controller does not interpret names as HTML/code.

updateTreeRowContent serves initial render and file_update.
Only setRunButtonMode binds Start/Stop—do not add
addEventListener retaining initial status. Empty retains a hidden
button so an event can enable it without rebuilding the tree.
Data-status and visual class (running → processing) remain consistent with filters.

Fallback cards/active-job panel use DOM + text + callbacks.
createFileMenu returns an element, replacing removed generateMenuHtml.
Card identifiers are card- + encodeURIComponent(full key); treat them as
opaque, not the old punctuation-to-hyphen conversion.
toggleFileMenu/closeFileMenu maintain menu state (including aria-expanded/Escape).
Menu/active jobs are keyboard-accessible buttons retaining their classes.

The wizard declares wizardStage/currentWizardFolder/uploadedProjectFiles at
initialization. Closing an inactive wizard does nothing: Escape from another
view neither saves a draft nor refreshes projects through this handler.


## Completing the global review — M06.4c

dialogue-editor.js has no global api/api_admin. Project transport
uses projectApi by project ID; installation operations use
scriptNekoApi. Factory api parameters in Comments/Tasks/Glossary/Notifications/
Overlay and review discussion's local api are explicit dependencies of current modules,
not aliases of old /editor/{folder}. Do not restore that wrapper.

Tasks binds generated controls within its instance: card, file
context, pagination, category/status, category editing and description links.
Do not serialize filenames into JavaScript code. Private createTaskContextChip
returns DOM, replacing removed taskContextChipHtml. linkTaskBodyRefs renders
text and digit-based data-task-entry; renderTaskDetail binds events. Glossary
pagination also calls its own instance closure instead of a global.
Public host actions used by existing HTML remain available.

escapeHtml on dashboard/translator pages has one owner: script.js.
advanced_features.js does not overwrite it on load. The helper encodes both
quote kinds, & and brackets, preserves 0; null/undefined yields empty text.
Standalone dialogue-editor/statistics esc helpers belong to other pages.

[C13 classification](M06_REMAINDERS.md) separates current HTML/SDK contracts from
removed aliases. The application still uses explicit template handlers;
this acceptance introduces neither an inline-prohibiting CSP nor a new framework.
Use DOM/callbacks for new controls. Do not bind tests/extensions to generated
onclick attribute text—use control classes, labels and data.


R02/F05.1: ui-components.js also remembers a visible parent modal's
launcher when opening another modal. Return restores the parent's
visible/enabled button (finding its ID after node replacement). Closing
the parent during handoff creates no nesting. Without a suitable
button, existing first-field focus remains. The weak map
removes a closed child's entry. The mobile dialogue-editor coordinator
and native dialog[open] remain outside this handling.


R02/F07.1: ScriptNekoUI.holdActionFocus(control, host) handles brief
disabling/replacement of a focused action. If control has focus, it
focuses stable host without scrolling and returns restore(resolve).
resolve returns the current target element after rendering. The callback restores
focus only while the host remains focused and the target is enabled, visible
and outside inert. It restores the host's original tabindex. A WeakMap token
prevents late completion of an older action from overwriting focus for a newer
action using the same host. For an unfocused control, the callback does
nothing. Call restore in finally; the helper manages neither transport,
business locks nor automatic retry. Both queue panels use it;
other modules were not migrated in this batch.


R02/F07.2: job-controls.createUI exposes holdFocus(file?, keepMenu=false) for
dashboard/translator row replacement. Its returned callback uses current action IDs,
not detached nodes. Identifier/retry-panel details:
[JobControls](JOB_CONTROLS.md). ScriptNekoTranslatorView receives
host bindFileMenu(container, key, status, jobState) alongside bindRunButton. The host
builds menus/invokes commands; the renderer knows neither transport nor API. Trees
use the same setFileMenu during initial/live render.
Popover is native, manually closed by the host; CSS stays in Neko.


R02/F10.1: recipe-sample selection has explicit project/file-list
retry. Themes provide `recipe-load-source`, calling
loadSelectedServerFileInternal; the host attaches retry to select parents.
Action focus waits on step 1 through holdActionFocus and respects owner/
view generation. switchStep selects the first available field, then
a button only if no fields exist. JSON no longer rebuilds its form twice after
entering mapping. [Contract and test scope](RECIPE_SOURCES.md).


## Media and reactions in task posts

`task-post-media.js` owns file composition, emoji insertion,
thumbnails/GIF preview and reaction participant lists. `editor-tasks.js`
retains transport, commands, drafts and view generations.
The composer preserves File objects after error/unknown outcome; retry
sends the same frozen intent/operation_id. Acknowledgement removes only
submitted files. Removing a file or disposing the controller releases Object URLs.
GIFs do not animate in lists: the server generates static thumbnails; explicit
preview loads originals. Older attachments without MIME may use
validated previews; invalid images stay download tiles.

Reactions expose names on hover, focus and through a phone
button. Lists have bounded pages and explicit loading of more people.
Post-commit events refresh data without clearing a reply being typed.
Neko defines presentation; the DOM contract contains separate composers
and author-post media/reaction containers. Server details: [TASKS](TASKS.md).
