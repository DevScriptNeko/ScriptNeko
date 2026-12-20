# Feature, entry-point and data matrix — E00

> **Historical checkpoint — reviewed 27 October 2026.** Dates, versions, counts and acceptance results below describe the original recorded scope. They are preserved as history and do not certify the current package, provider availability or every platform. Where an execution date was not recorded, this review date does not supply one. Use current implementation files and release-specific evidence for present behavior.


Code review: 10.09.2026. This is a baseline for preserving features during
refactoring, not a correctness certificate. The test column distinguishes
existing automation from scenarios still requiring implementation/acceptance.

Abbreviations: **L** local, **T** optional team on one server,
**W** Windows native, **B** desktop/mobile browser.
Editor-section `/api/...` paths have the `/editor/<folder>` prefix.
Full decorators/lines: [SOURCE_INVENTORY.json](SOURCE_INVENTORY.json).

> E11.1 acceptance: [FUNCTIONAL_ACCEPTANCE](FUNCTIONAL_ACCEPTANCE.md).
> The table below retains the E00 baseline; historical storage/gap descriptions
> are not current implementation state. The newer matrix connects every
> F01–F42 to tests and identifies remaining scenarios without claiming full PASS.

## Product features

| ID | Feature and profile | Entry point / owner at the recorded checkpoint | Data reads/writes | Verification and coverage gap |
|---|---|---|---|---|
| F01 | Dashboard, list and My projects L/T/B | DashboardService + DashboardFiles, `/api/v1/dashboard`; ProjectsService `/api/v1/projects`; my-projects in legacy_web | DB catalog, current ACL, job summaries/disk scan | M03b local/team HTTP, OpenAPI, list/mutation/restart-readiness UI; [contract/boundaries](DASHBOARD.md), device acceptance still open |
| F02 | Project creation and ZIP L/T/B | ProjectsService + ProjectImports, POST `/api/v1/projects`, `/imports`, `/{id}/finalize` | DB catalog, import receipt, staging, projects/, recipes | M03c local/team HTTP and UI: retry, no overwrite, rollback, draft/write order; [contract](PROJECT_IMPORTS.md) |
| F03 | Project configuration and sample L/T/B | ProjectConfiguration, v1 `/{id}/configuration` and `/sample` | Atomic SQLite aggregate, files as initial values before adoption, shared translator snapshot | M03d local/team/UI: rollback, CAS/retry, ACL, panel/wizard conflict; [contract](PROJECT_CONFIGURATION.md) |
| F04 | Project status/retirement L/T/B | ProjectsService set_status/retire through HTTP v1; no side-channel LegacyProjectCatalog.delete | DB catalog preserving history/aliases, optional directory deletion | test_project_retirement local/team: rollback, grants/roles, active-job block and historical-alias conflict; [contract](PROJECT_LIST_AND_RETIREMENT.md) |
| F05 | Format recipes L/T/B | ID-based RecipeSources/v1, RecipePreviews/v1 and Recipes/v1 (catalog/CAS/retry) | game_templates/*.json, samples; raw project files without recipes | M04ag local/team HTTP: bounded reads, encodings, ACL/draft; ZIP/cp1250 UI, retry/late responses; [contract](RECIPE_SOURCES.md). CRUD/preview have existing format/UI tests; preview/decode M04ah.1; catalog/write M04ah.2, CAS/lost ACK local/team/UI; [catalog](RECIPES.md) |
| F06 | Project translator L/T/B | `/translator/<folder>`; translator_bp, Neko translator, script.js | Project definition, file state, provider | AppTests render; E06/E08 full flow |
| F07 | Translation queue/control L/T/B | JobControls, JobSubmissions, QueueControls, QueueStarts, JobQueries, JobRetention — v1 | Jobs/Batch/Attempt and V14–V18 receipts, shared runner; no old start/stop/control entry points | Full M05b acceptance: CAS/replay/rollback/local/team/UI, [retention/ID policy](JOB_RETENTION.md); physical devices/power failure still separate |
| F08 | Translation preview/provider L/T/B | TranslationPreviews/v1, shared Provider/build_request | Prompt/language draft, saved pair context, no target/TM/job writes | M05a local/team HTTP, session/revision before/after I/O, no retry, both-page UI/late responses; [contract](TRANSLATION_PREVIEWS.md) |
| F09 | Attempt history/diagnostics L/T/B | TranslationDiagnostics/v1: attempt projection and separate active-log clearing | SQLite Job/Attempt, Runtime handlers; history/rotations preserved | M04ak.2: pages/filters, current ACL, CAS/receipt, partial outcomes/client; [contract](TRANSLATION_DIAGNOSTICS.md) |
| F10 | File listing/reading L/T/B | `/projects/list_files`, `/projects/read_file` | Arbitrarily composed project paths | Audit reproduces missing-ACL reads/prefix escape; E01 |
| F11 | Output download L/T/B | `/project/download_output` | Output files → ZIP in RAM | E01 access; E05 revision consistency/limits |
| F12 | Review, history/comments L/T/B | v1 documents/{id}/review-edits writes (EditService); ReviewDiscussion/v1 OpenAPI 2.0.0 with comment pages; ReviewDocuments/v1 | Canonical entries/history/TM/outbox/receipts; separate drafts/command per document | M04d/M04o/M04af + R02/F12.1–F12.2: local/team HTTP, Node and both-page/mobile UI; bounded comments/around/clamp/receipt and three-engine races; [read/import](REVIEW_DOCUMENTS.md), [writes/limits](REVIEW_EDITS.md), [discussion](REVIEW_DISCUSSION.md) |
| F13 | Login/logout/password L/T/B | SelfAccount/v1 `/api/v1/account`, `/api/v1/account/password`; Sessions/v1 login/logout and GET `/login` | users, session, config bootstrap, plugin challenge | M04ai.1–2: own account/password, CAS, V13 session registry/logout, local/team, browser; challenge/CSRF/bootstrap |
| F14 | Accounts, roles/access L/T/B | `/admin/users*`, `/admin/access*` | users, roles, project_access | Partial plugin-access tests; E01 full role matrix |
| F15 | Global settings/restart L/T/B | GlobalSettings/v1, ProcessOperations/v1 | config.json, server process | M04aj: allowlist, CAS/receipt, presets/client; M04ak.1: process-identity restart |
| F16 | Plugins/settings/actions L/T/B | `/plugins/`, `/api/v1/settings/plugins`, `/api/v1/plugins/*`, `/api/v1/projects/<id>/plugins/*`, settings panel | Manifests/code, PLUGINS config | test_plugins/contract/app/cloudflare, test_plugin_sdk.cjs; E07 contract development |
| F17 | Web-theme selection L/T/B | `/api/v1/settings/appearance`, asset routes | UI_TEMPLATE config, registry, Neko | test_appearance; E09 DOM contract/migration |
| F18 | Editor/synchronization L/T/B | FileCatalog v1; DialogueQueries v1 documents/{id}/entries; DocumentImports v1 and DocumentTransfers port | Entries, documents, sources/output; V10 read counter | M04l/M04aa: readonly, ID/ACL, explicit import, batches/receipt; [reads](DIALOGUE_QUERIES.md), [import](DOCUMENT_IMPORTS.md) |
| F19 | File tree, groups/filters L/T/B | FileGroups v1; DialogueQueries v1 dialogue-search/matches/matching-files | Entries, V8 groups, V10 page counter | M04j/M04l: group CAS; filters, Unicode/literal handling, consistent pages, queue/mobile; [queries](DIALOGUE_QUERIES.md), [groups](FILE_GROUPS.md) |
| F20 | File/pipeline status and assignment L/T/B | FileWorkflow/v1 `/documents/{id}/workflow`, `/workflow/resolve`, `/workflow/members` | editor_file_status, file_assignments, V9 workflow revision/receipts | M04k: current ACL/rank, shared revision, retry/rollback/UI; [contract](FILE_WORKFLOW.md) |
| F21 | Dialogue, autosave, lock/status L/T/B | PATCH v1 projects/{id}/documents/{id}/entries/{id} | EditService, revision, history/TM/outbox/receipt | M04m: current ACL/rank, CAS, retry/reload, drafts/late responses; [contract](EDITS.md) |
| F22 | Replace, copy source/navigation L/T/B | BatchEdits/v1 preview/apply by project_id | Multiple entries through EditService, history/TM/outbox/receipt | M04n: bounded regex, read-only plan, CAS/retry, drafts/late responses; [contract](BATCH_EDITS.md) |
| F23 | Editor history/recent changes L/T/B | ID-based DialogueDiscussion v1: `/entries/{id}/history`, `/activity` | editor_history + comments, one-transaction reads | M04a ACL, ties, limit/offset, errors/retry UI; [contract](DIALOGUE_DISCUSSION.md) |
| F24 | Avatars/speakers L/T/B | `/api/v1/projects/{id}/speakers`, `/{speaker_id}/avatar` GET/PUT | Speakers + SpeakersWork + SpeakerImages; entry names, existing files | M04y: IDs, current ACL, staging/atomic publication; [contract](SPEAKER_AVATARS.md) |
| F25 | Attachments/annotations/uploads L/T/B | Attachments v1 by project/entry/attachment IDs | editor_attachments + V11 operations/cleanup, existing files | M04z: bounded upload, receipt/retry, reauthorization, durable cleanup/events, gallery/draft; [contract](ATTACHMENTS.md) |
| F26 | Guest editing/download L/T/B | HTML /access, GuestEntry/v1 guest-session, GuestAccess/v1 and ProjectExports/v1 | projects.metadata + guest session + export | M04ac: challenge/password outside transaction, repeated policy check/stamp of verified hash; [contract](GUEST_ENTRY.md) |
| F27 | Project info/notes L/T/B | `/api/project_info` | projects.json | E03 repository migration, E08 modal |
| F28 | Project roles L/T/B | `/api/project_users`, `/api/user_roles` | user_project_roles, access | E01/E03 consistent roles without bypasses |
| F29 | Dialogue comments/lookup L/T/B | DialogueDiscussion v1 `/entries/{id}/comments`, OpenAPI 2.0.0; lookup v1 `/entries/{id}/location` | Comment, notifications/receipt in one transaction; pages/global metadata, local read state | M04a + R02/F29.1 local/team: retry/rollback/ACL/guest, bounded GET/around/snapshot; three-engine UI: large thread, unread, drafts/A→B→A; [contract](DIALOGUE_DISCUSSION.md) |
| F30 | Tasks/replies L/T/B | Tasks v1 by project ID; OpenAPI 3.0.0 | Tasks/replies/receipts; V19 task_reads, bounded list/global counters | M04b + R02/F30.1–F30.2: local/team HTTP, CRUD/retry/ACL, 1205 tasks/marker import in three engines; [TASKS](TASKS.md); F30.3 reply pages/around/long discussion accepted locally; physical phone open |
| F31 | Notifications L/T/B | Account-based Notifications/v1 | Shared list/unread/ACL snapshot; signed read-all boundary; current owner | M04x: [contract](NOTIFICATIONS.md), local/team HTTP and UI retry/race/navigation |
| F32 | Direct/group chat T/B | Chat v1 by project/recipient/group IDs, global unread v1, Socket.IO | Historical chat_* + V12 revision/operations/outbox | M04ab: receipt/retry, group CAS, explicit read-state, current ACL; [contract](CHAT.md) |
| F33 | Presence/dialogue indication T/B | Socket.IO presence.v1.*, account.v1.* | services/presence.py, runtime state, policy/SQLite/socket adapter | M04ae: IDs, ACK, ordering, reconnect/current ACL; [contract](PRESENCE.md) |
| F34 | Statistics/public access L/T/B | `/stats`, `/api/stats`, `/api/page_stats`, `/api/stats_public` | DB aggregates, project config | Fixture rendering; E01 public/private, E08 mobile view |
| F35 | Shared glossary L/T/B | Project-ID Glossary/v1, editor/review/config | One aggregate per locale, notes/IDs, conditional writes, DB/CSV adoption | M04v; [contract/migration](GLOSSARY.md) |
| F36 | TM/suggestions L/T/B | TranslationMemory/v1, both clients by project ID | Language pair + generation + per-runtime LRU; writes through shared EditService | M04u matcher/snapshot/ACL/local/team/UI; [contract](TRANSLATION_MEMORY.md) |
| F37 | Current-dialogue AI L/T/B | Project-ID DialogueTranslation/v1 | Administrator-only, consistent context, plugin port, one attempt without writing; explicit application through EditService | M04w: [contract](DIALOGUE_TRANSLATION.md), local/team HTTP and offline/race/failure UI |
| F38 | Browser/PiP overlay L/T/B | Runtime editor, overlayBuild, overlay-editor.css, [OverlayWindows/v1](OVERLAY_WINDOWS.md) | Editor state, DOM/PiP, preferences | E08/E09 focus/closure/undo; existing TM E2E does not accept PiP |
| F39 | Native overlay L/W | NativeTransport: local-device v1 writes/handshake/state/events; ID-based browser v1 launch/pairing | Canonical EditService, native bearer, SSE, server/project/actor-scoped drafts | M04p/M04q/M04r HTTP/SSE/pairing/revocation/launch/retry/Windows Tk; [pairing](DEVICE_CONNECTIONS.md), [writes](NATIVE_EDITS.md), [reads](NATIVE_READS.md); game/clean installation still E10/E11 |
| F40 | Hook/Luna/game launcher L/W | Browser hook-index v1 ([M04t](BROWSER_HOOK.md)), hook v1/SDK ([M04s](HOOK_LOOKUP.md)), OverlayWindows/v1 ([M04ad](OVERLAY_WINDOWS.md)), play-game.bat | Source/target/cache, Win32/processes, private paths | E01 loopback/proxy; E09 device adapter; no real game launches in tests |
| F41 | Public link / Cloudflare L/T/B | cloudflare_quick_tunnel actions; Turnstile challenge | Plugin config, cloudflared process/tokens | test_cloudflare_plugins + editor visibility; E01 proxy, E07 binary integrity |
| F42 | Native themes/preferences W | native-overlay.json/css, NativeThemeRegistry | CSS tokens, per-theme settings | 6 existing native-theme tests; E09 compatibility/server/project ID |

## Data ownership and write points

“Owner” here identifies the code writing data at the recorded checkpoint. The target
column is planned work, not an already-existing service. Table names omit the
`translator_` prefix where unambiguous.

| Resource | Location / source at the checkpoint | Writer at the checkpoint | Target / stage |
|---|---|---|---|
| Installation settings/secrets | config.json | Config.update, /save_config, plugin/appearance API | Typed settings + secrets, E01/E02 |
| Project definition, guests/description | projects.metadata; projects.json is import evidence | Projects/GuestAccess/ProjectInfo | Settings through services; GuestEntry issues only session grants |
| Format recipe/sample | game_templates/ | Recipes/v1, shared RecipeStore/ProjectRecipes | Format registry + schema, E05 |
| Sources | projects/<folder>/input or project paths | upload/finalize/create/sync depending on format | ProjectStorage + ImportService, E03/E05 |
| Output/file progress | output, .progress/.done | translator.process_file/batch, review_save, file_control | ExportService/durable Job, E05/E06 |
| Editor entries | SQLite editor_entries | EntryEdits/v1, BatchEdits/v1, native/review, import | EditService/DocumentTransfers; M04m/M04n |
| Histories (three models) | edit_history, editor_history, dialogue_history | EditService/projections; DialogueDiscussion/ReviewDiscussion v1 reads | Preserved data/mapping; M04a/M04d/M04m |
| Legacy dialogue model | dialogue_files, dialogues | db_mysql functions; consumers need tracing | No automatic DROP; E03 |
| TM | translation_memory + tm_generations, instance LRU | EditsRepository.memory in EditService transaction; no separate save endpoint | TranslationMemory/MemoryWork v1 reads; M04u |
| Glossary | projects.metadata._glossaries per locale | Glossary; configuration delegates in the same transaction | K05b/V24: one-time adoption, active v2 aggregate; table/CSV only evidence |
| Accounts/roles/access | users, user_roles, user_project_roles, project_access | Initial administrator, /admin, editor roles | Identity/Policy, E01/E03 |
| File statuses/assignments | editor_file_status, file_assignments, document_workflow_revisions, file_workflow_operations | FileWorkflow/v1: current ACL/ranks, CAS/receipt | M04k; old endpoints/five facades removed |
| File groups | editor_file_groups, file_group_operations | FileGroups/v1: current ACL, CAS/receipts in one transaction | M04j; old endpoints/facades removed |
| Speaker avatars | postacie/.avatars-v2 by speaker ID | Speakers/SpeakerImages, PUT v1 | K05c/V25: one-time adoption/journal; no old-alias reads |
| Attachments | Project directories + editor_attachments | Attachments v1, V11 journal/cleanup | M04z: reauthorization, receipt, recovery/controlled events |
| Tasks, comments/notifications | tasks, task_comments, comments, editor_notifications | Tasks/DialogueDiscussion create notifications in their transactions; Notifications reads/marks own records | M04a/b/x; no second writer or notification-creation endpoint |
| Chat | chat_* DB + chat_operations/chat_outbox | Chat/ChatWork v1 | M04ab: one write, receipts/events in the same transaction |
| Presence/hook/live state | Runtime memory | Presence, editor API, Socket.IO adapter | Recoverable state/events; presence has no durable writes, M04ae |
| Logs | Shared files/rotations | translation_service, application logger | Metadata/redaction/request-job IDs, E06 |
| Native settings | Local-device file (_config_path) | native_overlay._save_settings | DeviceSettings per server/project ID, E09 |
| Plugin state/code | plugins/ + PLUGINS config; plugin may own files | Registry/settings API and trusted plugin | SDK storage/lifecycle, E07 |
| Web theme | appearance/ + UI_TEMPLATE config | Appearance API | Theme/settings contract, E09 |

## Minimal acceptance scenario after each stage

On a synthetic project: create/import file → choose test provider →
translate → open dialogue → edit text → check history/TM → review →
export → reimport output for verification. Also have two clients edit
the same revision; then restart during a job and restore a backup.

Check every F01–F42 screen/module in its applicable profile. Mobile includes
360/390 px, portrait/landscape, keyboard, modal scrolling and dark/light. Native overlay
has separate Windows checks: unsaved text, undo, theme switching,
opacity, network loss and closure. Guests/unassigned users have both
permitted/forbidden scenarios from E01's access matrix.

E00 runs existing tests and verifies development tooling. These
whole-product scenarios remain E01–E11 work and are not marked passed.


## Behavior map after E08

All F01–F42 remain product scope. Neko HTML handler names were
preserved; large JS runtime was replaced with bootstrap/host resources. Module/
contract map: [FRONTEND](FRONTEND.md). This table replaces neither E09 native
acceptance nor E10 installation acceptance.

| Features | Owner after change / evidence |
|---|---|
| F01–F05, F10–F11 | script/script2/editor (recipes), Projects/Transfers services; project/format HTTP tests, import/export E2E, handler checks |
| F06–F09 | translator-view/summary + durable queue; Jobs E2E, Jobs/provider tests, page rendering |
| F12 | ReviewDocuments/ReviewDiscussion/EditService v1, canonical entries/drafts; M04d/M04o/M04af: local/team HTTP, Node and both-page/mobile UI. [Read/import](REVIEW_DOCUMENTS.md), [writes](REVIEW_EDITS.md), [discussion](REVIEW_DISCUSSION.md) |
| F13–F15 | identity/access + global-settings; full ACL/CSRF regression and mobile/desktop/light/dark modal |
| F16–F17 | plugin-host/settings, appearance-settings, HTTP client; SDK Node, Workbench E2E, settings/HTTP contracts |
| F18–F22 | dialogue-controller/drafts + dialogue-editor; revision/import E2E, failed/empty files, mobile tree, navigation/late-result rejection |
| F23, F29 | editor-comments/dialogue-controller: new v1 service-authorized API, old routes removed; M04a schema/tests |
| F24–F28 | Existing editor-composition panels; preserved HTML/handlers, full access/import regression; UI changes without new writes |
| F30 | editor-tasks; real create/detail/reply/status, literal text, select, widths/both themes |
| F31–F34 | Notifications/Chat/Presence/Statistics: M04 v1 contracts, ACL/socket regression and preserved HTML bindings; [presence](PRESENCE.md) |
| F35 | test_glossary local/team: adoption/revision/notes/ACL/rollback; test_glossary_ui: editor/config/review, retry/conflict/draft; viewport/theme regression |
| F36–F37 | dialogue-suggestions; full source, literal suggestions, stale click, entry replacement during AI, abort/timeout |
| F38 | Browser overlay + theme CSS; separate Chromium window, offline closure/draft recovery; system Document PiP requires environmental acceptance |
| F39–F40, F42 | Native implementation unchanged; existing device/SDK/theme tests still run, interactive Windows/games in E09 |
| F41 | Existing tunnel/challenge plugins; offline tests/status settings, no tunnel started |

E08 adds checks that theme callback names remain available after module separation.
This is neither every possible click nor screen-reader acceptance;
critical interactions have separate E2E/controller tests without the whole page.

## Behavior map after E09

F17: Web API 3 + DOM contract 1, validator, slots/tokens and working Plum
without JS copies. F38: separate browser CSS, real standalone and preserved
save/draft/close. F39/F42: desktop transport/controller/renderer/preferences/
Windows, handshake/server/project/actor identity, real Tk/GDI tested
separately. F40 preserves Local Device API/launchers; game launch and Luna
inside a game were not tested. Full evidence/boundaries: [E09_RESULTS](E09_RESULTS.md).


## M05b.3a — F07/F09 addendum

Jobs list/details: JobQueries/v1 replaces SQL/runner reads in HTTP; credentials
authorization and all sections share one snapshot. Bounded list/latest/filter,
attempts/explicit results, compacted_at. Local/team acceptance and queue-UI regression:
[JOB_QUERIES](JOB_QUERIES.md). Retention remains M05b.3b work at this checkpoint.
