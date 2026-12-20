# Editor ownership: Map and refactoring progress

> **Historical checkpoint — reviewed 27 October 2026.** Dates, versions, counts and acceptance results below describe the original recorded scope. They are preserved as history and do not certify the current package, provider availability or every platform. Where an execution date was not recorded, this review date does not supply one. Use current implementation files and release-specific evidence for present behavior.


Analysis baseline: `static/dialogue-editor.js`, SHA256
`9940c1f688cc9317aa71b53590a0084f4812145b7497d8bf627ddfa64827583b`.
This hash identifies the historical analysis baseline. Status on 05.10.2026:
R1–R6 are implemented, composition is a closed IIFE, and themes use
theme API 4 / DOM contract 2. Full final E6 acceptance is in progress.
Results and historical negative gates are described in
[FOUNDATIONS_IMPLEMENTATION_PROGRESS.md](FOUNDATIONS_IMPLEMENTATION_PROGRESS.md).
UI/UX is out of scope. Earlier acceptance results below retain their original scope
and do not automatically accept later code.

Actual `editor-lifetime.js`, `editor-realtime.js`, `editor-presence-view.js`
and `editor-chat.js` modules are loaded by host runtime. Chat receives existing
ChatCommands; transport receives existing PresenceClient. There are no active
editorSocket/presenceUsers globals or second protocol implementation.
Files exposes immutable snapshots; Selection owns its file copy.
Search owns query/filter/paging and delegates navigation/queue activation
to the coordinator. Workflow owns operations/revisions and snapshot publication,
without mutating another owner's files/entries. File groups owns form/sidebar
state. Real modules have strict/checkJS/noEmit and negative
contracts. Imports owns sync/preview/choices and exact retry; Media
owns drawing/attachments/avatars and their resources. Activity delegates
navigation acceptance to the coordinator; Settings does not own selection;
Statistics owns its read view. Separate lifetimes handle modal,
info/sidebar and two CAS policies. PersonalNotes uses the existing store through
explicit ports, preserving journal/lock/scope. Glossary owns form, pagination,
tooltip listeners and late-response generations; canonical GlossaryClient
remains the sole replacement/CAS and uncertain-retry owner.
Read resume preserves pending state; explicit reads reconcile it through canonical state.
Project GET reads are page-lifetime resources: `EditorLifetime.read`
releases real transport through AbortController on suspend/dispose,
also preserving the caller's cancellation signal. Ticket/generation still protect
result publication. Composition passes this scope through the existing project API;
started POST/PATCH/PUT/DELETE remain with their command/receipt owners,
without cancellation or automatic retry on pagehide.
Download owns pending read/blob/AbortController, temporary anchor and object
URL; resume observes the existing Promise, while final dispose aborts reads and blocks
late downloads. Batch view receives existing BatchEdits and immutable
catalog, not DialogueController/Drafts. The coordinator accepts only monotonic
receipt data independently of view painting. The existing client preserves
command/store/scope and exact retry. View owns input/action listeners and
preview invalidation before suspension; resume sends no apply. Pages without
an admin pane do not assume its controls exist.
Tasks reuses the same factory and canonical task API. It receives a readonly
entry-context projection, navigator and small ports, not DialogueController
or UI submit manager. It owns forms, filtering, pagination, request
generations, native listeners, debounce and existing command attempts. It validates
operation_id/task_id/revision/comment_id in acknowledgements; exact retry preserves
payload/original CAS despite a fresh read after resume. An existing Promise
reconciles the attempt independently of painting; resume observes its result without another
POST/PATCH/DELETE. Acknowledgement does not close a form with newer text.
References are protected by lifetime, view generation and the existing
DialogueController.task's opaque isCurrent, also invalidated by A→B→A entry selection. Private
renderers/paging helpers are not exported by composition. Acceptance at this checkpoint
covers 51/51 targeted Chromium, 266 Node, strict types, architecture and themes
on an unchanged frozen copy of 1064 sources. Its first full run
had 50 PASS / 1 FAIL at initial login, before Tasks actions (HTTP 401);
the cause remains unconfirmed. A separate 30-second clock sample
showed no jump. Both results and diagnostic evidence remain preserved.
Other R6 areas were implemented in the later continuation described below;
this historical Tasks acceptance does not cover the whole editor.

R5: `editor-editing.js` owns capture/input/flush, response observations,
conflict and lock form; `editor-entry-view.js` owns rendering, counters,
tags, transient effects and keyboard. They receive small ports and readonly entry
projections, not the whole DialogueController. Existing Drafts/EntryEdits/selection
remain sole data/protocol owners. An accepted receipt reconciles
data independently of view; resume observes the same Promise without retrying
an uncertain command. A restored dirty marker does not recreate an acknowledged old
draft. Newer text after valid ACK gets a separate command.
Conflict decisions check both displayed versions; a newer remote revision
requires fresh review, and storage failure preserves draft/dialog. A late
conflict for another entry does not steal focus. The lock form retains its original
entry/CAS. Native dialog/retry actions and timers have cleanup/resume.
Old code confirmed both original defects in a separate gate (2 FAIL);
the first corrected copy has 60/60 Chromium, 266 Node and strict types PASS.
Final targeted R5 acceptance e4-r5-editing-recovery-baseline on frozen
1068 sources: 41/41 Chromium PASS (264.471 s), 266 Node, strict types,
architecture 331/0 and themes 1/0 PASS. Three separate accounts produce CAS 200/409/409,
deliberate decisions from both losers, matching text after reload, two new history records
and an exact TM usage_count increase of two. New accounts are deactivated after testing.
Coverage includes quota failure, caret, 20 conflict cycles, native keyboard cleanup,
mobile cancel and retry of an old lock ACK after a newer unlock. Broader earlier
copies had 60/60 PASS, then 86/88 and 90/91; negative results and
incorrect driver assumptions remain documented in progress. This is targeted R5 acceptance;
full current all-browser regression and E6 remain outstanding at this checkpoint.

Theme API 4 actions serve existing controls; mobile receives direct,
explicit owner ports. Search/Activity debounce timers and
private offsets are no longer read by HTML/mobile: HTML uses
existing onSearchInput(..., true); mobile calls hasMoreSearchResults()
and hasMoreRecentEdits().
Catalog tests select files through controls and public editor:file-selected,
and read catalog/workflow through HTTP. Controlled raw Socket.IO observation
exists only in the test fixture, without panel/controller access.

## Public boundary and consumers

Public surfaces are `window.ScriptNeko` SDK API 2, HTTP client, theme API 4
`window.ScriptNekoEditor.actions`, required control IDs and DOM 2 slots, and
`editor:ready`, `editor:file-selected` and
`editor:translation-input` events. Consumers are plugin-host, plugins and themes.
Event-payload semantics and storage keys are unchanged.

`appearance/neko/editor.html` calls versioned public actions.
They are not plugin SDK, but APPEARANCE.md and FRONTEND.md document these
bindings as theme/host integration. This entire boundary must not be
declared private or removed without migrating the theme contract.
Dynamic chat/group rows use callbacks of their owners. Other
HTML bindings use `ScriptNekoEditor.actions` and retain control IDs.
Theme requirements and all shipped variants must update
in the same wave, with an explicit version/migration guide. Removed names
receive no global aliases. A test using `[onclick=...]` alone does not
establish a public contract; documentation also establishes its existence.

`static/editor-mobile.js` receives Search/Activity operations and `hasMore()`,
plus assignment/lock/chat/presence close ports, without mutable-state access.
It owns cleanup of ResizeObserver, MutationObserver, requestAnimationFrame
and listeners. Drawer appearance/logic remain
unchanged.

Text searches also produce false positives: for example, `dialogue`
in a module already receiving a controller argument is not a global
dependency. AST inventory is a review starting point, not a runtime
generator or justification for a context containing all 524 bindings.

## State and small ports

| Owner | Exclusive state | Reads/operations for other areas |
|---|---|---|
| Composition | Bootstrap, mount/start order, owner disposal | Dependencies created before async startup; explicit configuration |
| Existing DialogueController / Drafts / EntryEdits | Selected document/entry, generation/tasks, drafts, unacknowledged commands | Selection snapshot, navigation, writes through one existing client |
| Editing | displayedEntry, pendingFlushes, write surface, metadata writes | capture/flush, remote-entry acceptance, conflict display; intent maps not exposed |
| Files | _allFiles, filesRequest, fileCatalogAvailable, pill/mine filter | find(fileKey/documentId), snapshot, refresh, coordinator selection |
| Search | query/scope/pages/snapshot, generation, queue, advanced filters | clear, hasMore/loadMore, matches(entry), onPresenceChanged; no dialogue.index/entries writes |
| Workflow | pipeline/assignment revisions and pending attempts, project users | adoptFile, read/publish status, getUsers; refresh through Files |
| Imports | syncRun, pendingImportFiles, preview generation/session | startupSync/syncAll/openReview; plans/attempts stay private |
| File groups | allGroups, sidebar request, groupsForm | refresh/sidebar/settings; catalog update callback |
| Chat | Independent user/group windows, per-window messages/pages/drafts/read markers, dock order, contact/group cache, form generations, existing ChatCommands | contacts open/close, conversation close/minimize/restore, unread refresh, onDirectMessage/onGroupMessage/onGroupChanged/onAccountStatus/onReconnect |
| Realtime | One Socket.IO, PresenceClient, participant snapshot, account stream/subscription/revisions | select(documentId,entryId), wave, presence snapshot; routes events to the correct owner |
| Entry view | Rendering and transient effects | show(entry), counters/tags, selection action; no receipt reconciliation |
| Overlay | PiP request/window or own standalone frame, geometry/save/resize/autostart timers, window control, listeners/pointer capture | `editor-overlay.js`: readonly selection/bound entry, prepare/save through existing Editing, canonical OverlayWindowClient; no own Drafts/store/writer; late callbacks do not paint a new window |
| Hook | One WebSocket, reconnect/index/message/yield timers, index/forms/maps, match history, latest text/backpressure | ReadIndex through existing DialogueQueries; readonly HookEntry and opaque navigation ticket; composition navigate uses existing Editing, not full Dialogue/Drafts |
| Media | Upload/drawing/attachment view; avatar inventory/revisions | onEntryChanged/onAttachmentChanged, open/close avatars, avatar URL |
| PersonalNotes | Local-form content, pending writes/listeners | Existing PersonalNoteStore/journal/lock/scope, readonly navigation port |
| Glossary | Form, tooltip/pagination, view generations | Existing GlossaryClient retains canonical snapshot and CAS/retry |
| Download | One read, response/blob, AbortController and download resources | Canonical project ID; resume observes read, disposal aborts |
| Batch view | Inputs, preview generations, listeners/apply observation | Existing BatchEdits owns commands; coordinator accepts monotonic entries |
| Tasks | Forms/context, list/detail/reply reads, native listeners, debounce, existing command attempts | Readonly selection; canonical Tasks API; resume observes existing Promise and exact retry |
| Project tools | Separate history/info/features/guest/settings/stats lifetimes | open/close, history hasMore/loadMore, read sidebar; own snapshots/revisions |
| Devices | Pairing/native/revoke attempts, launcher generators, owned controls | Server owns credentials; late outcomes trigger neither downloads nor native actions |
| Preferences | Font, spellcheck, focus, tabs, tags, user menu/toast timer | Existing account/project scope, character limit through scoped-preference port |
| Suggestions | TM/AI read epochs, cancellation/tab listeners | Readonly ID/source, opaque selection ticket; application through existing Editing.input |
| Comments/history | Read generations, pagination, listeners/comment form | Readonly identity, existing read-state/operation IDs; write results do not clear newer forms |
| Mobile | Observers, rAF, listeners, drawer inert/ARIA and origin markers | Explicit action/paging ports; suspend restores attributes/positions, resume mounts once |

Narrow example dependencies to actual calls rather than passing
the whole mutable runtime. `getSelection()` returns needed IDs/snapshot;
`navigate()`/`applyRemote()` remain the only selection/edit mutation entry points.
Existing Tasks, Comments, Glossary, Notifications, PersonalNotes,
Suggestions and BatchEdits factories are reused without copying implementations.

Initial automatic section assignment was wrong: search state declared
near avatars went to media, and history/info state to search. The table above
assigns ownership by function. The first report's 153 cross-area bindings / 70 mutations
are not a measure of the target division.

## R2: Separating transport from event effects

Realtime filters project events through existing PresenceClient, and account
status through an accepted account stream/subscription and increasing revision.
Direct messages remain account-wide and must not be rejected by a project filter.

| Existing event | Consumer after separation |
|---|---|
| chat_message | Chat.onDirectMessage; incoming/history merge and unread |
| chat_group_message, created/removed/renamed | projectEvent filter, then Chat; rename does not mutate chatOtherName in Realtime |
| account.v1.status | Account subscription/revision filter, then Chat updates its contact cache |
| entry_updated | projectEvent filter, then Editing; old revisions rejected, local drafts preserved |
| attachment_changed | Media and Files through explicit callbacks |
| task_created/updated/deleted/comment_added | Existing tasks.onEvent |
| presence.v1.snapshot | Existing PresenceClient.accept and view/Search callbacks |
| presence.v1.wave | scope/to_participant_id filter, then view animation |
| connect/disconnect | PresenceClient + account-subscription lifecycle; Hook/Chat through callbacks |

Every socket.on has a retained handler and socket.off on disposal. The physical socket
has one owner; other modules receive operations and do not create their own `io()`.

## Resources and end of life

| Resource | Cleanup owner |
|---|---|
| Autosave timer and selection-task AbortControllers | Existing DialogueController.dispose |
| Unread poll/chat visibility listener | Chat; no delivery to disposed threads |
| Notification invalidation/scroll pages | Notifications; one read/invalidation queue, panel generation, observer cancellation on suspend/dispose |
| Socket handlers/connect/disconnect | Realtime; invalidate account generation before off/disconnect |
| Overlay focus/autostart timeout, geometry interval, resize/save timer, window control | Overlay; include separate windows and BFCache resume |
| Hook reconnect/index/message timers and WebSocket | Hook; invalidate before closing transport |
| Page input/click/key/storage listeners, transient animation timers | Relevant view; remove exactly its own handlers |
| Mobile observers/rAF/MediaQuery listeners | Mobile adapter; disconnect/cancel/remove |
| Project-tool polling/late responses | Subpanel owner, not composition |

`pagehide.persisted` does not unconditionally destroy draft/command stores. Suspend
retains unresolved intents; `pageshow.persisted` runs one resume
and reads current state. Ordinary pagehide first captures/persists the draft;
dispose then blocks late response application and releases owned resources.
Dispose does not pretend to undo commits or external provider calls.

## Required evidence when moving ownership

Private-global tests migrate with the owner to DOM/HTTP actions.
Injected failures still come from owned routes/fixtures; we add no
production runtime-exposure API solely for tests. All data,
conflict, retry and history assertions remain.

Implemented test migration (`tests/editor_ui_public.cjs` and transport fixture):

| Existing private read/call | Observation/control after migration |
|---|---|
| editorReady | Existing editor:ready listener registered before navigation plus ready-view state; separate empty/failed-catalog case |
| dialogue.current/file/index | Active data-file-key, meta-key and dlg-counter; ID/revision/full document from public Projects API |
| doSave/flushSave/cancelAutosave | Real input/autosave and exact write response; where deterministic timing is needed, clock only on an owned test page |
| editDrafts.get(...).request | Existing durable storage in exact account/editor scope and identical payload/retry observation; no mutable Drafts-instance exposure |
| readFileDialogues/readFileWorkflow | Public /files, /documents/{id}/entries and workflow; pagination/canonical-ID checking retained |
| editorSocket/presenceClient for fault injection | Owned fixture instrumenting only io transport before startup: disconnect/reconnect, lost ACK, envelope delivery; no panel-runtime access |
| presenceUsers/revision | Visible avatars/badges and an owned transport probe; envelope ordering/rejection also in existing PresenceClient tests |

Test helpers do not recreate removed private-global names. A bounded transport
probe cannot read/mutate selection, drafts, chat forms or
other owners. Asynchronous assertions must await a specific contract;
a completed GET alone does not mean a ready view or Socket.IO subscription.

Mobile no longer searches for `onclick*=openHistoryPanel`; it uses
the action declaration migrated in the same wave as history. Pagination receives
`hasMore()`/`loadMore()` instead of lexical offsets/totals. Existing control
movement, roles, focus and keyboard remain. Observer removal also
restores inert/attributes and removes owned origin markers/buttons.

## R6: Closed composition and final boundaries

`templates/runtime/editor_4.html` loads all definitions before the single
bootstrap. `dialogue-editor.js` closes selection, drafts and command clients
inside an IIFE. Public immutable `ScriptNekoEditor` is version 4 with 140 explicit
actions described in [editor-theme-api.d.ts](../editor-theme-api.d.ts). Actions do no
work after suspension/disposal. There are no `D`, `dialogue`,
`editDrafts`, `editorReady` aliases or private helpers on Window.

Devices, Preferences, Suggestions, Comments/history and Mobile have small
typed ports and resource ownership. There is still one DialogueController,
Drafts and EntryEdits, plus one physical Socket.IO per page. Navigation by
canonical ID preserves the active queue if it already contains the requested entry.
Started commands reconcile data independently of current view; resume
does not automatically repeat writes, pairing or AI calls.

Editor tests use public DOM, events, HTTP and existing
durable storage. Transport fixtures serve only fault injection/transport observation,
without controller references. Observational reads are explicitly
marked so they do not inflate application request counts in pagination tests.
At this checkpoint, full current Windows/Linux gates and 1938 three-engine UI combinations
remain in progress; consult the progress ledger for final results.

R1/R2 acceptance covers 20 mount/dispose cycles with one handler, resource cancellation,
late responses without new-view mutation, BFCache suspend/resume, reload/deep links,
chat history/live merge, lost ACK, reconnect/revoke/logout. Later waves have
their own cases according to INDEPENDENT_FOUNDATIONS_EXECUTION_PLAN.md.

Actual `static/editor-lifetime.js` loads before bootstrap.
Seven Node tests check 20 cycles, timers, late responses,
reconciliation of started commands, and listener removal even if a caller changes capture
in the options object. Strict/checkJs/noEmit passes.
Startup waits for dependency creation. Shared background/Notifications
own polling/listeners and suspend/resume/dispose; saving reconciles receipts
through the existing client, while tickets separate that from painting an old view.
39 targeted Node and 27 frozen UI PASS. This accepts that R1 part,
not the whole lifecycle or other owners.

R6 Hook has the real `static/editor-hook.js` factory loaded once before
bootstrap, with strict/checkJs/noEmit boundary `docs/editor-hook.d.ts`. Private
hookWS/hookIndex/maps/history and old hook* bodies were removed from composition.
Explicit public theme API 3 actions remain short owner delegations
until coordinated version migration; old private names were not restored.
The index is atomically validated/copied into immutable rows/forms; lookup maps
belong only to Hook. Source/target matching, NFKC, ASCII dropping, fuzzy threshold,
per-file lookback and newest-message/backpressure retain their rules.
Hook receives only opaque captureNavigation and navigate; each manual selection,
including A→B→A, invalidates reads before publication. Composition flushes existing
Editing and switches existing Dialogue without a new command store.
Suspend/dispose first invalidates reads/messages, then detaches all
four socket callbacks, closes transport and releases timers. Resume fetches a fresh
index and creates one socket. An old read's processing token cannot block
a resumed read or clear its queue in finally. Test helpers instrument
only raw browser WebSocket/synthetic endpoint, without owner references.
Targeted Hook acceptance e4-r6-hook-verified: 26/26 Chromium PASS, 266 Node,
strict types, architecture 331/0 and themes 1/0 PASS. Earlier-copy regression
has 58 PASS / 3 new-driver errors; receipts preserve that negative result.
NFKC/fuzzy/Polish/non-Latin matching and native-endpoint settings have separate
targeted evidence. The duplicate test requires context to select a later line,
while manual file selection restores the canonical earliest duplicate. PASS;
29 distinct Chromium cases overall. Production/type/bootstrap bytes in these
checks are identical; additional tests/drivers and documentation differ.
Device/mobile, consumer consolidation and full R6/E6 remain at this checkpoint.

R6 Overlay has actual `static/editor-overlay.js` and strict/checkJS/noEmit
`docs/editor-overlay.d.ts`. Composition no longer contains private overlayWin,
overlayBuild/Commit, save/resize/autostart timers or standaloneWindowControl.
Readonly selection/detached bound entry route writes through existing
Editing/Drafts/EntryEdits. An owned frame has DOM events, pointer capture,
CSS-load callback, geometry interval and canonical OverlayWindowClient.
Suspend releases these resources/window control; resume binds the retained document
once or releases a closed frame. Late requestPiP closes a returned
window after owner invalidation. Late standalone registration releases only
its own old binding and does not rename the current window.
Started writes still reconcile data despite window closure/suspension.
Newer text receives a separate command, and Editing notifies the current overlay
of its reconciliation. Blur from showing a modal conflict does not create
another write/dialog. Markup, CSS, settings and public
theme API 3 delegations remain; coordinated consumer-contract migration was still ahead.
Targeted acceptance e4-r6-overlay-isolated: 22/22 Chromium PASS (145.561 s),
zero fail/flaky/skip/retry, stable copy of 1076 sources. Covers late PiP,
late standalone registration, 20 cycles, offline drafts, two intents/ACKs,
closed frame after BFCache, all conflict decisions and three themes.
With identical production/type/bootstrap bytes, e4-r6-overlay-acceptance:
266 Node, strict types, architecture 331/0 and themes 1/0 PASS.
Negative attempts retain results: actual late-window/timer,
uncleared dirty-marker and repeated-dialog bugs; driver errors separately.
A raw DOM probe showed 13 showModal calls from one conflict before the fix.
The new test checks one dialog per action and every explicit decision.
PiP simulation returns a ready empty document from the owned browser fixture;
it is not native Document PiP acceptance. Local-network rules use
fallback so window-control context routes are not bypassed. The held-registration test
also observes public keepalive handoff that Chromium may send
outside browser routing. All IDs in this case are synthetic.
Shared-editing regression e4-r6-overlay-editing-regression: 29/29 Chromium
PASS (146.210 s), no retry/flaky/skip, on the same stable source copy.
It covers 17 Editing cases and 12 other lifecycle cases; three separate accounts
confirm CAS 200/409/409, two explicit decisions and correct history/TM deltas.
Final E6 remains in progress at this checkpoint.
Cross-browser: Firefox 22/22 PASS (164.893 s). WebKit first run:
20 PASS / 2 FAIL (156.376 s), retained as negative. WebKit delivered
the same console message through two Page objects; the driver counter reported
two showModal 1 messages. The observer now counts calls directly in the document,
without owner references. Both conflict variants were rechecked on
Chromium/Firefox/WebKit: 6/6 PASS (49.476 s). Assertions of one dialog,
four explicit openings and every decision remain. Production/type/
bootstrap bytes are unchanged; only driver/progress documents changed.
Total: 95 distinct test/browser combinations PASS (Chromium 51, Firefox 22,
WebKit 22), 99 final PASS executions, zero retries. This neither converts the first
WebKit run into PASS nor constitutes full E6. Index of all completed
receipts/hashes: `e4-r6-overlay-receipt-index.json` (private local audit artifact).
