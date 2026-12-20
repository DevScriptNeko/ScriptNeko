# V3 interface architecture

V3 is another installation of the same modular application, not a second backend or alternate endpoint family. Public APIs remain under /api/v1. Project identity is independent of folder names. Services own authorization, revisions, receipts and migrations.

## Owners

| Area | Owner/boundary |
| --- | --- |
| Navigation/drawer | static/workspace-navigation.js; one presenter per document, calls public owner actions without writing translations/tasks. |
| Sidebar collapse | static/workspace-sidebar.js; synchronously reads installation/account/session preference in head before body paint. |
| Project catalog | static/workspace-projects.js; sorts/filters current dashboard projection, no second database. |
| Project translator | static/workspace-translator.js; project files/latest jobs, existing durable start/pause clients; members retain genuine readonly access. |
| Dialogue editing | dialogue-editor.js/editor-*; one edit engine, drafts/CAS/autosave/lifecycle/realtime. |
| Tasks | editor-tasks.js; forms/list/board/detail identity/URL/receipts/exact retry. |
| Project configuration | project-configuration.js; one CAS owner, distinct current draft/unresolved intent. |
| Access/features | editor-project-settings.js; existing access/info/export/tunnel services. |
| Glossary | editor-glossary.js/glossary-client.js; aggregate revision, original uncertain replacement/exact retry. |
| Statistics | editor-statistics.js; shared tab/standalone renderer with independent reads/retries. |
| UI language | locales/*.json, scriptneko.localization, i18n.js; declarative discovery/English fallback/lazy loading/semantic markers shared across browser/native/plugins; never translating user data. |
| Presentation | appearance/neko; HTML/CSS tokens/images/native theme, no core logic copies. |

Composition passes the existing settings owner via ScriptNekoWorkspace.init({globalSettings}). Presenter can precede deferred composition; later attachment also activates the initial settings URL. Repeated init returns the same presenter; replacing its owner is rejected. Do not find lexical functions through accidental window properties.

workspace-sidebar.html renders one contextual menu. Home shows Projects/Global Settings; Profile was removed. Project links include Editor/Tasks/Translator/Characters/Glossary/Statistics/optional Graphics/Settings according to permissions. Guest-inaccessible entries are not rendered. Return to projects is in the header; there is no duplicate horizontal tab bar. Mobile uses the same menu in a drawer whose owner releases inert/focus even when choosing the active item. Navigation preserves query/history/module state.

Desktop collapses to icons with installation/account-local preferences; mobile drawer remains independent. appearance_assets.html loads the owner in head and sets documentElement geometry before first paint without waiting for I18N/editor composition. Its deferred presenter precedes personal-settings.js so member settings attach reliably. BFCache return rereads preferences; storage denial preserves a usable current view. Focus applies only to Editor, hides navigation and retains dialogue/TM. Other screens retain navigation. Project subsection changes show existing forms without resetting CAS/drafts.

Sidebar data-project-id shares server context with editor bootstrap. Links capture canonical ID even after folder-based entry. New-tab/copy links retain query and view fragment parameters; refreshing links does not replace the project owner.

## Adding a screen

1. Define service contract/permissions using current API, without parallel page writers or browser SQLite access.
2. Add a static controller, explicit ports and declarations. tsconfig.boundaries.json must check the real implementation, not only a wrapper. Leaving/suspending stops owned reads and invalidates late results.
3. Add data-v3-panel/data-v3-tab and a public-action adapter or single v3:tab-changed/lifecycle owner. Workspace panels are page views, not aria-modal/focus-trapped dialogs. Actual nested windows retain dialog behavior. Do not recreate Editor on tab switches.
4. Update DOM contract/runtime include/manifest together, use existing tokens/components and focused checks; broad gate follows a large completed integration.

## Writes and collaboration

Timeout is not command rejection. Preserve original identity/revision, block incompatible replacement and offer explicit exact retry. After own confirmed write, retain newer draft against the acknowledged base. Another person's conflict requires resolution, not automatic CAS overwrite. Compare JSON structurally: object-key order is irrelevant, parser/data-row order may matter.

## Translator updates

editor-realtime.js solely owns sockets. Internal readonly ScriptNekoTranslationLive exposes projectId/subscribe(listener), not another Theme API action. Subscribe immediately supplies ready and returns unsubscribe. Ready means current project Presence join ACK, not merely socket connection. Disconnect/suspend clear it; old sessions, wrong projects and malformed metadata are rejected.

After commit, project administrators receive translation_changed(project_id,job_id,batch_id,area=logs| workspace). Presenter coalesces hints for 250 ms. Logs refreshes only batch feed; workspace reads files/jobs then feed. Hints during GET remain pending rather than aborting/duplicating the request. Filter/page changes invalidate old-scope results. Reads run no commands/providers.

With realtime ready, full reconciliation is at most once per 60 seconds; log hints do not postpone it. Without connection, read every 5 seconds for queued/running/export_pending, idle 30 then 60 seconds if unchanged. Errors back off 5→10→20→40→60 seconds while retaining hints. Manual refresh/view return/rejoin reads immediately. Hidden page/inactive tab stops reads/timers.

## Extension references

[Public SDK](../development/PLUGIN_SDK.md), [appearance](../APPEARANCE.md), [native themes](../NATIVE_OVERLAY_THEMES.md), [tasks](../development/TASKS.md), [project settings](PROJECT_SETTINGS.md), [statistics](STATISTICS.md), [localization](LOCALIZATION.md). Providers/integrations belong to plugins, not a V3 controller; themes do not duplicate host libraries.
