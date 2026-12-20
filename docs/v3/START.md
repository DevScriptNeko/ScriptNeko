# Starting ScriptNeko

For current end-user startup use [Installation](../en/getting-started/installation.md). The offline package launches with ScriptNeko.exe on Windows or `sh Start.sh` on Linux, using bundled dependencies. First launch opens browser setup for administrator/password/language/appearance. It no longer requires the historical terminal-admin flow.

## Source checkout

A source installation uses its own directory/environment; never overwrite a running older installation. In PowerShell from the checkout:

```powershell
.\Install.ps1 -Profile desktop
.\Start.ps1
```

Open loopback port 20134. Source installation may download pinned dependencies; offline startup does not. Node/pnpm are needed for frontend development/tests, not ordinary operation. Select optional extras deliberately, for example:

```powershell
.\Install.ps1 -Profile desktop -Gemini
.\Start.ps1 -DataDir C:/ScriptNekoV3/Data -Port 20134
```

Data defaults to `%LOCALAPPDATA%/ScriptNekoV3/data` on Windows; Linux uses XDG_DATA_HOME/scriptneko-v3 or ~/.local/share/scriptneko-v3. Explicit DataDir/--data-dir precedes SCRIPTNEKO_DATA_DIR, then defaults. Test migrations on a copy/verified restored backup, not a running old directory.

Provider keys are under Global Settings→Translation→AI providers. Plugins separate utility integrations, engines/codecs and game profiles, with search/filters/pagination. Native overlay requires Windows desktop support and direct local connection. Server profile can run headlessly.

## Team and remote access

Source example:

```powershell
.\Start.ps1 -Profile team -BindHost 0.0.0.0 -Port 20134
```

On another device,127.0.0.1 means that device, not the server. Use the host's address through properly configured HTTPS. Plain LAN HTTP is insufficient for sensitive account/grant transport. Configure firewall/reverse proxy deliberately; see [Local, LAN and tunnels](../OPERATIONS.md#local-lan-and-tunnels). Use separate project-authorized accounts; global administration remains administrator-only. Ordinary project configuration may be readonly for members.

Team exposes the web editor and disables direct-local hooks/devices/native overlay. Linux uses the same app with browser overlay. [Server setup](../en/operations/server.md).

## Navigation

- Project rows open their editor; project cards show translations, explicit review stages and tasks. Project AI work is under Translator; configuration under Settings. Current file downloads are available through the editor action area.
- Wizard starts with basic settings, then sources, matching formats and glossary; optional enrichment/characters/AI/prompts depend on mode/data. Final review selects access. See [First project](../en/getting-started/first-project.md), including experimental automation.
- Global settings include general, translation/providers/prompts, integrations, appearance, users and file formats. Password change/sign-out are under the header avatar; Profile is not a home-menu item.
- Project navigation includes Editor, Tasks, Translator, Characters, Glossary, Statistics, optional Graphics and Settings. Availability follows modules/permissions.
- Project settings sections retain unsaved drafts. Desktop sidebar collapse persists before first paint; mobile uses its drawer. Notes open on the right. Focus mode applies to dialogue editing and retains navigation/TM.
- Links pin canonical project IDs, for example `/editor/Island/?project_id=<id>#tab=settings`; tasks use `#tab=tasks&task=123`.
- Translator has paginated files and actual AI attempts. Glossary separates list/form; tasks have a filtered history tab.
- Local overlay can be native or browser; remote uses browser. Missing Document PiP falls back to a popup; system Windows controls remain local-only.

## Isolated verification

Fixtures own synthetic data/servers, no private server/paid provider/public tunnel. A visible control is not acceptance evidence. Historical plan/map/results: [Implementation plan](IMPLEMENTATION_PLAN.md), [Feature map](FEATURE_MAP.md), [Acceptance](ACCEPTANCE.md). Current architecture/contracts: [Architecture](ARCHITECTURE.md), [Settings](PROJECT_SETTINGS.md), [Tasks](TASKS_DELIVERY.md), [Statistics](STATISTICS.md), [Localization](LOCALIZATION.md).
