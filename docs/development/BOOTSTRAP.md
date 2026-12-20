# Startup, configuration, and migration — E02 and subsequent changes

> E10 update: the launcher uses Waitress/polling, new installations keep data outside code, and factory/migration/backup require an exclusive data-directory lock. Current profile/recovery commands: [Operations](../OPERATIONS.md). Native auto-recovery descriptions from E02 are historical: since E09, import is explicit under [Native client](NATIVE_CLIENT.md).
>
> Current first-run behavior additionally opens the browser setup wizard to create the administrator and select initial language/appearance. See [Installation](../en/getting-started/installation.md). The offline first-administrator tool below remains an explicit maintenance option; it is not the normal browser onboarding flow.

## Public entry points

For a source installation after `uv sync --locked`:

```sh
uv run --locked python app.py
uv run --locked python app.py --data-dir "/path/to/ScriptNeko data" --port 20134
uv run --locked python tools/bootstrap_admin.py --data-dir "/path/to/ScriptNeko data" --username admin
```

`python app.py` remains valid in source installations with dependencies already installed. The launcher adds local src to import paths; importing it does not initialize the application. Run new source tools through uv. Do not use `from app import app` or launcher imports as database initialization. Bundled offline distributions use their shipped launcher/runtime and do not require dependency downloads.

Programmatic composition with the current server adapter:

```python
from scriptneko import create_app
from scriptneko.bootstrap.server import make_server, close_server

app = create_app(data_dir="/path/to/data", environ={})
runtime = app.extensions["scriptneko"]
server = make_server(app)
try:
    runtime.start()
    server.run()
finally:
    try:
        runtime.close()
    finally:
        close_server(server)
```

This is an internal composition example. Use the CLI for profile validation, browser setup, restart ownership, and launcher control. The former development example using `allow_unsafe_werkzeug=True` is not a deployment recommendation.

`environ={}` gives deterministic test settings; omitting it uses process environment. The factory explicitly creates missing directories/secrets, reads definitions, discovers manifests, and initializes the versioned SQLite schema by default. `initialize_database=False` separates composition from explicit `runtime.initialize_database()`; initialize before database-dependent operations. No administrator is silently created. E03 completed the versioned-schema migration work described in the original E02 plan.

The factory supports test_client without `runtime.start()`. Start is a separate process operation: it completes mandatory recovery, opens two owned log handlers and arranges the existing supervisor. It does not classify every project's files before the listener; the first authorized dashboard snapshot performs its normal scan. Translation, tunnels, and native features start only on user request. Restart buttons require launcher ownership; embedded applications without that launcher return 409 and leave restart to an external supervisor.

## Startup work and performance — 26–27 October 2026

The 26 October optimization filtered unrelated file suffixes before per-file path resolution and reused a small stat/recipe-bound JSON classification summary during dashboard warming. On 27 October the all-project pre-listener warmup was removed. The first authorized dashboard snapshot now performs the normal classification with current visibility, recipes and baseline evidence. Matching paths retain validation, custom score/extraction overrides keep their fallback, and historical baselines still hash source bytes on every scan. Parsed documents are not retained. Mandatory migration and recovery ordering is unchanged.

Catalog validation remains eager, with equivalent compiled Unicode/control checks and bounded reuse within each validation pass. Catalog bytes, snapshots, revisions, diagnostics and expanded theme pages remain unchanged. The historical 26 October warm-host localization component benchmark measured 7.071 seconds before and 3.631 seconds after. A separate 27 October fresh-process, three-pair component comparison measured localization medians of 1.905 to 1.449 seconds and appearance-registry medians of 0.611 to 0.423 seconds. These are scoped component measurements, not end-to-end or cross-machine startup guarantees. The native Windows splash caches antialiased artwork using existing runtime/OS graphics: the earlier reviewed probe measured about 146 ms at 96 DPI or 473 ms at 192 DPI to build the cache, then 2.7–7 ms per frame, without new libraries. The current base size is 472 × 267 pixels at 96 DPI, and the complete scene scales uniformly with DPI.

The later 27 October pass removes duplicate work during eager game-profile validation. Profile-wide collision checks use names from already validated, exact frozen source/file contracts, avoiding temporary `NativeFile` reconstruction. Individual constructors, physical-file limits, normalized name and directory-conflict checks, the streaming metadata budget, and fresh-byte bundle/path/manifest checks remain in place. A separate six-process component comparison measured plugin-discovery medians of 2.400 to 2.174 seconds; this is not an additional end-to-end saving to add to the results below.

Application composition now uses a fixed, precomputed noncredential hash for the existing missing-account timing check. It is public dummy data, not an account credential. Real password creation/reset and per-login password verification retain their existing hashing cost; missing accounts still fail authentication. Session, permission and revocation behavior is unchanged.

JSON preflight now finds candidate closing quotes and checks the adjacent backslash parity instead of inspecting every quoted character in Python. Depth/node budgets and strict JSON decoding remain eager. Diagnostic JSON Pointers are formatted when an error occurs; stored path IDs, source/destination references and `target_field` strings remain exact. Full parsing, Unicode and metadata validation, target protection and write behavior are preserved.

The combined comparison used eight fresh processes, four per version, in ABBA and BAAB blocks, retaining every observation. It compared these changes with the accepted startup-phases release identified by archive hash prefix `da7f9d0e`, using the same bundled CPython 3.14.8 and an invented two-project fixture with 542 JSON files and 86,720 units. Every first dashboard classified all 542 files; all eight complete returned dashboard objects had the same hash.

| Pooled median milestone or interval | Accepted baseline (s) | Current (s) |
| --- | ---: | ---: |
| Login page ready, cumulative from helper start | 14.07285 | 12.96992 |
| First complete authorized dashboard, cumulative | 23.46309 | 18.90622 |
| First authorized dashboard request interval | 8.415918 | 5.000163 |
| Repeated dashboard interval | 0.759479 | 0.765379 |

These are warm-input, in-process WSGI measurements with synthetic data, not a cold-machine launch promise or a browser-rendering benchmark. Cumulative login observations ranged from 13.809–23.037 seconds before and 12.775–15.233 seconds after; first-dashboard observations ranged from 23.083–32.532 and 18.640–21.163 seconds. Repeated intervals include prior response checks/serialization, and their ranges overlap (0.740–0.798 versus 0.746–0.798 seconds), so no warm-repeat improvement is established. Component timings must not be added to these cumulative results.

An application-only checked-hash bytecode experiment was slower and was rejected. This pass changes no packaging, native runtime or startup bytecode policy.

The CLI defers executor callbacks until its Waitress event loop has serviced its first startup trigger, then gives the listener a one-second head start. This prevents a recovered package capture from reserving the installation writer before `runtime.start()` finishes its required migrations. The bounded delay also applies to headless/team launches and does not depend on opening a browser or receiving HTTP. Embedded `create_app()` and `Runtime` keep immediate worker execution by default.

Publication recovery, extension reconciliation, cleanup, migrations and the supervisor remain synchronous or retain their existing scheduling; only the dashboard projection warmup was removed. The change does not defer every outbox callback. Listener failure/closing or runtime shutdown cancels unopened worker admission, wakes waiting workers and the owned grace thread, and preserves durable queued work for the next launch. A failed startup notification closes the listener and propagates the failure to the launcher. Queued authorization, leases, uncertain attempts, and provider dispatch rules remain with the existing services.

## Private startup timings

Normal CLI/server startup records fixed factory, recovery, runtime and listener
stage durations in the selected data directory's `startup-timings.json`.
`startup-timings.previous.json` retains at most one earlier valid report. Each
report is bounded to 48 records and 16 KiB. Fields contain only schema/version,
fixed stage labels, milliseconds and fixed outcomes; no paths, SQL, credentials,
exception messages, dialogue or configuration values are recorded. Parent
stages include their nested stages, so their durations must not be added together.

`listener.ready` means that the server loop acknowledged its owned startup
trigger. It is distinct from the first successful health response, browser
launch and browser rendering. The collector binds only after acquiring the
installation lease. Readiness queues one finite, runtime-owned writer; file I/O
never runs in the readiness callback. Reports use atomic replacement, reject
symlink/reparse log targets and fail softly if diagnostics cannot be saved.

No timing runs on requests or in a continuing background loop. Imports,
print-only/password-reset commands and embedded `create_app()` callers do not
enable reports; the factory accepts an optional `startup_timings` collector
for the CLI and focused tests.

## Configuration and directories

Precedence: explicit argument/CLI, environment, config.json, defaults. Process options:

| CLI | Environment | Configuration / default behavior |
|---|---|---|
| --data-dir | SCRIPTNEKO_DATA_DIR | OS data directory, never automatically beside code; [contract](DATA_DIRECTORY.md) |
| --host | SCRIPTNEKO_HOST | SERVER_HOST / 127.0.0.1 |
| --port | SCRIPTNEKO_PORT | SERVER_PORT / 20134 |

The data directory is resolved before config.json, so config.json cannot redirect its own location. Selecting a new empty directory creates a new installation instead of secretly copying an old one. `app.py --print-data-dir` prints the selection without initialization. Since K04, former beside-code data must be explicitly selected or moved with the migration tool. Windows Start.ps1 uses the same resolver as Python. Process variables are not written into configuration. The tunnel plugin receives the actual selected port even when different from saved SERVER_PORT.

| Owner | Contract | Storage |
|---|---|---|
| Installation | DataPaths, InstallationSettings, validate_config | config.json and selected data directory |
| Project | ProjectSettings plus format-compatibility fields | Current SQLite project catalog; projects.json/project files retain historical/adoption roles described below |
| User account | UserSettings: ID, name, role, activity | Existing SQLite tables |
| Native device | DeviceSettings plus retained renderer options | devices/native_overlay_HASH.json |

UserSettings describes existing account settings, not a new UI-preference store. Browser preferences remain in localStorage; their contracts/modules were addressed in E08. Unknown historical configuration fields are retained without gaining public-API access.

Validation rejects invalid ports, Secure/proxy types, worker limits, damaged JSON, invalid project definitions, and native-setting types. Unreadable files are not replaced with defaults; repair them or restore a backup. Config owns a lock, atomically replaces files, and returns value copies. Multiprocess editing of one config.json is unsupported; independent instances need separate data directories.

The data root contains config.json, retained projects.json, translator.db, projects/, game_templates/, logs, plugin_data/, and devices/. Plugin code, Neko templates, and shared web assets stay with application code. The host supplies optional `PluginContext.data_dir`; creating/writing it is explicit. Quick Tunnel uses its own subdirectory and may reuse existing cloudflared under data-root/bin. Import/factory/start do not download binaries.

Native receives SCRIPTNEKO_DATA_DIR in its environment. On first use of a new location it copies valid old GTRTranslator profile settings only if the destination file is absent, without deleting/overwriting the old file. BAT launchers pass the selected directory and UTF-8, including spaces/non-ASCII names. Download them again after changing the data location.

## Explicitly moving an old installation

Stop the source server before copying. SQLite/WAL are copied to private staging and backed up from there with SQLite backup API, but database/project-file consistency still requires stopping all application writes.

```sh
uv run --locked python tools/migrate_data.py --from "/old/data" --to "/new/data"
uv run --locked python tools/migrate_data.py --from "/old/data" --to "/new/data" --apply
uv run --locked python app.py --data-dir "/new/data"
```

The first command shows the file plan. The second copies configuration, database, projects, recipes, plugin/device state, and existing bin. It excludes code, historical nested applications, and backups. It neither merges directories nor overwrites existing destinations. Links and destinations inside the source are rejected. After SQLite integrity verification and SHA-256 recording in MIGRATION.json, staging is renamed to the destination. Failures publish no partial destination. The source stays unchanged; no SQLite connect/checkpoint runs against it.

Do not run both copies as one shared project. Rollback means stopping the new instance and selecting the old directory; changes made after switching require separate transfer. MIGRATION.json proves a point-in-time copy, not continuous synchronization or an E10 backup.

## Lifecycle and tests

Use `runtime.executor(n).submit(...)` or `runtime.start_background(...)` for host work. Threads receive their application's context; do not retain a global Flask app or copied request context. Plugins own their resources through on_shutdown. Close blocks new requests, signals stop, waits for active HTTP/workers, then closes Socket.IO, plugins, native, and logs. Default HTTP/worker wait is 30 seconds. Timeout reports an error and requires another close after work finishes; dependencies still in use are not destroyed. Hard termination of hung foreign code remains an E07/E10 isolation concern.

`tests/test_plugin_app.application_fixture()` builds a fresh application per test without global-path changes or import-time startup. Low-level SQLite algorithm tests may still inject synthetic get_conn/cache; new application code does not use that fallback.

Tests cover import under operation auditing, two applications/caches/plugins/workers, start/close/timeout, CLI from another cwd, real test HTTP server, WAL migration, failed migration, setting precedence, and native-configuration migration.

## Remaining compatibility adapters — E11 update

Current responsibilities, consumers, tests, and removal criteria are in [Compatibility](COMPATIBILITY.md). The former E03–E09 work list was completed within the stage reports' scope, which does not imply every root facade was removed. M06.2c removed db_mysql and its path fallback.

Host/extensions import public types from `scriptneko.sdk`. `plugin_api` and `public_tunnel` aliases were removed in M05c.2a after consumer migration. Cloudflare plugin actions/lifecycle own tunnels. Config requires an explicit path; new entry points receive configuration from the factory. Importing app.py as a launcher dependency, or importing Flask/SQLite/bootstrap from domain/services, is forbidden. `tools/check_architecture.py` also checks tools/plugin imports; it is an AST check, not a sandbox.

## E03 addition — versioned schema

The factory initializes the versioned schema before constructing the project catalog. Project settings live in SQLite; retained projects.json has a checked hash and is not a second writer. Before upgrading old installations, read [Projects and migrations](PROJECTS.md), including complete backup/rollback to E02. Earlier E02 descriptions are historical reference points.

## First administrator — M06.2c and current onboarding

Normal first launch now uses the browser wizard described in [Installation](../en/getting-started/installation.md). The following offline maintenance contract remains available.

`tools/bootstrap_admin.py` runs offline without constructing Flask/runtime or discovering/loading plugins. CLI chooses DataPaths using launcher rules and holds the exclusive directory lock throughout account checking, password prompting, and writing. `--if-needed` does not prompt when any administrator exists, including inactive accounts. DataDirectoryLock rejects directories owned by running servers. Importing the tool initializes nothing.

Programmatic invocation requires a directory: `bootstrap(username, password, data_dir)`. There is no default beside-code database or scoped-runtime lookup. Username length is 3–100 after stripping; passwords are 15–1024 Unicode characters under the shared account/guest-password policy, with no symbol requirement. Never pass passwords as CLI arguments; interactive prompting uses getpass. release_smoke bootstraps before opening runtime to avoid taking an already-owned installation lock.

`FirstAdministrator` receives AccountsUnitOfWork and a hashing function. Checking for any administrator and creating one share a write transaction. Concurrent calls have one winner; others conflict. Existing passwords/inactive accounts are not overwritten. This internal operation is not exposed to plugins. Its original M06.2c contract had no HTTP endpoint; current browser onboarding adds a separate guarded setup flow rather than exposing this maintenance function directly.

The tool migrates schemas through `migrations.migrate` with explicit paths. [Configuration migration](CONFIGURATION_SCHEMA.md) atomically removes obsolete ADMIN_PASSWORD/ADMIN_USERNAME before opening the DB/creating an account; failed publication prevents account creation. `Runtime.initialize_database` also calls migrations directly. db_mysql and _DB_PATH fallback are removed; that removal itself adds no schema migration/data deletion.

For forgotten passwords, stop the installation and use `app.py --reset-admin-password --data-dir ... --admin-username ...`, or the bundled launcher's corresponding CLI. Recovery does not require the old password, requires local filesystem authority, and revokes existing sessions. Reactivation of disabled administrators is explicit through `--reactivate-admin`.

## Explicit paths and recipes — M06.3a

`Config(path)` has no default location. None, empty strings, and missing arguments are rejected before reads. Relative paths are anchored at object construction so later CWD changes cannot redirect writes. The final symlink is not dereferenced: atomic os.replace replaces that directory entry instead of writing through it elsewhere. Settings reads/writes preserve validation, installation secrets, and error semantics.

config.data_paths and beside-code data-directory constants are removed. DataPaths in CLI/factory is the only installation-location selector; explicit existing source installations remain supported. HTTP helper project_storage.project_path now takes projects_root first, supplied by access_policy from runtime. It neither creates nor selects installations. Path tests use their own directories.

Instead of a parameterless TemplateManager, the factory composes `ProjectRecipes(catalog=runtime.project_catalog, store=runtime.recipe_store)` from scriptneko.adapters.project_recipes. The adapter uses exactly store.registry, imports neither config nor runtime, searches for no sample store, and cannot inherit another application's active registry. Root template_manager.py and FileTemplate/GenericFileTemplate aliases are removed; internal format adapters live in scriptneko.adapters.format_files.

The translator view uses runtime.templates; plugin-action project existence checks use ProjectsRepository. They do not reconstruct managers/scans on every request. Action permissions remain checked. Historical recipe/project fields and Format API remain; data is not rewritten. ProjectsService owns creation/status/deletion.

## Appearance ownership — M06.3b1

Factory calls `appearance.install(app, registry=runtime.appearance, config=config)`. The installer registers its Blueprint, loader, Jinja environment, URL helper, and context processor. `app.extensions['scriptneko.appearance']` holds internal WebAppearance with the same explicit dependencies. There is no global appearance.registry, config_getter, or separate appearance_bp to register.

Pass appearance_root before application creation; replacing runtime.appearance afterward does not reconfigure the loader. UI_TEMPLATE still selects themes. Each request stores its choice in request.environ for that appearance layer; long-lived app contexts do not carry that cache into later requests.

LegacyWeb no longer registers appearance context. Public endpoints/names, administrator permissions, appearance API 3, and DOM contract 1 remain unchanged. These objects are host dependencies, not new public plugin SDK entries.

## Plugins, editor, and sessions without proxies — M06.3b2

Factory registers `plugin_web.create_blueprint(manager=runtime.plugins)`. Every application receives its own HTTP handlers/plugin context processor closed over that manager. Global plugin_bp/plugin_manager.manager no longer exist; fixtures must not replace modules. Bare previews/HTTP tests register a blueprint with their own PluginManager. Public `/plugins/` routes and extension contracts remain unchanged.

`http_security.install(app, sessions=runtime.sessions)` requires an explicit session-verification service. Unavailable storage still returns 503; revoked sessions 401. Late reads cannot send cookies deleting newer logins. Factory enter_request is the sole owner of shutdown request rejection.

The editor uses current Flask-application dependencies, without `_tm` or ContextVar dependency. It reads project settings through project_catalog without recipe reloads. The translator gets default providers from runtime.plugins. LegacyWeb no longer builds plugin/appearance context.

M06.3b2 removed `scriptneko.runtime.scoped` and `current_runtime(required=False)`. At that stage `current_runtime()` remained for test helpers only; production controllers no longer called it. Factory/lifecycle bind and runtime.context initially remained, pending helper/worker-context review. M06.3b3 below supersedes that intermediate state. runtime.executor continues to run work in the correct application context.

## Removing remaining facades — M06.3b3

legacy_web.py and runtime.web were removed. Factory installs `adapters.http.pages.install(app, projects=runtime.projects)` for `/` and `/my-projects` under existing endpoint names. It uses session-middleware-verified identity and ProjectsService. Member lists traverse all pages, filter drafts, and disclose no unauthorized projects. Dead emit_status_update/get_processing_status and configuration/recipe/file-cache/bootstrap aliases are removed; actual services remain in Runtime.

`ProjectCatalog` replaces LegacyProjectCatalog only for metadata reads, exposing no patch/delete. Production writes all belong to services; former methods were used only by test seeds. FixtureData.patch_project_metadata prepares historical/invalid states through explicit ProjectsUnitOfWork. Retirement tests use ProjectsService.retire.

The whole scriptneko.runtime module and bind_runtime/ContextVar were also removed, superseding M06.3b2: review found all remaining context readers were test helpers. Test current_runtime reads only current_app.extensions without a fallback. runtime.context still opens its own Flask app context; executor/background workers retain it and restore context after exceptions. Services continue to receive explicit dependencies; no replacement production singleton was introduced.

Fixture `application` now targets Runtime, not LegacyWeb. Tests use application.config/templates instead of config_manager/template_manager; initialize_database instead of _init_db_and_admin; dashboard_files.states instead of web.files_status. Tests retaining Runtime for another thread/context obtain the concrete object through application._get_current_object().
