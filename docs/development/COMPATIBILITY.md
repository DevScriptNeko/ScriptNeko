# Compatibility and transitional-debt ledger

> **Historical checkpoint — reviewed 27 October 2026.** Dates, versions, counts and acceptance results below describe the original recorded scope. They are preserved as history and do not certify the current package, provider availability or every platform. Where an execution date was not recorded, this review date does not supply one. Use current implementation files and release-specific evidence for present behavior.


Update2026-10-03: K00–K07 from the [foundation audit](FOUNDATIONS_AUDIT.md), H04 and
E11.3 are complete. Physical-device acceptance remains E11.1. Each resource has
one current contract, no retired-API aliases. Historical reads belong only to
explicit migration/import/recovery, not ordinary application reads/writes.
Historical regression:[H04](H04_RESULTS.md); current V3 acceptance:
[ACCEPTANCE](../v3/ACCEPTANCE.md).

V3 has one project workspace/controller, static/project-configuration.js. Project
cards open Settings with captured project ID; old dashboard configuration popup/
global handlers are removed. Wizard retains shared parser/configuration reads.
Glossary has its own screen/aggregate; translation samples use TranslationPreviews/v1.
No old-handler aliases or second configuration form/API.
[Current panel](PROJECT_SETTINGS.md),[project links](../v3/PROJECT_LINKS.md).

| Area | Current contract/migration evidence |
|---|---|
|Configuration|Schema2, one PLUGINS owner;[K01](CONFIGURATION_SCHEMA.md)|
|Recipes|templates only, storeV3, definition2;[K02](RECIPE_DEFINITION_MIGRATION.md)|
|Devices|Local Device API 2/tokenv2, ID-based;[K03](LOCAL_DEVICE_SDK.md)|
|Installation|Explicit argument→environment→system directory;[K04](DATA_DIRECTORY.md)|
|Data adoption|Queue/context/avatars in canonical stores;[K05](DATA_ADOPTION.md)|
|Browser|ID-owned drafts/commands, explicit historical-content recovery;[K06](BROWSER_DRAFTS.md)|
|Relationships/identity|SQLiteV31 milestone, project_id/document_id, no folder-or-ID selector;[K07](PROJECT_ID_RELATIONS.md),[clock repair](H04_RESULTS.md)|

The E11/M01–M06 entries below are dated migration history, not current signatures.
Full original journal is retained in the maintainer's2026-10-26 documentation
archive. Current policy/table and meaningful API/data boundaries remain below;
full resource contracts are linked. Original2026-09-22 review covered active
allowlisted imports/callers/tests, excluding vendors/private data/backups/nested
translator. Absence of TODO/FIXME did not establish absence of debt.

## Maintenance policy

Owner means subsystem-maintainer role, not a named person. Accepting a change
includes its tests/migration responsibility. Application, SDK, DB, format/theme
versions are independent. The2026-10-01 policy maintains one implementation/
current contract per area. No fields, aliases or fallbacks merely to keep retired
interfaces. Move consumers/data, document, then remove old contract. H03a uses
project_id/projectId instead of project, not alongside it.

The2026-09-23 decision superseded earlier promises to retain aliases until app/
SDK 2.0 or a full release cycle. Every change inventories/migrates consumers,
tests the new contract and removes old entry points. External authors receive
replacement instructions. API changes never authorize deleting features/data;
data migration needs its own contract/tested restore. Current Format/native CSS
API 1 are not obsolete merely because another contract has a higher number.

## Current C01–C15 accounting

| ID/boundary | Current behavior and preservation rules | Evidence/owner |
|---|---|---|
|C01 plugin_api.py|Removed M05c.2a; H03a API 2/SDK 2 replaces API 1/project field, no alias|test_compatibility.py, test_plugin_contract.py;[SDK](PLUGIN_SDK.md); SDK complete|
|C02 public_tunnel.tunnel_manager|Removed M05c.2a; registry actions are sole host entry; Quick Tunnel owns process in setup|Cloudflare isolation/auth/shutdown/bootstrap tests; integration complete|
|C03 native_overlay.py|NativeOverlay import alias removed M06.1; real NativeLauncher CLI remains, implementation scriptneko.desktop|Headless --help/native-theme tests; desktop alias removed, CLI retained|
|C04 MSG/TemplateManager|MSG alias removed M06.1, root template_manager M06.3a; ProjectRecipes gets explicit catalog/store; Format API retained|Author/recipe/store tests;[RECIPES](RECIPES.md); format facade removal complete|
|C05 translator.process_single_file|Removed with translation_service in M05c.1; JobSubmissions, durable runner/shared dispatch own execution|Edit HTTP/jobs tests; translator complete|
|C06 .progress/.done runtime reads|K05a runtime reads only SQLite; one-time adoption persists evidence/conflicts, not continuous scans|Queue/jobs/dashboard/restore tests;[QUEUE_MIGRATION](QUEUE_MIGRATION.md); original files retained|
|C07 implicit Config()/paths|M06.3a requires Config(path), removes data_paths/beside-code constants; project_path gets explicit projects_root; DataPaths CLI/factory selection retained|Security/storage/bootstrap tests; implicit-path removal complete|
|C08 db_mysql/fallback DB path|Removed M06.2c after every consumer moved; explicit migrations, transactional FirstAdministrator, FixtureData, no alias/data deletion|Bootstrap/account/role/retirement tests;[remainder map](M06_REMAINDERS.md); historical tables separately C10|
|C09 scriptneko.runtime scoped proxy|Removed M06.3b1–3 with bind/ContextVar proxies; explicit registries/sessions; HTTP uses app, test helper only current_app|Appearance/plugin/security/bootstrap checks; worker Flask app context retained|
|C10 projects.json/historical tables|One-time adoption/hash validation; SQLite sole current writer; TM/glossary historical data and paired-upgrade/restore evidence retained|Migration/project/recovery tests;[DATA_ADOPTION](DATA_ADOPTION.md); deletion requires separate policy/migration|
|C11 web theme API 1/2|Removed M05c.2b; required API 3 at that milestone, DOM1 independent; invalid old selection reports migration/falls back to Neko without deleting config/files|Appearance/theme/browser tests; later current contract:[APPEARANCE](../APPEARANCE.md)|
|C12 old native preferences|Explicit import after handshake/instance lock; resumable two-file journal, no overwriting changed targets; drafts require comparison, old request/revision not transferred|Preferences/client/bootstrap/close/recovery/Tk tests;[DATA_ADOPTION](DATA_ADOPTION.md); importer/originals retained|
|C13 HTTP/JS globals|M06 removes LegacyWeb, old wrappers/window replacement, unsafe inline menus, duplicate tree bindings/dead CSS and api/api_admin; HTML pages/current SDK retained as explicit adapters|Frontend/API-client tests;[route classification](M06_REMAINDERS.md); M06.4 complete|
|C14 legacy_en_pl preset|Retired from current API/execution; V40 preserves project instructions into default/custom prompt modes, configv3 into default_project_prompt; frozen AI requests untouched|Prompt/language/configuration tests; data migration, no runtime alias/compatibility mode|
|C15 old plugin/theme host APIs|H03 removed7 old operations; v1 settings/catalog/actions, project ID in URL, payload-only body; H03a API 2/SDK 2 project_id/projectId, V20 persisted-request migration; H01/H02 conditional writes|[HOST_API_V1](HOST_API_V1.md), host/SDK tests/checker without HOST_API exceptions; H04 complete|

Check actual current test names before contract changes; this ledger lists suites,
not every OS/device combination. Architectural AST checks are not a sandbox:
dynamic imports, attribute access and externally loaded code are not all detected.
Trusted Python/JS retains process privileges.

## Initial E11.3 cleanup

Host/factory/tools adopted scriptneko.sdk; private callback machinery remained
explicit internal imports. Architecture checks added tools/private-SDK/false-prefix
checks while allowing relative plugin helpers such as .config. M05c.2a later
removed plugin_api/test exceptions and enforced removed public_tunnel/translator/
translation_service imports across layers. Installation verifies app.py origin
through find_spec without importing launcher, plus package/venv origin. Unused
_CONFIG_WRITE_LOCK/process_single_file imports removed, instance Config locks
retained. Regression coverage included old signatures/class identity, import
boundaries, Cloudflare ownership, launcher origin, historical progress. Root HTTP/auth/
collaboration modules were not split mechanically; future extraction moves real
operations with authorization/transaction tests, not arbitrary public-facade deletion.

## Historical migration map

These condensed dated entries preserve replacement identities and data semantics.
They do not reinstate the old signatures. Exact working-journal prose remains archived.

| Milestone | Retired/current boundary and retained behavior | Full contract |
|---|---|---|
|F28 roles|Removed editor user_roles/admin roles writes; GET/PUT projects/{project_id}/members/{user_id}/roles; ID-based paginated selectors|[PROJECT_ROLES](PROJECT_ROLES.md)|
|M02a accounts|Removed /admin/users, create, password, toggle; v1 users GET/POST/password PUT/activation PUT; create201/Location, no hash in public DTO|[ACCOUNTS](ACCOUNTS.md)|
|M02b membership|Removed /admin/access/{folder} grant/revoke; Projects members GET/PUT/DELETE,204 empty response; roles separate from grant|[PROJECT_MEMBERS](PROJECT_MEMBERS.md)|
|M03a projects|Removed /project/set_status and /project/delete; PATCH project status, DELETE project with explicit delete_folder; ID-based retirement|[PROJECT_LIST_AND_RETIREMENT](PROJECT_LIST_AND_RETIREMENT.md)|
|M03b dashboard|Removed /status; GET /api/v1/dashboard with current ACL even for processing state, allowlisted job fields, one scanner adapter|[DASHBOARD](DASHBOARD.md)|
|M03c import|Removed /projects/create, init_upload, finalize and unused new_folder/extract_zip; Projects create/imports/finalize, staged ZIP, occupied409, no merge, Unicode preserved, actor-bound retry|[PROJECT_IMPORTS](PROJECT_IMPORTS.md)|
|M03d configuration|Removed get_data/save_data/get_sample_line/configure_legacy; ID configuration GET/PATCH with revision and sample GET, one metadata aggregate/shared translator snapshot|[PROJECT_CONFIGURATION](PROJECT_CONFIGURATION.md)|
|E11 recipe forms|Historical absent gender_column default1 versus explicit null; independent speaker/gender/target/id controls, CSV textual IDs, JSON collection/filter/required/target, XML XPath/namespaces. Later definition2 explicitly replaces old defaults|[FORMATS](FORMATS.md),[definition migration](RECIPE_DEFINITION_MIGRATION.md)|
|E11 recipe files/groups|name remained recipe identity, UUID filenames/atomic samples; initial group upsert/facades later replaced by M04j CAS/operation IDs|[RECIPES](RECIPES.md),[FILE_GROUPS](FILE_GROUPS.md)|
|E11 search/workflow|Initial filter_entries ids/optional matches and file filters moved to shared queries; folder-based non-CAS workflow later replaced by document-ID FileWorkflow|[DIALOGUE_QUERIES](DIALOGUE_QUERIES.md),[FILE_WORKFLOW](FILE_WORKFLOW.md)|
|E11 notification/statistics/settings|Original presence/statistics/global popup implementations are historical; later versioned streams, canonical statistic stage counts, one V3 configuration controller supersede them|[NOTIFICATIONS](NOTIFICATIONS.md),[PRESENCE](PRESENCE.md),[STATISTICS](STATISTICS.md),[PROJECT_SETTINGS](PROJECT_SETTINGS.md)|
|E11 personal notes/history|No silent old-folder note adoption/deletion; notes ownership became versioned. Info stays plain text, empty string explicitly clears; later v1/history ownership protects drafts/late replies|[PERSONAL_NOTES](PERSONAL_NOTES.md),[HISTORY_AND_PROJECT_INFO](HISTORY_AND_PROJECT_INFO.md)|
|M04a discussion|Removed editor comments/history/recent_edits routes; ID-based dialogue discussion/activity, canonical ACL/pages/receipts|[DIALOGUE_DISCUSSION](DIALOGUE_DISCUSSION.md)|
|M04b tasks|v1 project tasks and task comments/detail mutations replace old routes; one canonical writer, operation IDs/revisions, notification transaction|[TASKS](TASKS.md)|
|M04c Info|GET/PATCH project info replaces editor project_info GET/POST; revision conflict, plain text, no separate notes store|[PROJECT_INFO](PROJECT_INFO.md)|
|M04d review|Removed /history/{key},/comments/{key},/comments/delete; project/document/entry review routes, correct review namespace|[REVIEW_DISCUSSION](REVIEW_DISCUSSION.md)|
|R02/F12.1 review pages|OpenAPI2 bounded limit/offset/last/around, total; no full-list alias; global count/navigation/clamp after DELETE|[REVIEW_DISCUSSION](REVIEW_DISCUSSION.md)|
|M04e catalog|Removed editor files/entry routes; v1 project files and entry-location, ID catalog metadata, no hidden import|[FILE_CATALOG](FILE_CATALOG.md)|
|M04f exports|Removed download_edited/project download_output/_build_editor_export_zip; canonical current authorized exports, bounded spool/cleanup|[PROJECT_EXPORTS](PROJECT_EXPORTS.md)|
|M04g guests|Six guest_edit/guest_password/download_access reads/writes→one guest-access GET/PATCH; atomic policy/revision, hash outside transaction, current ACL|[GUEST_ACCESS_ADMIN](GUEST_ACCESS_ADMIN.md)|
|M04h flags|Six chat_enabled/user_uploads/stats_public operations/setters→project features GET/PATCH; no duplicated settings writer|[PROJECT_FEATURES](PROJECT_FEATURES.md)|
|M04i statistics|Old stats/page_stats→statistics summary/page; one projection/current authorization and independent stage semantics|[STATISTICS](STATISTICS.md)|
|M04j groups|Old editor groups/facades→v1 file-groups; revision/operation_id, create not upsert, ordered IDs/no filesystem moves|[FILE_GROUPS](FILE_GROUPS.md)|
|M04k workflow|Old file_status/pipeline_status/assign/project_users→document-ID workflow revision/CAS/retry; shared ranks and current grants|[FILE_WORKFLOW](FILE_WORKFLOW.md)|
|M04l query reads|Removed editor dialogues/search/filter_entries/filter_files; v1 project/document IDs, bounded pages, snapshot changes, standalone/guest consumers migrated|[DIALOGUE_QUERIES](DIALOGUE_QUERIES.md)|
|M04m entry writes|Removed save/lock/entry_status and DB facades; canonical EntryEdits commands, current revisions/operation IDs and stable draft/uncertainty|[EDITS](EDITS.md)|
|M04n batch|Removed bulk_replace/copy_source_to_target and facade; bounded BatchEdits preview/apply, shared EditService, no second writer|[BATCH_EDITS](BATCH_EDITS.md)|
|M04o review writes|Removed /review/save/review_save_data; ID-based target-only batch through EditService, atomic conflict/retry|[REVIEW_EDITS](REVIEW_EDITS.md)|
|M04p native save|Removed native_overlay/save/Editing.request; device-native PATCH by project/document/entry IDs, separate credential scope|[NATIVE_EDITS](NATIVE_EDITS.md)|
|M04q reads|Removed native handshake/state/events folder routes; ID-based discovery/state/SSE; K03 later requires API 2/tokenv2|[NATIVE_READS](NATIVE_READS.md)|
|M04r pairing|Removed local_credentials/native launch routes; v1 issue/revoke/launch, current direct-loopback credential/process ownership|[DEVICE_CONNECTIONS](DEVICE_CONNECTIONS.md)|
|M04 s hook|Removed hook_translate/root local_devices/LOCAL_API bypass/cache facades; authenticated discovery/POST, SDK-generated Luna, original-on-error; K03 supersedes API 1|[HOOK_LOOKUP](HOOK_LOOKUP.md),[LOCAL_DEVICE_SDK](LOCAL_DEVICE_SDK.md)|
|M04t browser hook|Removed hook_index/db facade; complete all-entry paginated hook-index, snapshot conflict/generation/latest-message behavior, not translated-only device lookup|[BROWSER_HOOK](BROWSER_HOOK.md)|
|M04v glossary|Removed folder/editor glossary routes; shared pair-aware aggregate, term/notes revisions, explicit import/current ACL|[GLOSSARY](GLOSSARY.md)|
|M04w AI suggestion|Removed ai_translate; translation-suggestions source/target/context limits, current permission, no hidden retry/charge, draft protection|[DIALOGUE_TRANSLATION](DIALOGUE_TRANSLATION.md)|
|M04x notifications|Old list/read/read_all→v1 notifications/read-state; consistent unread/list/ACL, signed mark-all snapshot, arrival-safe replay|[NOTIFICATIONS](NOTIFICATIONS.md)|
|M04y speakers|Removed name-based speaker/avatar routes; project speaker IDs/exact names, atomic image publication/current ACL|[SPEAKER_AVATARS](SPEAKER_AVATARS.md)|
|M04z attachments|Removed old attachment/file/image-editor transports; durable ID operations, validated staging, reservations, retry/cleanup/events|[ATTACHMENTS](ATTACHMENTS.md)|
|M04aa documents|Removed sync/import preview/apply routes; v1 import-plans, reviewed choices/source revision, actor-bound receipts and local drafts|[DOCUMENT_IMPORTS](DOCUMENT_IMPORTS.md)|
|M04ab chat|Removed12 old users/thread/send/read/group operations; Chatv1 with global DMs/project groups, receipts/read boundaries/CAS/outbox|[CHAT](CHAT.md)|
|M04ac guest login|Removed guest_login; project-ID guest-session, password+challenge or exact guest-link token, policy stamps and current grants|[GUEST_ENTRY](GUEST_ENTRY.md)|
|M04ad system overlay|Removed overlay_window; local-overlay-windows registration/session ownership, style/move/close/restore, no foreign-window control|[OVERLAY_WINDOWS](OVERLAY_WINDOWS.md)|
|M04ae presence|Removed root presence/realtime_access/LegacyWeb handlers; presence.v1.join/select and account.v1 streams, versioned project IDs/ACK/current grants|[PRESENCE](PRESENCE.md)|
|M04af review preparation|Removed review/get_data; ID review-documents preparation/read, adopt only new units, snapshot/pages/current membership|[REVIEW_DOCUMENTS](REVIEW_DOCUMENTS.md)|
|M04ag samples|Removed projects/list_files/read_file/utils list_project_folders; Projectsv1, ID recipe-sources, admin storage-folder hints, occupied names rejected|[RECIPE_SOURCES](RECIPE_SOURCES.md)|
|M04ah.1 preview|Removed templates/preview; recipes/preview5-unit DTO and samples/decode octet-stream, shared encoding/BOM, no read-time persistence|[RECIPE_PREVIEWS](RECIPE_PREVIEWS.md)|
|M04ah.2 recipe store|Removed templates list/get/save/delete; Recipesv1 revision/operation_id, null create, Projectsv1 associations|[RECIPES](RECIPES.md)|
|M04ai.1 own account|Removed /me,/me/password; account GET/password POST, credential CAS/relogin|[SELF_ACCOUNT](SELF_ACCOUNT.md)|
|M04ai.2 sessions|Removed POST login/logout; GET login remains current view, sessions_v1.login_page; registry-backed session commands/revocation|[SESSIONS](SESSIONS.md)|
|M04aj global settings|Removed get_config/save_config/public_settings/validate_settings; conditional settings GET/PATCH, revision/atomic last receipt|[GLOBAL_SETTINGS](GLOBAL_SETTINGS.md)|
|M04ak.1 restart|Removed admin/restart/scriptneko_restart; operations process GET/restart POST, current admin, instance/revision receipt, bounded readiness|[PROCESS_OPERATIONS](PROCESS_OPERATIONS.md)|
|M04ak.2 diagnostics|Removed file_logs/logs clear/raw formatter; project translation-attempts pages/filters, redacted structured reads and scoped clear/replay|[TRANSLATION_DIAGNOSTICS](TRANSLATION_DIAGNOSTICS.md)|
|M05a preview|Removed project/test_translation; project translation-previews revision/request_id, bounded one-call cost, unsaved prompt/pair/no persistent mutation|[TRANSLATION_PREVIEWS](TRANSLATION_PREVIEWS.md)|
|M05b.1a controls|V14 control_revision/trigger/job_control_operations; exact revision/operation_id/confirmed retry, canonical state transition/receipt|[JOB_CONTROLS](JOB_CONTROLS.md)|
|M05b.1b submission|Removed file/translate/file/control; project translation-jobs, predecessor CAS, atomic import/job receipt, V15|[JOB_SUBMISSIONS](JOB_SUBMISSIONS.md)|
|M05b.2a pause|Removed /stop/stop_processing; pause-scope then exact job-queue/pause, atomic authorized scope/receipt, V16|[QUEUE_CONTROLS](QUEUE_CONTROLS.md)|
|M05b.2b start|Removed /start/start_processing/_queue_file; durable job-queue/start manifest, continue/stop/local dry-run, V17|[QUEUE_STARTS](QUEUE_STARTS.md)|
|M05b.3a reads|JobQueries solely owns jobs list/detail; bounded metadata/pages/explicit results, SQL scope, no payload materialization for every job|[JOB_QUERIES](JOB_QUERIES.md)|
|M05b.3b retention|Review≤1000 candidates with days/cutoff/revision then exact command; atomic compaction/receipt, retained IDs/history, no unreviewed apply, V18|[JOB_RETENTION](JOB_RETENTION.md)|
|M05c.1 translator facade|Removed translator/translation_service/process_batch; one instance-owned TranslationJobs/shared domain/provider dispatch; no ambient Flask/filesystem writer|[JOB_SUBMISSIONS](JOB_SUBMISSIONS.md),[JOBS](JOBS.md)|
|M05c.2a SDK/tunnel|Removed plugin_api/public_tunnel package imports/allowlist entries; setup-owned Quick Tunnel start/status/stop, host-selected port, independent runtimes; Turnstile separate|[PLUGIN_SDK](PLUGIN_SDK.md),[HOST_API_V1](HOST_API_V1.md)|
|M05c.2b web packages|Retired API 1 implicit Neko layout/API 2 template-static lookup; explicit migration diagnostics/fallback without deleting selection/files; native/Format SDK versions independent|[APPEARANCE](../APPEARANCE.md)|
|R02/F30.2 tasks|Task OpenAPI2 bounded summaries/global counts/detail; PUT read-state, V19, batched browser-state import, old V18 needs paired restore|[TASKS](TASKS.md)|
|R02/F30.3 replies|OpenAPI3 paginated replies, total/limit/offset, last/around comment ID;20/page, old page retained on realtime/draft on failure; V19/receipts/SDK unchanged|[TASKS](TASKS.md)|
|K02c definitions|Required schema 2, canonical XML, explicit CSV gender; storeV3/V22 startup migration, no missing-version/v1 runtime acceptance|[RECIPE_DEFINITION_MIGRATION](RECIPE_DEFINITION_MIGRATION.md)|
|K03 identity|Device API 2/local-device-v2/project_id/--project-id; no old token/folder handshake; configuration2 clears old generations once, repair through pairing, preferences/drafts preserved|[LOCAL_DEVICE_SDK](LOCAL_DEVICE_SDK.md)|
|K04 installation|Removed beside-code file discovery; argument→SCRIPTNEKO_DATA_DIR→system default, explicit offline-tool directory, no SQLite migration/automatic data move|[DATA_DIRECTORY](DATA_DIRECTORY.md)|

## Data and release boundaries

Removed module packaging entries also include obsolete local_devices, presence,
realtime_access; every declared Python module must exist/be allowlisted. Versions
in old entries, including earlier API 1/legacy_key/token 1/theme compatibility
promises, were superseded by later explicit migrations. They do not grant aliases.
Files, accounts, history, TM, receipts, pending intents and original import evidence
remain data. No blanket deletion follows from this ledger. Paired backups/restore
and current per-resource authorization/CAS/idempotency remain mandatory.
Publication/device/environment acceptance are separate from closing code migration.
