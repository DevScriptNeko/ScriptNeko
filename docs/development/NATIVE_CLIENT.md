# Native overlay client

The Windows client is a separate process. `native_overlay.py` is the CLI entry point
for the editor and generated BAT files; it does not implement the window.
It does not import Tk during ordinary module import. It is not part of the public
plugin SDK.

## Interface language

The editor button sends `POST /api/v1/projects/{project_id}/local-devices/native-launch`
with mandatory JSON `{"language":"pl"}` (the current UI language code). The host checks
installed catalogs; it accepts neither paths, accounts nor process arguments from
the browser. The launcher passes the code through `--language`, including in a downloaded
BAT. This is the interface language, independent of the project's translation languages.

The renderer and controller use `scriptneko.localization.Localizations` and
`native.*` keys from the same `locales/{language}.json` as the browser. Missing
text falls back to the English catalog. Preferences and draft identity do not depend
on language; changing it does not create separate data copies. An open window
accepts its language at startup, so after changing the browser language,
close and reopen it. Internal Win32 window names and theme names
are identifiers/proper names, not catalog text.

## Module boundaries

| Module in `src/scriptneko/desktop/` | Ownership |
|---|---|
| `launcher.py` | Arguments, environment credential, handshake, single window |
| `transport.py` | Local Device API, JSON, SSE, timeout, authentication, stream closure |
| `controller.py` | Selected entry, live index, draft, debounce, conflict, response validity |
| `renderer.py` | Tk, text/undo, focus, geometry, options, theme application |
| `preferences.py` | Identity-based path, validation, atomic writes and resumable settings/drafts-pair import |
| `drafts.py` | Durable text/revision/operation ID, conflict resolution |
| `windows.py` | Win32, mutex, click-through, GDI rasterization |
| `spellcheck.py` | Installed Windows dictionaries, language selection, local checking through COM |

The renderer implements a small controller-view interface: `text`, `replace_text`,
`present`, `status`, `changed`, `conflict`, `destroy`. The scheduler provides
`after`/`after_cancel`; production uses the Tk root, while tests inject it.
The controller knows neither widgets, themes, Flask nor Win32. The renderer performs no HTTP.
Transport knows neither Tk nor draft files. Layers do not use `__getattr__`
to borrow private state. M06.1 removed the old import
`from native_overlay import NativeOverlay`. Renderer integration code imports
`scriptneko.desktop.renderer.NativeOverlay`; the CLI launcher and its arguments
remain unchanged. The renderer is a desktop implementation, not a public SDK.

HTTP/SSE and spellcheck threads enqueue callbacks. Every 25 ms, the Tk thread
receives up to 100 callbacks. Only that thread changes controller state, draft files
and widgets. Queue processing stops on closure. We do not call
`root.after` from a network thread because it can wait for the Tcl loop.

## Spelling dictionaries

Open **Global Settings → Spelling**. **Check spelling** enables
underlining of misspelled words in the editing field. **Project language** selects
a dictionary for the current project's `target_locale`; the list also allows choosing
a specific installed variant. Enablement and language belong to the account and apply
to all its projects. The native overlay fetches the same snapshot through the
authenticated Native API; its preference file does not store these options.
Old device `spellcheck`/`spellcheck_language` fields are ignored and cannot
overwrite account settings. Dictionary management is not duplicated in the overlay.

The [SpellingSettings/v1](../../schemas/spelling-settings.openapi.json) contract
supports `GET/PATCH /api/v1/settings/spelling`: active session, own account,
revision and an idempotent write identifier. Translators and administrators have
the same access to their own preferences. A write wakes the existing Native SSE stream
only for that account; reconnect always fetches current state. Changes to
the system dictionary catalog wake all local overlays. There is no timer
reading preferences every second or separate device-configuration source.

The repository contains no `.dic`/`.aff` files: it uses the
[Windows Spell Checking API](https://learn.microsoft.com/en-us/windows/win32/api/spellcheck/nn-spellcheck-ispellcheckerfactory).
The list comes from `get_SupportedLanguages`, not the interface-language list
or all available system locales. The API returns
[specific language variants](https://learn.microsoft.com/en-us/windows/win32/api/spellcheck/nf-spellcheck-ispellcheckerfactory-get_supportedlanguages),
such as `pl-PL`. Neutral `pl` resolves to the default Windows variant
or the only installed variant of that language. An explicit `en-GB` is not
replaced with `en-US`, nor a missing English dictionary with a Polish one.
A removed dictionary remains visible as an unavailable selection.

**Download in Windows** opens the
[system Language & region settings](https://learn.microsoft.com/en-us/windows/apps/develop/launch/launch-settings#time-and-language)
through the fixed `ms-settings:regionlanguage` URI. Add a language there and download its
**Basic typing** features. Windows manages package downloading,
verification and updates. Return to global settings and choose **Refresh
dictionaries**; opening the tab also refreshes the list. Downloading a package alone
does not confirm spelling support for a language—the API's
new enumeration determines availability. The application neither runs an elevated
installer nor downloads dictionaries from arbitrary addresses.

Dictionary enumeration and `POST /api/v1/settings/spelling/dictionaries/download`
are available only through direct loopback in the local profile without
forwarding headers. Remote users still manage their own enablement/language,
but cannot read server dictionaries or open its Windows settings.

Enumeration and checking run outside the Tk thread. Text checking starts
after 420 ms of inactivity; at most one check runs at once.
Changes during a check coalesce into a check of the latest text. A generation
and repeated text/language validation reject stale responses after a change
of dialogue, dictionary or closure. Windows UTF-16 ranges are converted to
text indices before underlining, including emoji. Dialogue tags are
ignored. Text is sent neither to the server nor an external AI provider.

## Protocol and identifiers

Before creating a window, the client requires an authenticated
`GET /api/v1/local-device/projects/{project_id}/native/handshake`:

```json
{"success":true,"api_version":2,"server_id":"UUID","project_id":"UUID","actor_id":1,"project_name":"Island"}
```

This is Local Device API 2 with the shared v1 device boundary: direct numeric
loopback, `Authorization: Bearer …`, a credential restricted to the project,
user and `native` scope, and the `X-ScriptNeko-Device-API: 2` header.
A browser cookie does not replace the credential. Proxy/forwarded requests are
rejected. Transport uses neither system proxies nor HTTP redirects.
It neither stores the token in settings nor supplies it in process arguments.

The server UUID is generated once in `installation-id` in the data directory. It is
nonpublic installation metadata, not a secret. Changing the port,
directory name or SECRET_KEY does not change it. Preserve this file when backing up/restoring
the same installation. Do not copy it when creating a new independent installation.
The project UUID comes from the E03 catalog; the actor ID separates local drafts
of different accounts. Deleting a project and recreating the same name does not
restore the deleted project's preferences.

M04p/M04q move writes, handshake, state and events to API v1.
[Reads and SSE contract](NATIVE_READS.md); the four old entry points were removed.
Writes use NativeTransport.save and an ID-based endpoint; an old process must
restart after an update. The new endpoint requires an explicit API 2 header.
[Draft and protocol migration details](NATIVE_EDITS.md).
The new client requires a handshake; with an old server it stops startup with
a reconnect/version message instead of inferring identity from the URL.

JSON has a 2 s timeout and a 2 MiB response limit. SSE has a 20 s read timeout,
a host heartbeat and a 64 KiB single-line limit. SSE failure restores polling
every 2 s; open SSE after a state fetch eliminates unnecessary polling. Navigation
during a request discards its stale response and fetches the correct entry.
There is no automatic write retry after an uncertain error.

## Saving and closing

Editing persists a local draft and schedules autosave after 650 ms. `begin` retains
the same operation ID during uncertain retry. A receipt applies to a specific
entry and content version; it does not clear a later edit or another dialogue.
A conflict retains both versions for the user to decide. An old state response
cannot replace an entry whose higher revision is already acknowledged.

`close` persists the draft and request in a file, cancels controller timers, marks
transport stopped and destroys the view. Closing HTTPResponse may
wait for a reader lock, so a separate daemon does it. There is no join
on the UI thread. The renderer also cancels its hover/render/spellcheck timers before
destroying auxiliary windows. After restart, the draft requires
deliberate resumption instead of automatic submission.

A theme change updates existing controls through ThemeBindings. It neither
recreates Text nor resets undo/focus/draft/autosave. Changing dialogue
resets undo so undo cannot insert text from the previous entry.

## Preferences and migration

The new file is `devices/native_overlay_<hash(server,project,actor)>.json`, with
a corresponding `.drafts.json` beside it. The base is SCRIPTNEKO_DATA_DIR supplied by
the host, or the local GTRTranslator profile outside it. Writes use a temporary file
and atomic replace. M04p does not change the current SQLite V10 schema.

Old files recognized only a folder name; they do not prove their server
or account of origin. We do not copy them automatically. They remain in place.
For deliberate recovery, start the client with its normal credential
and the additional `--import-preferences <stary-plik.json>`. This option does not overwrite
existing new settings/drafts. It retains fonts, opacity and geometry,
and imports the adjacent `.drafts.json` marked `unverified`.

Opening a recovered dialogue displays its local text. Before any
write, compare it with the current server entry and choose local text
or the server version. The old operation ID remains only in the original file;
deliberately choosing the local version starts a new write against the current revision.
Entries whose IDs no longer exist remain in the file for manual recovery.
Do not import a file from another project. The original is not deleted.

M06.5: import requires closing the existing overlay for that identity. Drafts
receive revision 0 and require comparison regardless of old runtime fields.
The `.import.json` journal blocks use of a partial settings/drafts pair.
After a failure, repeat the same command with unchanged sources. A replay never
overwrites a changed target file. [Format, restore and limitations](DATA_ADOPTION.md#c12--explicit-native-import).

## Change acceptance

```text
python -m unittest discover -s tests -p test_native_client.py
python -m unittest discover -s tests -p test_native_preferences.py
python -m unittest discover -s tests -p test_overlay_close.py
python -m unittest discover -s tests -p test_native_overlay_theme.py
python -m unittest discover -s tests -p test_native_workflow.py
python -m unittest discover -s tests -p test_native_spellcheck.py
```

The first two suites cover the controller and HTTP without a desktop. The theme suite tests
real Tk/GDI on Windows: text/undo, refresh/fallback, focus, opacity,
autosave and closure during a blocked write. They are explicitly skipped outside
Windows; merely importing the code is not a substitute. Tests do not launch a game.

`test_native_workflow.py` combines real Tk with a separate local-server process:
autosave, SSE, theme/preferences, empty target, close/reopen, offline draft
and lost-ACK retry without another revision. Control input is
programmatic; the main window is hidden. [Results and closure fixes](R02_NATIVE_RESULTS.md).
Closure also removes timers created while destroying layers; SSE reads
and HTTPResponse closure are synchronized outside the UI thread.

Full game support, DPI/multiple monitors and a specific system
spellchecker require separate environmental acceptance. Server import is
tested with Tk/renderer/Win32 loading prohibited. Linux CI remains a separate
job; a local Windows result does not claim execution of Linux CI.

Editor launch and credentials: [DEVICE_CONNECTIONS](DEVICE_CONNECTIONS.md).
The host starts the process through NativeLauncher; token and data root are in the environment,
with child registration under a lock shared with shutdown.

## Startup and layer geometry

The launcher performs the handshake once and passes the accepted identity and
same localization catalog to the renderer. The first state read starts without
a 100 ms delay. Tk first maps the invisible main window and processes its Map
event to obtain actual control coordinates and sizes. Only then does
the renderer set geometry and map the background, header, resize and input surfaces.
Text/background opacity is restored after layer alignment. Every auxiliary window's
geometry is set before its first mapping; a requested-position cache
does not replace checking actual Tk geometry.

The previous startup synchronized a hidden root that reported `1x1+0+0`.
On Windows the background stayed at `(0,0)` although root and cache indicated `(402,315)`.
This was reproduced with real Tk, alpha 0 and temporary
preferences; `test_native_startup.py` checks all layer positions before
the constructor returns, without later movement or event pumping.

DPI awareness is set before creating Tk. Restoring settings preserves
absolute negative coordinates on additional monitors (`+-80`); after a monitor is disconnected,
a wholly inaccessible window returns to the nearest work area.
Monitor-rectangle tests cover a screen left of and above the primary screen. They do not
claim manual acceptance of every physical DPI/monitor arrangement.

Optional `--startup-report <plik.json>` records monotonic milliseconds for
launcher import, localization, handshake, theme/preferences, Tk creation,
controls, aligned window, first state and first dialogue pixels.
When NativeLauncher starts it, the measurement start is supplied through
`SCRIPTNEKO_NATIVE_LAUNCHED_AT` immediately before Popen. The report contains no
credentials, account/project identifiers or dialogue content. A CLI launched
without that marker measures from launcher-module import. Without `--startup-report`,
times remain only in process memory.

Rasterization converts BGRA→RGB channels using buffer slices instead of a Python loop
over each pixel. Position changes still retain the existing PhotoImage;
redrawing is needed after size, text or appearance changes.

```text
python -m unittest discover -s tests -p test_native_startup.py -v
python -m unittest discover -s tests -p test_native_overlay_layout.py -v
```

The CLI test uses a separate temporary HTTP endpoint, synthetic credential
and preferences. It confirms one handshake and source/target rendered by
real Tk/GDI. It opens neither a project nor the active server's data directory.

### Recalling an existing window

The `NativeLauncher` adapter requires `server_id`, an `authorize` port
and `actor_id` on every call. It retains only its own processes,
keyed by `(server_id, project_id, actor_id)`; finding a window also requires
a matching PID. A live process still starting is not duplicated.
The child's token remains in adapter memory and is excluded from diagnostic
representations. Factory supplies native-credential validation covering
permissions, account activity, expiry, revocation and password changes.

A new token issued for a click does not refresh the token in a running child.
When the previous one becomes invalid, the adapter sends `WM_CLOSE` to its own window;
the normal closure path preserves the draft. It waits at most 2 s
for process exit. If the process is still running, it returns an error instead of launching
a competing copy. The next valid launch uses a fresh credential.
The native adapter requires Windows.

HTTP transport uses `OpenerDirector` with explicit HTTP/error handlers,
without proxies, redirects or HTTPS/FTP/file. Opening a local
window therefore does not initialize the unused Windows certificate store. Tests in
`test_native_client.py` preserve transport-boundary verification, while
`test_device_connections.py` checks process ownership and relaunch
after credential invalidation. Before/after measurements are recorded in
`.artifacts/native-startup/acceptance-20261008.json`.
