# Source map and documentation coverage

[Manual index](../README.md) · [Architecture](../development/architecture.md)

Use the guides to find the workflow, then follow the matching source paths.
The package-relative paths below start at `src/scriptneko/` unless a repository
directory such as `static/`, `tools/` or `plugins/` is named.

| Source area | Main guide |
| --- | --- |
| Entry points, bootstrap, runtime and paths | [Installation](../getting-started/installation.md), [Server](../operations/server.md) |
| Services, ports and SQLite repositories | [Architecture](../development/architecture.md) |
| HTTP adapters and schemas | [API](api.md) |
| Browser editor/controller modules | [Dialogue editor](../features/dialogue-editor.md) |
| Formats, recipes and previews | [Import](../getting-started/first-project.md), [Formats](../features/formats-and-recipes.md) |
| Native assets, codecs and profiles | [Game plugins](../development/game-plugins.md) |
| Native graphics previews in `adapters/native_graphic_preview.py` and `game_assets/native_preview_receipts.py` | [Graphics](../features/graphics.md), [API](api.md) |
| Subtitles in `services/video_subtitles.py` and `static/movie-subtitles.js` | [Videos](../features/videos.md) |
| Graphics and image workflows | [Graphics](../features/graphics.md), [AI teams](../features/ai-teams.md) |
| Jobs, provider adapters and exchange history | [Translation](../features/translation.md) |
| AI automation in `services/project_automation.py` | [Madman](../features/madman.md) |
| Assistant and MCP services in `services/ai_assistant.py` and `adapters/mcp_server.py` | [Assistant](../features/ai-assistant.md), [MCP](../features/mcp.md) |
| Users, module policies and guest links | [Permissions](../administration/users-and-sharing.md) |
| Game application and standalone patcher | [Export/patch](../features/export-and-patch.md) |
| Project archives in `project_packages/` and `adapters/http/project_packages.py` | [Project packages](../features/export-and-patch.md), [API](api.md) |
| Desktop/native overlay in `desktop/` and `sdk/local_device.py` | [Luna/overlay](../features/luna-and-overlay.md) |
| Appearance, locales and theme contracts | [Settings](../administration/settings.md) |
| Plugin lookup in `plugin_layout.py`, contracts in `sdk/` and `static/plugin-host.js` | [Plugins](../administration/plugins.md), [SDK](../development/plugin-sdk.md) |
| Packaging, installation and maintenance tools | [Distribution](../operations/distribution.md), [Backups](../operations/backups-and-updates.md) |
| Tests and continuous integration | [Contributing](../development/contributing.md) |

## Follow a feature from the interface to a test

Use this table when a visible change needs matching documentation or regression coverage. Names starting with `services/` or `adapters/` are relative to `src/scriptneko/`.

| Workflow | Start with | Follow through | Example test |
| --- | --- | --- | --- |
| [Send a chat message](../features/collaboration.md#human-chat) | `static/editor-chat.js` | `adapters/http/chat.py`, `services/chat.py` | `tests/test_chat_dock_ui.cjs` |
| [Apply and run](../features/export-and-patch.md#apply-translation-to-your-game) | `static/editor-game-application.js` | `adapters/http/game_assets.py`, `static/editor-game-launch.js` | `tests/test_native_game_application_ui.cjs` |
| [Run the installed files](../features/export-and-patch.md#apply-translation-to-your-game) | `static/editor-game-launch.js` | `adapters/http/game_launch.py` | `tests/test_game_launch_ui.cjs` |
| [Create an installer](../features/export-and-patch.md#create-a-patch-for-players) | `static/editor-game-patch.js` | `adapters/http/game_patches.py` | `tests/test_game_patch_ui.cjs`, `tests/test_game_patch_runtime.py` |
| [Folder recognition](../administration/plugins.md#automatic-setup-for-a-matching-game) | `static/game-assets.js` | `adapters/folder_discovery.py`, `tools/build_folder_discovery.py` | `tests/test_folder_discovery.py` |
| [Local library](../getting-started/first-project.md) | `static/game-library.js` | `adapters/http/game_library.py` | `tests/test_game_library_intake.py` |
| [File job](../features/translation.md#run-and-monitor) | `static/workspace-translator.js` | `services/queue_starts.py`, `services/queue_controls.py` | `tests/test_project_queue_scopes_ui.cjs` |
| [Team run](../features/ai-teams.md#read-a-run-from-left-to-right) | `static/ai-team-workspace.js`, `static/ai-role-avatar.js` | `services/ai_team.py` | `tests/test_ai_team_ui.cjs` |
| [Team example preview](../features/ai-teams.md#try-the-preview-without-spending-tokens) | `static/ai-team-demo-data.js` | The preview reads project data without issuing paid commands | `tests/test_ai_team_demo_preview_ui.cjs` |
| [Graphics automation](../features/ai-teams.md#graphics-workflow) | `static/graphics-ai-workspace.js` | `adapters/http/ai_team.py` | `tests/test_graphics_ai_workspace_ui.cjs` |
| [Project plan](../features/madman.md#read-the-dashboard) | `static/project-automation.js` | `services/project_automation.py` | `tests/test_project_automation_ui.cjs` |
| [Access policy](../administration/users-and-sharing.md#permission-layers) | `static/module-access-settings.js` | `services/module_access.py`, `domain/module_access.py` | `tests/test_module_access_settings_ui.cjs` |
| [Browser plugin](../development/browser-sdk.md) | `examples/plugins/workbench/panel.js` | `static/plugin-host.js`, `adapters/plugin_host.py` | `tests/test_plugin_sdk.cjs`, `tests/test_sdk_services.py` |
| [Documentation](../development/contributing.md#documentation-maintenance) | `docs/en/`, `illustrated/shots.json` | `tools/build_manual_site.py`, `illustrated/build.py` | `tests/test_manual_site_ui.cjs` |

## Reproduce the inventory

The repository is a development workspace. The end-user ZIP has a compact root
with launchers/instructions/licenses and a runnable `system/app/` projection.
The complete preferred source is in `system/app/ScriptNeko-source.zip`, next to
`app.py`; extract it to a fresh directory for the developer workspace. These are two
views of the same application, not separately maintained editions.

| Workspace directory | Purpose and handling |
| --- | --- |
| `src/` and root Python modules | Application code and existing import/entry-point contracts; relocate together with resources |
| `appearance/`, `static/`, `templates/`, `locales/`, `schemas/` | Application-owned presentation, translations and contracts |
| `plugins/` | Bundled `ai/`, `engines/`, `games/`, `integrations/`, `resources/` and `tools/` packages. Installed ZIPs use `<data-directory>/plugins/<id>/` |
| `tests/`, `tools/`, `docs/`, `illustrated/`, `examples/`, `.github/` | Development, verification, source/build material and documentation |
| `.artifacts/` | Private generated reports, test outputs, packages and temporary workspaces; excluded from releases |
| `.venv/`, `.runtime/`, `node_modules/` | Local development/install dependencies; do not move live environments or copy them into a product |
| `__pycache__/`, `*.egg-info/` | Generated Python cache/metadata; tools may recreate them |

Source layout and data directories are distinct; see
[installation](../getting-started/installation.md).

From the repository root:

```sh
python tools/check_manual.py --all-docs
python tools/check_manual.py --profile user
python tools/check_manual.py --inventory .artifacts/manual-source-inventory.json
python tools/license_audit.py --help
```

The user profile checks its selected navigation and links. Add `--all-docs`
to also check local links in the wider Markdown sources. The inventory path
must be new and inside `.artifacts/`. Only the full profile accepts it.

The full checker enumerates **every file selected by `source-manifest.json`**,
reads its complete bytes, hashes and classifies it, assigns a documentation
topic and performs the applicable static inspection (Python AST, JSON metadata,
or text/binary classification). The optional JSON ledger records each path,
hash, size, assigned topic and analysis. It is private build evidence; it never
reads project databases, game installations or credentials.
Run this developer inventory from the checkout or extracted preferred source.
The installed application's flat manifest describes only its runnable projection
and included source capsule, so it is not the developer inventory.

Coverage means every allowlisted file was inventoried and mapped. It does not
mean every line received manual functional/legal review. Python/JSON parsing
does not execute plugins. Source code, vendor assets, generated executables,
tests and reference data have different verification needs.

Functional tests, rights review and platform/game acceptance are separate
checks. Use the exact materials and executable you intend to distribute.

## Keep documentation current

Add a page to [navigation.json](../navigation.json) and update topic mapping for
a new source boundary. Add only end-user guides to
[navigation.user.json](../navigation.user.json); keep its local links within the
selected guides or explicit notices/deployment downloads. Run both profile
checks after changes. HTML publication contains current guides only; keep
source downloads separate from reader-facing instructions.
