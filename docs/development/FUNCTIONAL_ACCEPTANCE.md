# E11.1 — historical functional evidence matrix

> **Historical checkpoint — reviewed 27 October 2026.** Dates, versions, counts and acceptance results below describe the original recorded scope. They are preserved as history and do not certify the current package, provider availability or every platform. Where an execution date was not recorded, this review date does not supply one. Use current implementation files and release-specific evidence for present behavior.


Status 2026-10-04: **partial**. This summarizes the historical F01–F42 evidence without redefining features or marking entire rows PASS. Exact original 52KB matrix/journal is retained in the maintainer's 2026-10-26 documentation archive. HTTP acceptance is not UI acceptance; desktop browsers with small viewports are not physical phones/onscreen keyboards. Test names are relative to tests/. Current product instructions live in [the English manual](../en/README.md).

## Accepted subsets at this date

[H04](H04_RESULTS.md): 2083 distinct backend PASS+11 native SKIP, Node 249 PASS, UI 551 distinct PASS after targeted fixes, team/TLS and release smoke V31 PASS. Separate [native reacceptance](R02_NATIVE_RESULTS.md): 42 PASS, no skips, including the 11 excluded H04 cases. [Scale](R02_SCALE_RESULTS.md): 2000 projects/3000 files, three engines; [historical baseline](R02_BASELINE_RESULTS.md): 1000 files/500 projects, 127 backend+37 dependent UI PASS. [History](R02_JOB_HISTORY_RESULTS.md): 10,000 jobs/batches, 9900 detached, 100 archive pages, SQL scope before materialization; 131 backend+42 UI PASS. [HTTPS load](R02_TEAM_LOAD_RESULTS.md): 8 accounts, 1000 files, 180 s, 547 edits/retries. [Longer sessions](R02_SESSION_RESULTS.md): 8 clients/900 s, 2375 edits/retries, 11,883 work HTTP 200; separate 2 sockets/900 s idle with conflict/reconnect/revoke. These are separate scopes, not a newly repeated full H04 or whole R02 acceptance.

## Per-feature evidence and remaining boundaries

| ID | Verified scope | Still outside that acceptance |
|---|---|---|
| F01 | Authorized dashboard/project list, grant/revoke, filters, retry, empty/literal UI; large-list/baseline/job-history/HTTPS subsets | Physical phones, hours-long sessions, representative imported projects, provider-load ETA |
| F02 | Project/ZIP import ACL, retry, collision, rollback, wizard recovery; process death around publication/commit, migration ownership, 1000 mixed files and actual import bounds | Physical keyboard/phone, power failure, representative load; manual copies/old pending imports without ownership proof need review |
| F03 | Atomic configuration, CAS/retry, adoption, provider snapshot, samples, languages; two-panel conflicts, late replies, three-engine keyboard | Physical phones, other adapters/samples, paid providers; external edits before adoption are not transactional |
| F04 | Status/retirement/delete retain/files, SQL/storage failure, retry, pagination; actual crash/reconcile/cleanup, two-admin/API/browser races | Power/media failure, hostile concurrent filesystem changes, physical devices, long sessions/load |
| F05 | Format/recipe roundtrips, create/reopen/delete/update, JSON/XML/CSV/SC/Unity forms and plugin config, keyboard/filechooser/focus/late replies in 3 engines | Physical phone keyboard, large samples |
| F06 | Translator actual-file paths/selection/preview/empty project, 161 then 3000-file lists, stable DOM, history/jobs/archive | Physical touch, long sessions, representative mixed provider/UI load; table not virtualized |
| F07 | Job CAS/ABA/replay, reset/import, global pause/start/dry run/retention, received results, keyboard/file-menu actions, export batching without new paid attempts | Physical devices, Linux/power-loss cases beyond recorded subsets |
| F08 | Translation-preview current session/revision/language/glossary/errors, no hidden retry/write, cost/late-draft protection | Actual paid APIs, physical phones |
| F09 | Diagnostics pages/filters/redaction/schema/ACL, clear/replay/partial rotation/history | Physical phone/screen reader, Linux, large-log measurements, power failure |
| F10 | Source list/read/path ACL, 161-source picker, preview and recipe-source UI | Physical phone/native select/keyboard, maximum-size UI |
| F11 | Actual edited/output ZIPs, post-build authorization, limits/cleanup, download UI | Real phone download, large archives/client RAM |
| F12 | Reviewed new/output/existing documents, ACL/conflicts/limits/snapshots/formats, review edit UI | Physical phones, maximal documents, nonvirtualized DOM, power failure/external file changes |
| F13 | Own account/password credential CAS, reset/revoke, rollback/lost ACK, bearer/socket, schema and actual form | Physical password manager/onscreen keyboard |
| F14 | Accounts/roles/ACL, validation, current sessions, SQL rollback/CSRF and actual administration UI | Physical devices, long-duration load; no separate account-admin panel inside dialogue editor |
| F15 | Global settings CAS/receipt/atomic failures/restart authorization; actual packaged Windows/Linux local/team restart | Additional supported platforms/deployment conditions; actual restart proofs are linked in R01/R02 reports |
| F16 | Plugin manifest/SDK/state/lifecycle, Workbench/public author integration | Independent blind third-party author trial, not merely technical E11.2 |
| F17 | Theme API/DOM/CSS, selection, migration, Neko/Plum/Author Mint across 3 engines | Physical Android/iOS/Safari, actual screen reader |
| F18 | ID-based document import/sync plans, batches, lost/malformed ACK, stop, late preview/refresh, drafts | Representative large inputs/full queue, team load, physical keyboard |
| F19 | File groups/drawers/overflow/CRUD/IDs/keyboard, local/team ACL, validation/conflicts/foreign IDs, filter/search | Actual phone/large projects, presence interruption |
| F20 | File workflow/shared ranks, current ACL/activity, metadata independence, translator/editor transitions | Actual phone, large team, concurrent administrators beyond bounded tests |
| F21 | Canonical revision/autosave/lock/conflict, retry/reload, late acknowledgements, current draft and realtime | Physical keyboard, phone focus/network loss |
| F22 | Bounded batch preview/apply/regex, CAS/retry, client/review integration | Physical phone/keyboard, maximal limits, long sessions |
| F23 | Dialogue history/discussion authorization, limits/ties, review separation and Info/history UI | Real phone/large history; offset pagination is not a concurrent-change snapshot |
| F24 | Speaker/avatar exact-name mapping, atomic replace, legacy/current ACL, upload/retry/drafts, shared image validation | Physical photo picker/screen reader; administrator CAS not implemented; historical images not re-decoded |
| F25 | Attachment durable operations, concurrent retry, uncertain commit, cleanup/restart/expiry, ACL/events, image validation | Physical iOS/Android/touch, power loss; client Blob/operation ID stay tab-memory scoped |
| F26 | Guest challenge/password/current policy, disable/retire races, CSRF/IP/limiter, session/socket/edit/download | Real challenge provider, phone keyboard/file save, load/large exports |
| F27 | Project Info current ACL/guest/password rotation, conflict/idempotency/rollback/shared metadata | Phone/screen reader; no durable draft/realtime; value revision is not history; personal notes are separate |
| F28 | Project roles v1/local/team, types/ACL/rollback, old-route removal, administration UI | Phone, long multi-admin load; panel belongs in Global Settings, not restored legacy editor panel |
| F29 | Dialogue comments transactions/retry/guest/ACL, pages/around/global metadata, actual mention/link UI | Real phone/reader/large thread; token/draft do not survive reload; read state stays browser-local |
| F30 | Tasks/replies CAS/retry/rollback/ACL, pages/read state, actual mobile light/dark UI | Physical phone/reader, long sessions/load; no durable draft after reload |
| F31 | Personal notification consistent list/count/signed snapshots, grant/revoke/retire, new-arrival retry | Phone background/screen reader, large archive performance |
| F32 | Global DM/project groups, CAS/read boundaries/paging, receipts/outbox/restart, realtime | Physical devices/long background/large groups/power failure; sessionStorage is tab-scoped, ordinary drafts memory-only |
| F33 | Presence ID/ACK/schema, multiple tabs, guest/member, password/revoke/shutdown/disconnect, real TLS reconnect/logout | Phones/hours-long background/network/large team; idle UI updates after revoke remain limited; socket cookie token rechecked in registry |
| F34 | Project/public/private statistics, independent stage counters, Unicode, orphan metadata, typed authorization | Physical phones/readers, multimillion projects, long load; functional sample, not benchmark |
| F35 | Shared glossary/adoption/notes/revisions/ACL; editor/configuration/review conflict/retry/drafts/import-export | Actual phone file picker/download/keyboard, long sessions |
| F36 | Exact/fuzzy/locale/source/race/literal TM in both clients and optional review slot | Human usefulness review on representative corpus, physical keyboard/reader; optional review test does not make that slot present in Neko |
| F37 | Dialogue AI current context/ACL/bounds/revocation/no automatic retry, three-engine UI/draft protection | Paid providers, physical phone/reader |
| F38 | Standalone browser overlay CSS, close/offline draft, three-engine text/stylesheet behavior | System Document PiP, Safari/iOS, DPI/monitors, physical keyboard/reader/devices |
| F39 | Real Windows Tk/GDI with separate HTTP/SSE, autosave/themes/preferences/offline/restart/lost ACK | Visible interactive Windows, DPI/monitors, game, long editing; desktop tool did not expose Tk for visual acceptance |
| F40 | OverlayWindows v1, local authorization, device tokens/launcher, hook discovery/index/cache | Actual in-game Hook/Luna; no game in tests |
| F41 | Cloudflare plugin visibility/challenge/binary integrity | Actual public tunnel/proxy; regression does not open public network |
| F42 | Native CSS/preferences/identity, explicit resumable migration | Full native interaction/system dictionary on target device |

## Interpreting coverage

All data was synthetic; providers were mocked/offline and public deployment/live accounts are not implied. No whole F01–F42 PASS label follows from the table. Retired host endpoints are removed; C06/C10/C12 remain explicit [data import](DATA_ADOPTION.md), not runtime compatibility aliases. Separate environmental/release conditions remain in [RELEASE_READINESS](RELEASE_READINESS.md). Original per-batch counts and all partial/failed histories remain archived rather than being rewritten as successful current runs.

## Recorded per-feature test index

These are historical suite references, not a claim that each entire feature passed.

- F01: `test_dashboard_http.py`, `test_project_list_ui.cjs`, `test_dashboard_list_ui.cjs`
- F02: `test_projects_http.py`, `test_project_imports.py`, `test_project_storage.py`, `test_admin_workflows_ui.cjs`
- F03: `test_project_configuration.py`, `test_project_settings_ui.cjs`, `test_admin_workflows_ui.cjs`
- F04: `test_projects_http.py`, `test_project_retirement.py`, `test_project_list_ui.cjs`, `test_admin_workflows_ui.cjs`, `test_project_retirement_recovery.py`
- F05: `test_formats.py`, `test_new_author.py`, `test_admin_workflows_ui.cjs`, `test_recipe_store.py`
- F06: `test_plugin_app.py`, `test_jobs_ui.cjs`, `test_translator_list_ui.cjs`
- F07: `test_job_controls.py`, `test_migrations.py`, `test_job_controls_ui.cjs`, `test_jobs.py`, `test_jobs_ui.cjs`, `test_job_submissions.py`, `test_job_submissions_ui.cjs`, `test_queue_controls.py`, `test_queue_controls_client.cjs`, `test_queue_controls_ui.cjs`, `test_queue_starts.py`, `test_queue_starts_ui.cjs`, `test_job_queries.py`, `test_job_retention.py`, `test_export_batches.py`, `test_edit_service.py`
- F08: `test_translation_previews.py`, `test_translation_preview_client.cjs`, `test_translation_previews_ui.cjs`, `test_provider_plugins.py`, `test_project_languages.py`, `test_new_author.py`
- F09: `test_translation_diagnostics.py`, `test_translation_diagnostics_client.cjs`, `test_translation_diagnostics_ui.cjs`, `test_jobs.py`, `test_operations.py`, `test_frontend_ui.cjs`
- F10: `test_access_policy.py`, `test_project_storage.py`, `test_recipe_sources.py`, `test_recipe_sources_ui.cjs`
- F11: `test_project_exports.py`, `test_project_exports_ui.cjs`, `test_document_transfers.py`, `test_document_transfers_ui.cjs`, `test_jobs.py`
- F12: `test_review_edits_ui.cjs`, `test_review_comment_pages.py`, `test_review_comment_pages_ui.cjs`, `test_review_mobile_ui.cjs`
- F13: `test_self_account.py`, `test_self_account_ui.cjs`, `test_http_security.py`, `test_security_bootstrap.py`, `test_admin_workflows_ui.cjs`, `test_sessions.py`, `test_sessions_ui.cjs`, `test_self_account_form_ui.cjs`
- F14: `test_projects_http.py`, `test_http_security.py`, `test_accounts_http.py`, `test_admin_workflows_ui.cjs`, `test_project_members_http.py`
- F15: `test_global_settings.py`, `test_global_settings_ui.cjs`, `test_http_security.py`, `test_bootstrap.py`, `test_process_operations.py`, `test_process_client.cjs`, `test_process_operations_ui.cjs`
- F16: `test_plugins.py`, `test_plugin_contract.py`, `test_sdk_services.py`, `test_sdk_state.py`, `test_plugin_extension_ui.cjs`
- F17: `test_appearance.py`, `test_theme_contract.py`
- F18: `test_document_imports.py`, `test_document_transfers.py`, `test_frontend_ui.cjs`, `test_file_catalog.py`, `test_file_catalog_ui.cjs`
- F19: `test_frontend_ui.cjs`, `test_file_groups_http.py`, `test_dialogue_queries_http.py`, `test_dialogue_queries_ui.cjs`
- F20: `test_file_workflow_http.py`, `test_file_workflow_ui.cjs`
- F21: `test_edit_service.py`, `test_edits_http.py`, `test_edit_conflicts_ui.cjs`, `test_review_mobile_ui.cjs`
- F22: `test_batch_edits_http.py`, `test_bounded_replace.py`, `test_batch_edit_client.cjs`, `test_batch_edits_ui.cjs`, `test_replace_scope_ui.cjs`
- F23: `test_dialogue_discussion.py`, `test_edit_service.py`, `test_edits_http.py`, `test_history_info_http.py`, `test_history_info_ui.cjs`
- F24: `test_speaker_avatars.py`, `test_speaker_avatars_ui.cjs`
- F25: `test_attachments.py`, `test_migrations.py`, `test_collaboration_ui.cjs`
- F26: `test_guest_entry.py`, `test_guest_access_ui.cjs`
- F27: `test_project_info.py`, `test_history_info_ui.cjs`
- F28: `test_project_roles_http.py`, `test_projects_http.py`, `test_admin_workflows_ui.cjs`
- F29: `test_dialogue_discussion.py`, `test_comment_pages.py`, `test_comment_pages_ui.cjs`, `test_history_info_ui.cjs`, `test_notifications_presence_ui.cjs`
- F30: `test_tasks.py`, `test_collaboration_http.py`, `test_tasks_ui.cjs`, `test_frontend_ui.cjs`, `test_tasks_list_ui.cjs`, `test_task_pages.py`, `test_task_replies.py`, `test_task_replies_ui.cjs`
- F31: `test_notifications.py`, `test_notifications_presence_ui.cjs`, `test_task_notifications_ui.cjs`
- F32: `test_chat.py`, `test_migrations.py`, `test_collaboration_ui.cjs`
- F33: `test_presence_workflow.py`, `test_presence_client.cjs`, `test_notifications_presence_ui.cjs`
- F34: `test_statistics_http.py`, `test_statistics_ui.cjs`
- F35: `test_glossary.py`, `test_glossary_ui.cjs`, `test_glossary_csv.cjs`, `test_glossary_transfer_ui.cjs`
- F36: `test_translation_memory.py`, `test_translation_memory_web.py`, `test_translation_memory_ui.cjs`
- F37: `test_dialogue_translation.py`, `test_dialogue_translation_ui.cjs`
- F38: `test_frontend_ui.cjs`, `test_themes_ui.cjs`, `test_overlay_windows_ui.cjs`, `test_overlay_window_client.cjs`, `test_win32_overlay.py`
- F39: `test_native_client.py`, `test_native_overlay_theme.py`, `test_overlay_close.py`, `test_native_preferences.py`, `test_native_workflow.py`
- F40: `test_overlay_windows.py`, `test_http_security.py`, `test_sdk_integrations.py`, `test_operations.py`
- F41: `test_cloudflare_plugins.py`, `test_plugin_app.py`
- F42: `test_native_overlay_theme.py`, `test_native_client.py`, `test_native_preferences.py`
