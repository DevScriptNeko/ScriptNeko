# Author map

Current English product documentation: [manual index](../en/README.md),
[source map](../en/reference/source-map.md) and
[distribution design](../en/operations/distribution.md).

Current source contracts, reviewed 27 October 2026:

- Host SDK `2.21.0` is declared in `src/scriptneko/sdk/contracts.py`; the SQLite migration registry currently ends at V66.
- The runnable user package omits loose tests and internal documentation. Complete editable source, tests and developer records travel in `system/app/ScriptNeko-source.zip`.
- `tools/build_offline_release.py` emits offline outer format 4 / application manifest 2; the application file inventory is the exact projection defined by `tools/user_distribution.py`.
- The full developer HTML book and selected user handbook have separate build profiles; see [HTML handbook build](HTML_MANUAL.md).

Reference plans and release checkpoints from 26 October 2026:

- [Windows dependency and HTML plan](WINDOWS_RELEASE_AND_HTML_DOCS_2026-10-26_PLAN.md)
  and [closeout results](WINDOWS_RELEASE_AND_HTML_DOCS_2026-10-26_RESULTS.md).
- [HTML handbook build](HTML_MANUAL.md): one Markdown source, offline generated
  pages, reproducible tooling and browser checks.
- [Scoped native release ledger](../licenses/OFFLINE_DEPENDENCY_REVIEW_2026-10-26.json):
  exact runtime/source/notice bindings; no automatic legal guarantee.
- [Madman, first-run, palettes and 50 languages](MADMAN_FIRST_RUN_OFFLINE_50_PLAN.md).

The older dated milestone map below is retained as development history; current
user instructions and release evidence are linked above.

Rewriting VN engine plugins follows the [new design standard and implementation plan](NEW_GAME_PLUGIN_STANDARD.md)
for new projects only, without migrating old projects.

Status on 2026-10-03: K00–K07 and the [full H04 gate](H04_RESULTS.md) were complete.
R02 physical-device acceptance and publication conditions remained open.
The [F01–F42 functional acceptance matrix](FUNCTIONAL_ACCEPTANCE.md) identifies
tests and gaps. The [readiness report](RELEASE_READINESS.md) accounts for the
historical audit; the [compatibility ledger](COMPATIBILITY.md) describes contracts
and explicit migrations. New authors can start with the [walkthrough](AUTHOR_WALKTHROUGH.md).
The repeated [API migration audit](API_MIGRATION_AUDIT.md) found seven remaining
host operations and settings-write gaps. H01 plugin administration and H02 theme
selection were completed. [H03](HOST_API_V1.md) moved that entire scope to v1 and
removed old routes. The [foundation audit](FOUNDATIONS_AUDIT.md) established
K01–K07 before H04. K01, [K02a](PROJECT_RECIPE_ASSIGNMENTS.md),
[K02b](RECIPE_STORAGE_MIGRATION.md) and [K02c](RECIPE_DEFINITION_MIGRATION.md)
were complete. [K03](LOCAL_DEVICE_SDK.md) uses project identity in every device
client. [K04](DATA_DIRECTORY.md) unified data-directory selection in launchers
and tools. K05 closed queue, [context](CONTEXT_MIGRATION.md) and
[avatar](AVATAR_MIGRATION.md) adoption. [K06](BROWSER_DRAFTS.md) owns drafts and
commands; [K07](PROJECT_ID_RELATIONS.md) gives relations ID-based identity.
The model at that milestone was [SQLite V31](DATA_MODEL.md), with the query-clock
fix in [H04](H04_RESULTS.md). This map identifies module boundaries.

| Area | Entry point | Main dependencies | Contract |
|---|---|---|---|
| Global settings | `services/global_settings.py`, SettingsStore port, HTTP v1 and Config | Current session/role, revision, receipt in one file | [GLOBAL_SETTINGS](GLOBAL_SETTINGS.md) |
| MCP / AI integrations | `services/mcp_oauth.py`,`mcp_tools.py`,`mcp_workspace.py`,`mcp_mutations.py`, OAuth/SDK adapters | PKCE, project/write consent, current ACLs and shared transaction; nine base reads and seven base writes | [MCP](MCP.md), [OAuth model](MCP_OAUTH.md), [write acceptance](MCP_WRITE_RESULTS_2026-10-12.md) |
| Plugin administration | `services/plugin_administration.py`, registry/Config port and adapter | Publication authorization, per-resource revision, atomic last receipt, lifecycle outside DB | [PLUGIN_ADMINISTRATION](PLUGIN_ADMINISTRATION.md) |
| Theme selection | `services/appearance_settings.py`, registry/Config port and adapter | Current session/role, selection/catalog revision, atomic last receipt, explicit fallback | [APPEARANCE_SETTINGS](APPEARANCE_SETTINGS.md) |
| Process restart | `services/process_operations.py`, ProcessControl port, launcher adapter | Current session, instance ID, receipt, bounded polling | [PROCESS_OPERATIONS](PROCESS_OPERATIONS.md) |
| Attempt history/diagnostics | `services/translation_diagnostics.py`, SQL projection, DiagnosticFiles port | Current administrator session, pages/filters, revision and active-log cleanup receipt | [TRANSLATION_DIAGNOSTICS](TRANSLATION_DIAGNOSTICS.md) |
| Translation preview | `services/translation_previews.py`, shared Provider port, HTTP v1 | Prompt/language draft, current session, revision, one call without retry | [TRANSLATION_PREVIEWS](TRANSLATION_PREVIEWS.md) |
| Job creation/reset | `services/job_submissions.py`,`adapters/job_preparation.py`, shared `TranslationJobs.prepare_file/publish_file` | Atomic import, predecessor CAS, V15 receipt | [JOB_SUBMISSIONS](JOB_SUBMISSIONS.md) |
| Global pause | `services/queue_controls.py`, shared `jobs.change_job`, V16 receipt | Current administrator session, scope CAS, atomic whole-queue pause | [QUEUE_CONTROLS](QUEUE_CONTROLS.md) |
| Global start/preview | `services/queue_starts.py`,`adapters/queue_sources.py`, V17 manifest | Frozen scope, continue/stop, local dry run without provider | [QUEUE_STARTS](QUEUE_STARTS.md) |
| Job reads | `services/job_queries.py`,`adapters/persistence/job_queries.py` | One credential-bound snapshot, pages, explicit bounded results | [JOB_QUERIES](JOB_QUERIES.md) |
| Payload retention | `services/job_retention.py`, V18 receipt | Reviewed scope/cutoff, atomic compaction/replay, durable IDs preserved | [JOB_RETENTION](JOB_RETENTION.md) |
| Job controls | `services/job_controls.py`, shared `jobs.change_job`, receipt repository | Current session, job ID, V14 revision, durable command identity | [JOB_CONTROLS](JOB_CONTROLS.md) |
| Startup/resources | `src/scriptneko/bootstrap/`, thin `app.py` | Runtime, DataPaths, installation lock, Waitress | [BOOTSTRAP](BOOTSTRAP.md), [OPERATIONS](../OPERATIONS.md) |
| Dashboard/user project page | `adapters/http/pages.py` | ProjectsService, verified request identity; legacy_web removed in M06.3b3 | [FRONTEND](FRONTEND.md), [BOOTSTRAP](BOOTSTRAP.md) |
| Access boundaries | `access_policy.py`,`http_security.py`,`adapters/device_credentials.py`,`adapters/http/local_device.py`,`services/presence_policy.py`,`project_storage.py` | Current account/ACL, session, project directory | [ACCESS_POLICY](ACCESS_POLICY.md) |
| Presence/Socket.IO | `services/presence.py`, policy/repository, socket adapter | Runtime state, current ACLs, versioned subscriptions/ACK | [PRESENCE](PRESENCE.md) |
| Editing/collaboration | `services/edits.py`, HTTP `entry_edits.py` v1, editing/persistence/edit_export adapters | Transaction, revisions, receipts, per-receiver outbox | [EDITS](EDITS.md) |
| Direct/group chat | `services/chat.py`, HTTP/SQLite Chat v1 | Global DMs, project groups, receipts/outbox, read-state, CAS | [CHAT](CHAT.md) |
| Tasks/discussion | `services/tasks.py`,`services/dialogue_discussion.py`, HTTP v1 | Current ACLs, pages/filters/global counts, durable reads, atomic notifications, retry, task revisions | [TASKS](TASKS.md), [DIALOGUE_DISCUSSION](DIALOGUE_DISCUSSION.md) |
| Translator/queue | `services/jobs.py`, translation_jobs/translation_provider adapters, domain.translation | Durable Job/Batch/Attempt, provider, export | [JOBS](JOBS.md) |
| Data | `src/scriptneko/adapters/persistence/` (db_mysql removed M06.2c) | SQLite V66, migrations, units of work | [DATA_AND_MIGRATIONS](DATA_AND_MIGRATIONS.md), [DATA_MODEL](DATA_MODEL.md) |
| Review preparation/reads | `services/review_documents.py`, HTTP/SQLite, shared DocumentTransfers | New-unit-only adoption, member ACL, limits, page snapshots | [REVIEW_DOCUMENTS](REVIEW_DOCUMENTS.md) |
| Review comments/history | `services/review_discussion.py`, HTTP/SQLite adapters | Current membership, document/entry scope, atomic creation, idempotent DELETE | [REVIEW_DISCUSSION](REVIEW_DISCUSSION.md) |
| File catalog/entry location | `services/file_catalog.py`, HTTP/SQLite,`adapters/project_sources.py` | Scan outside transaction, rechecked ACLs, consistent metadata snapshot | [FILE_CATALOG](FILE_CATALOG.md) |
| Project information | `services/project_info.py`, HTTP v1 | Current ACL/guest, transactional PATCH, description revision | [PROJECT_INFO](PROJECT_INFO.md) |
| Projects | `src/scriptneko/services/projects.py`, HTTP v1,`adapters/project_creations.py` and `project_retirements.py` | Explicit actor, transactions/ACL, durable publication evidence, fresh DB read after uncertain commit | [PROJECTS](PROJECTS.md) |
| Guest entry | `services/guest_entry.py`, HTTP v1,`editor-access.js` | Challenge/password outside transaction, current policy, session grant | [GUEST_ENTRY](GUEST_ENTRY.md) |
| Guest links | `services/guest_link.py`, shared `guest_policy.py`, HTTP v1 | 256-bit secret disclosed only at issuance, hash/TTL/generation, fragment, editor-only cookie | [GUEST_LINKS](GUEST_LINKS.md) |
| Guest/download settings | `services/guest_access.py`, HTTP v1 | Administrator, revision, atomic metadata patch, hash outside SQLite | [GUEST_ACCESS_ADMIN](GUEST_ACCESS_ADMIN.md) |
| Project exports | `services/project_exports.py`, HTTP/SQLite,`adapters/export_archive.py` | Current ACLs, EditExporter, bounded ZIP spool | [PROJECT_EXPORTS](PROJECT_EXPORTS.md) |
| Formats | `src/scriptneko/formats/`, format_files/recipe_store/document_transfers/edit_export adapters | Format API 1, plugins, import plans, revision artifacts | [FORMATS](FORMATS.md) |
| Plugins | `src/scriptneko/sdk/`, manager/manifest/web,`static/plugin-host.js` | API 2 / current SDK 2.21.0; trusted Python/JS | [PLUGIN_SDK](PLUGIN_SDK.md) |
| Plugin actions | `services/plugin_actions.py`, registry adapter, credentials/projects in one UoW | Global/project v1, ID in URL, fresh ACLs after startup, no automatic retry | [HOST_API_V1](HOST_API_V1.md) |
| Appearance | `appearance.py`,`appearance/neko/`,`src/scriptneko/themes/` | API 4, DOM contract2, Jinja, explicit host actions | [APPEARANCE](../APPEARANCE.md) |
| Frontend | `static/` modules,`templates/runtime/` bootstrap | HTTP client, DialogueController, module controllers | [FRONTEND](FRONTEND.md) |
| System browser-overlay window | `services/overlay_windows.py`, registry port, Win32 adapter, session client v1 | Instance/owner, direct loopback, style/move/close, recovery | [OVERLAY_WINDOWS](OVERLAY_WINDOWS.md) |
| Native Windows | `src/scriptneko/desktop/`,`native_overlay.py` launcher | Transport/controller/preferences/renderer, Tk/GDI | [NATIVE_CLIENT](NATIVE_CLIENT.md) |

Historical E00 route/write-candidate inventory: [SOURCE_INVENTORY.json](SOURCE_INVENTORY.json).
Parser contract and author example: [FORMATS](FORMATS.md).
Reproduce without importing the application:

```sh
uv run --locked python tools/inventory.py --output .artifacts/source-inventory-current.json
```

The inventory includes Socket.IO decorators and duplicate routes for one
function. Write-operation detection is heuristic; dynamic SQL and indirect
calls require manual analysis. [FEATURE_MATRIX.md](FEATURE_MATRIX.md) records
data ownership; the [audit](../ARCHITECTURE_AUDIT.md) records limitations.

## Starting documentation

- [README](../../README.md), [CONTRIBUTING](../../CONTRIBUTING.md).
- [Plugin contracts](../PLUGINS.md), [web themes](../APPEARANCE.md), [native themes](../NATIVE_OVERLAY_THEMES.md).
- [ADR0001: workbench/scope](../adr/0001-development-baseline.md).
- [Plan](../implementation/PLAN.md), [progress log](../implementation/PROGRESS.md).
- [E00 results](E00_RESULTS.md).
- [Access contract/migration](ACCESS_POLICY.md), [E01 results](E01_RESULTS.md), [ADR0002](../adr/0002-transitional-security-boundaries.md).
- [Startup/data directories](BOOTSTRAP.md), [ADR0003](../adr/0003-application-composition.md), [E02 results](E02_RESULTS.md).
- [Data model](DATA_MODEL.md), [Projects service/migrations](PROJECTS.md), [ADR0004](../adr/0004-projects-and-schema-migrations.md), [Projects OpenAPI](../../schemas/projects.openapi.json), [E03 results](E03_RESULTS.md).
- [EditService/client compatibility](EDITS.md), [ADR0005](../adr/0005-conditional-edits.md), [E04 results](E04_RESULTS.md).
- [ZIP import/project wizard](PROJECT_IMPORTS.md).
- [Full project ZIP packages](PROJECT_PACKAGES.md): transfer content, history and extension data between installations.
- [Atomic project configuration, revisions, samples](PROJECT_CONFIGURATION.md).
- [Dialogue comments, mentions, history](DIALOGUE_DISCUSSION.md).
- [Dashboard aggregate](DASHBOARD.md), [Dashboard OpenAPI](../../schemas/dashboard.openapi.json).
- [Account administration](ACCOUNTS.md), [Accounts OpenAPI](../../schemas/accounts.openapi.json), [project roles](PROJECT_ROLES.md), [membership](PROJECT_MEMBERS.md).
- [Project feature flags](PROJECT_FEATURES.md): chat, uploads, public statistics.
- [Project statistics](STATISTICS.md): public/private reads and counter definitions.
- [File groups](FILE_GROUPS.md): revision, durable retry, V8 migration, panel/tree.
- [File status/assignment](FILE_WORKFLOW.md): document ID, shared revision, retry.
- [Dialogue reads, filters, search](DIALOGUE_QUERIES.md): v1 pages/change detection.

## Rules for new modules

A new module has an explicit public entry point, data owner and server-free
tests when implementing business rules. HTTP/UI/desktop are adapters. Do not
create empty layers or split files mechanically by line count. Update the
feature matrix when adding/moving a read or write channel.

Tenant IDs, billing and distributed queues are not being added at this stage.
Stable project IDs and write consistency also matter to one person using both
the browser and native overlay.

- [Batch edit plans](BATCH_EDITS.md): preview/apply, bounded regex, durable retry, shared EditService.
- [Review translation writes](REVIEW_EDITS.md): atomic batch, durable intent, drafts, APIv1.
- [Native writes by ID](NATIVE_EDITS.md): device bearer, drafts, native-save migration.
- [Native reads/SSE](NATIVE_READS.md): discovery, ID-based state, reconnect, current device access.
- [Device pairing/startup](DEVICE_CONNECTIONS.md): session/CSRF, token generations, native-process lifecycle.
- [Hook lookup/Luna](HOOK_LOOKUP.md): APIv1, SDK discovery, matcher, cache, native signals.
- [Browser hook index](BROWSER_HOOK.md): complete project, consistent pages, cancelling stale reads.
- [Translation memory](TRANSLATION_MEMORY.md): both clients' suggestions, locale/generation, runtime cache, API migration.
- [Glossary](GLOSSARY.md): shared editor/review/configuration/translator model, source adoption, notes, revisions, APIv1.
- [Dialogue AI suggestions](DIALOGUE_TRANSLATION.md): administrator-only APIv1, shared context/parser, plugins, retry cost, draft protection.
- [Personal notifications](NOTIFICATIONS.md): consistent list/unread/ACL, read state, safely scoped mark-all retry.
- [Speakers/avatars](SPEAKER_AVATARS.md): ID-based APIv1, name mapping, atomic publication, current access, client migration.
- [Dialogue attachments](ATTACHMENTS.md): APIv1, durable V11 operations, cleanup, events, image-editor retry.
- [Image validation](IMAGE_UPLOADS.md): shared upload decoder, dimension/animation limits, errors, historical-file compatibility.
- [Document import/synchronization](DOCUMENT_IMPORTS.md): explicit ID-based plans, batches, receipts, local-draft protection.

Wizard sample sources: [RECIPE_SOURCES](RECIPE_SOURCES.md), RecipeSources+filesystem, separate from dialogue import.

Sample previews/shared decoding: [RECIPE_PREVIEWS](RECIPE_PREVIEWS.md), pure FormatRegistry service; catalog/storage in M04ah.2.

Recipes/v1: [catalog, CAS, retry, old-route migration](RECIPES.md).

Own account/password: [SelfAccount/v1](SELF_ACCOUNT.md), credential CAS, re-authentication.

Sign-in/sign-out: [Sessions/v1](SESSIONS.md), durable revocation, forms, cookie migration.

- [AI team](AI_TEAM.md): localization proposals, current ACLs, bounded execution, MCP, project export.
- [AI chat](AI_ASSISTANT.md): private conversations, project-read tools, suggestion approval.
- [Dialogue tags](DIALOGUE_TAGS.md): metadata, revision conflicts, search, MCP, project transfer.
- [Diagnostics](SUPPORT_DIAGNOSTICS.md): safe report ZIP, optional synthetic provider test.
- [Graphics](PROJECT_GRAPHICS.md): optional asset catalog, language versions, reviews, tasks, full export/import.
- [AI graphics](GRAPHICS_AI.md): actual images, model capabilities, cost reservations, MCP, text-change approval.

## Native engines and game recipes

This is the historical implementation map. Missing retired plugin README links
now point to the corresponding preserved technical plans; use the
[current game-plugin guide](../en/development/game-plugins.md) for current scope.

- [Public Game Asset SDK](GAME_ASSET_PLUGINS.md): independent archives, loose files, atomic multifile groups, shared rasters, strict JSON.
- [KiriKiri/KAG/KAGEX](../v3/KIRIKIRI_IMPLEMENTATION_PLAN.md): XP3, required data/patch sets, PSB3 SCN, KAG/TJS, TLG/PIMG; separate Noratoto and [Fate trial](../v3/FATE_KAG_IMPLEMENTATION_PLAN.md) recipes.
- [TyranoScript V5](TYRANO.md): KS/HTML, loose amehazu graphics, active EN branch.
- [NScripter/Ponscripter](NSCRIPTER.md): NSA/NBZ, native scenarios/subtitles, BMP, explicit Narcissu font variant; separate CP932/XOR/JPEG [Binary Pot](../v3/BINARY_POT_IMPLEMENTATION_PLAN.md).
- [Visual Novel Maker](VNMAKER.md): inert JSON.js, active language layer, prepared PNG, Sunflower Pie example.
- [YU-RIS/E-Ris](YURIS.md): YPF500, COW aliases, CP932 TXT, encoding limits.
- [SakanaGL](SAKANAGL.md): atomic SX/storage/manifest package, KS, typed FAFA/UI, graphics; separate schemas/RicaMode limits.
- [SiglusEngine](SIGLUS.md): Scene.pck, typed bytecode, Gameexe, new G00 with separate cuts; Anemoi trial recipe.
- [RealLive](../v3/REALLIVE_IMPLEMENTATION_PLAN.md): Seen, typed bytecode, UI configuration, older G00/PDT10; separate planetarian/Polyphonica profiles and full file/host acceptance.
- [Older Will](../v3/WILL_OLD_TRIALS_IMPLEMENTATION_PLAN.md): separate ARC/WSC/SCR/WIPF variants for Yume Miru Kusuri/Anonono; file/host acceptance.
- [minori/Haruoto](../v3/MINORI_HARUOTO_IMPLEMENTATION_PLAN.md): negated PAZ, typed SC, reversible text projection, PNG preserving native L8 masks; file/host acceptance.
- [CVNS/Majipuri](../v3/CVNS_MAJIPURI_IMPLEMENTATION_PLAN.md): CPZ1, PSS00 append-only translations preserving code addresses, PNG/MSK0; file/host acceptance.
- [Circus/true tears](../v3/CIRCUS_TRUE_TEARS_IMPLEMENTATION_PLAN.md): MES checkpoint relocation, native glyph projection, protected buffers, CRXG,473 loose files; file/host acceptance.
- [SONORO/AideDemo](../v3/SONORO_IMPLEMENTATION_PLAN.md): immutable SDK 2.16 language context, four coupled scenes, grammar data, UI,2474 native files; plan/acceptance.
- [Softpal/T-Script](../v3/SOFTPAL_IMPLEMENTATION_PLAN.md): PAC, typed Sv20, preserved text-history IDs, stable dependent PGD3 views; full 18-PAC package through SDK 2.16.
- [Silky/Azurite](../v3/SILKY_AZURITE_IMPLEMENTATION_PLAN.md): seven ARC, explicit compression, typed relocated MES/LIB, native AKB alpha; full Package API 2, file/host acceptance.
- [LiveMaker3](../v3/LIVEMAKER_KOWAFUTA_IMPLEMENTATION_PLAN.md): VFF102 in preserved PE, typed LSB117/LPB117, stable GAL/GaleX views; full file/host acceptance.
- [QLIE](../v3/QLIE_HAPPYLIVE_IMPLEMENTATION_PLAN.md): PACK3.1/HashVer1.4, Unicode ImoScripter, DPNG1, ABMP12; full import/edit/native export of nine PACK/ZIP, file/host acceptance.
- [ShiinaRio/Libra trial](../v3/SHIINARIO_LIBRA_IMPLEMENTATION_PLAN.md): one package of five WARC1.7 and explicit EXE as data, text DSL, character aliases, fixed UI SCN fields, all recognized active S25 frames; SDK 2.17, no game execution, file/host acceptance.
- [Artemis](ARTEMIS.md): PFS8 with full index re-key, inert AST/Lua, active language/Tanetsumi Demo graphics; separate PFS6/PFS8, AST2, patch layers and [Sakura no Uta Demo UI](../v3/ARTEMIS_SAKURA_IMPLEMENTATION_PLAN.md).
- [BGI/Ethornell](BGI.md): ARC20/DSC, compiled-v1, multilingual BSI, native bitmaps, CompressedBGv1 OshiRabu Demo.
- [LUCA/PROTOTYPE](LUCA.md): PAK, coupled script document with cross-scene relocation, names/CZ graphics for Summer Pockets RB.
- [MAGES](../v3/MAGES_IWAKURA_IMPLEMENTATION_PLAN.md): MPK2, typed MES1, native PNG/WebP, separate English Iwakura Aria demo profile; acceptance.
- [Malie](../v3/MALIE_DIESIRAE_IMPLEMENTATION_PLAN.md): complete DAT/LIBP, scenarios, choices, UI CSV, shared Dies irae DZI tiles; acceptance.
- [AliceSoft](../v3/ALICESOFT_EVENICLE_IMPLEMENTATION_PLAN.md): AFA3, AIN14, EX, dependent QNT/DCF and FLAT/AJP graphics for Evenicle2 Clinical Trial; acceptance.
- [Naninovel/Unity](../v3/NANINOVEL_IMPLEMENTATION_PLAN.md): UnityFS, serialized objects, typed scripts/UI, Texture2D, managed text, Addressables; two separate recipes, plan/acceptance status.
- [KiriKiri Z/WAGAMAMA](../v3/KIRIKIRI_WAGAMAMA_IMPLEMENTATION_PLAN.md): separate XP3/hnfn/Cx recipe, typed SCN/UI, PNG/TLG/PIMG; plan/acceptance.
- [Integration plan/evidence](../v3/NATIVE_ENGINE_IMPLEMENTATION_PLAN.md): implementation order; native file tests distinguished from in-game acceptance.
- [Engine queue](../v3/NATIVE_ENGINE_QUEUE.md): new installations, Siglus, Artemis, BGI/Ethornell, LUCA, proposed extensions.
- [Second wave](../v3/NATIVE_ENGINE_SECOND_WAVE_PLAN.md): four more families through shared public SDK contracts, plan/acceptance.
- [Third wave](../v3/NATIVE_ENGINE_THIRD_WAVE_PLAN.md): seven more releases, shared plan and actual per-recipe acceptance.
- [Native context/explicit offline migration](NATIVE_CONTEXT_MIGRATION.md): SDK 2.16, workspace 2, project ZIP 4.
- [Madman experimental automation](MADMAN_MODE_PLAN.md): bounded workflow, spending admission, recovery.
- [First run, offline packaging, fifty-language acceptance](MADMAN_FIRST_RUN_OFFLINE_50_PLAN.md): implementation/scoped validation.
- [Thirty-language localization plan](LOCALIZATION_30_PLAN.md): scope, usage audit, catalog acceptance.
