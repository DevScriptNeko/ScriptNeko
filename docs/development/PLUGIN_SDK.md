# Public SDK 2.27.0 — author guide

Authors of new engine plugins should start with the
[new plugin design standard](NEW_GAME_PLUGIN_STANDARD.md).
It distinguishes working APIs from planned profile packages and the starter;
rewriting plugins does not include migration of old projects.

The plugin contract supports API 2 only. Extensions import `scriptneko.sdk` and
its documented `local_device` and `testing` modules. The former `plugin_api` alias
was removed in M05c.2a. SDK 2.0 removes folders as project identities.
Do not import `app`, the manager, repositories, runtime or host tables.
`tools/check_architecture.py` checks this. The public import paths are exactly
`scriptneko.sdk`, `scriptneko.sdk.local_device` and `scriptneko.sdk.testing`.
The SDK's internal `contracts`, `services`, `manifest` and `_scope` modules are
implementation details; import their public types from `scriptneko.sdk`. The AST
check does not cover every dynamic import or attribute access and is not a
sandbox. Relative imports of your own plugin helpers are allowed.
Alias retirement rules: [COMPATIBILITY](COMPATIBILITY.md). Example:
[Workbench](../../examples/plugins/workbench/README.md).

## Versions and declarations

- `api_version: 2`: the only supported plugin contract. API 1 is rejected
  before code import. `min_sdk: "2.0.0"` (also the default when omitted)
  specifies the minimum release within API 2. Python `SDK_VERSION` and JS
  `ScriptNeko.sdkVersion` are `2.27.0`. Set `min_sdk: "2.27.0"` when using
  the [native helpers](../en/development/sdk-reference.md#native-codec-helpers)
  added in that release. New native format packages that depend on
  the host's additional original-based reconstruction guards must require
  `min_sdk: "2.25.1"`; an older host must reject the package rather than export
  without those checks. Plugin API and game-asset API numbers are unchanged.
  Profiles using `vn_unity_wee_xml:hd-native-display-text` require SDK 2.26.1 for
  the canonical native XML reconstruction check.
  Import services require
  `min_sdk: "2.1.0"`; the startup slot and wizard bridge require
  `min_sdk: "2.2.0"`. The `characters.import` slot requires
  `min_sdk: "2.3.0"`. `host.enrichment.image_thumbnail` thumbnails require
  `min_sdk: "2.4.0"`; originals do not need to be downloaded from the source again.
  The optional `wizard.enrichment` step after the glossary requires
  `min_sdk: "2.18.0"` and works only on the dashboard.
  Portable plugin content requires `min_sdk: "2.5.0"` and explicit
  `register_project_transfer` registration, described below.
  A host-enforced output limit requires `min_sdk: "2.6.0"` and
  `register_provider(callback, output_token_limit=True)`.
  Image input requires `min_sdk: "2.7.0"`, the `vision` capability and an
  explicit `image_input(model)` returning `ImageInputCapability` with a token
  upper bound for the verified model. [Full image contract](GRAPHICS_AI.md).
  SDK 2.8 allows registering up to 10 images per call and a separate
  `image_edit` capability. [Pixel editor implementation](IMAGE_EDITING_PLUGINS.md).
  SDK 2.9 introduces `archive_codecs`, `image_codecs` and `game_profiles`: streaming
  archive codecs, bidirectional image codecs and declarative game recipes.
  [Full guide and CatSystem2 example](GAME_ASSET_PLUGINS.md).
  SDK 2.10 adds an optional synchronous `validate_config(config) -> None`
  to formats and game-asset codecs. The host uses it to check configuration
  and pinned variant availability before reading archives and exporting,
  including unchanged exports. The validator does not read files or mutate
  host state; reject invalid configuration with `FormatError` (formats) or
  `GameAssetError` (asset codecs).
  [Game-specific CST/HG3 variants](CATSYSTEM2_PATCHES.md).
  SDK 2.11 exposes shared `RasterImageCodec`, `decode_png_rgba` and
  `encode_rgba_png` from `scriptneko.sdk`. Native rasters and large atlases
  do not require copying a codec or importing another plugin's private files.
  [Raster contract](GAME_ASSET_PLUGINS.md#shared-native-rasters-sdk-211).
  SDK 2.19 adds optional `game_profile_catalog`: a descriptive profile index
  that lets administration show game names without executing plugin code.
  It requires `min_sdk: "2.19.0"` and `game_profiles`.
  [Index generation and validation](GAME_ASSET_PLUGINS.md#descriptive-profile-catalog-sdk-219).
  SDK 2.20 adds optional `GameProfile.vndb_id`: a canonical VNDB identifier
  in the immutable profile snapshot and index. Profiles with this field
  require `min_sdk: "2.20.0"`; profiles without it retain their existing contract.
  The wizard exposes the identifier for VNDB Companion suggestions; retrieving
  metadata requires an explicit user action.
  SDK 2.20 also exposes `game_profiles_file`: a separate profile-data package
  without an `entrypoint`, code, services or state. The host validates its JSON
  during discovery, installation and activation, then registers ordinary `GameProfile` objects.
  [Data-package contract](GAME_ASSET_PLUGINS.md#data-only-game-profile-packages-sdk-220).
  SDK 2.21 raises `MAX_GAME_SOURCES` to 8,192 physical files. A profile exceeding
  4,096 requires explicit `min_sdk: "2.21.0"`, including in data packages.
  The profile snapshot limit remains 16 MiB and the input-data limit 16 GiB.
  [Import, export and installer boundaries](GAME_ASSET_PLUGINS.md#large-source-sets-sdk-221).
  For a profile with a restricted dialogue source language, declare canonical
  `source_locales` and `min_sdk: "2.24.0"` or later. The host checks the
  selected language before reading dialogue input. Image-only imports retain
  their own codec and package validation rules.
  A format that requires host cancellation or original-based validation of
  `vn_renpy_container:rpyc-large-isolated` requires `min_sdk: "2.25.0"`.
  Long-running format adapters may additionally implement
  `parse_with_cancellation(raw, config, cancellation)` and
  `render_with_cancellation(document, translations, config, cancellation)`.
  Call `cancellation.check()` periodically and stop promptly when it raises.
  Keep the ordinary `parse` and `render` methods: callers without a cancellation
  token still use them. Native publication has a separate durable phase that
  cannot be cancelled after publication begins.
- Python uses only `project_id`; JavaScript uses `projectId`. These are durable
  catalog project identifiers, never folders. `None`/`null` means global context.
  There is no `project` alias or automatic folder conversion.
  `TranslationRequest.file_key` is project-relative; `EDITOR_AI` and `LIVE_TEST`
  represent calls without a file. `host.action(name, payload)` selects the route
  according to the manifest scope. [HTTP contract](HOST_API_V1.md).
- `version`: plugin code version, using semver. Updates require a restart.
  The queue snapshot includes the manifest and provider code; an existing job
  never silently changes them.
- `settings_version`, `data_version`: independent, increasing integers, default 0.
  A data version newer than the code blocks the plugin instead of corrupting data.
- `dependencies`: Python distribution names mapped to exact tested versions,
  for example `{"requests":"2.34.2"}`. A missing/different version fails before
  entry-point import. The host does not install dependencies. `requirements.txt`
  must match the manifest. Libraries share the application environment; they are not isolated.

Registration capabilities: `translation`, `vision`, `hooks`, `actions`, `ui`,
`auth_challenge`, `formats`, `archive_codecs`, `image_codecs`, `game_profiles`.
Service access must also be declared:

```json
"services": ["documents.read", "documents.write", "jobs.read", "jobs.control", "storage", "formats"]
```

Do not grant everything unnecessarily. These declarations control the SDK
facade; they do not restrict the privileges of trusted Python or JS code.
The `Manifest`, `Capability` and `Service` types match the
[schema](../../schemas/plugin-v2.schema.json).

## Context and threads

Keep `context.host` from `setup` in callback closures. Its `invocation`
is the current immutable context: `actor_id`, `project_id`, `request_id`,
`surface`, `readonly`, `cancellation`. It comes from the host session, job
author or event, not `user_id` fields supplied in an action payload.
Every service rechecks current account activity and project access. Guests
can invoke write validators but do not receive access to data services.

There is no active invocation during setup/on_start/on_shutdown or in a new
thread of your own. Services then return `PluginError(code="context")`.
Do not retain context for later use or pass the facade to another plugin.
Asynchronous functions, generators and ordinary callbacks returning a coroutine
are rejected.

Actions, providers, formats and hooks can run concurrently. Setup, startup,
configuration and cleanup use a short per-plugin lock; the host does not hold
it for the entire provider/action call. A plugin must protect its own shared
resources without blocking other extensions. Callback settings are a copy.

Cancellation is cooperative: check `host.invocation.cancellation.requested`
or call `.check()` between expensive steps. Disabling/shutdown signals
cancellation for that plugin. Pausing/cancelling a job signals only its call.
This does not interrupt arbitrary threads or HTTP requests, or reverse charges.
Providers must still honor `request.timeout`; never report false success after an error.

## Documents and writes

`host.documents.list(limit=50, offset=0)` returns `items` with `id`, `file_key`,
`total`, `limit`, `offset` in the current project. The limit is 1–100.
`host.documents.entries(document_id, limit=100, offset=0)` returns `items` with
identifiers, source/target, status, revision and lock. The host checks ID
membership. You receive neither paths nor a SQLite connection.

```python
from scriptneko.sdk import DocumentChange

def save(actor, payload, settings):
    return host.documents.apply([
        DocumentChange(payload['document_id'], payload['entry_id'],
                       payload['expected_revision'], {'target_text': payload['text']})
    ], payload['operation_id'])
```

Writes are available only inside an action with `documents.write`. They use
EditService, current roles, locks, every validator and one transaction containing
history, TM, revision, receipt and outbox. `operation_id` is a stable intent ID,
16–128 URL-safe characters. Retry the same intent with the same ID; never generate
a new one merely because the response was lost. A different revision produces
`PluginError(code="conflict")` with `current`; do not overwrite it automatically.
Change fields: target_text, entry_status, is_locked, lock_note. Changing the source
requires the existing import-preview process, not an ordinary editor action.

## Queue

`host.jobs.list()` and `.get(job_id)` require `jobs.read`, an active administrator
and a project. They return public summaries without secrets or provider responses.
`list()` selects current-project IDs in SQL before materialization, retaining
its detached terminal history too. It does not read summaries from all projects
for filtering in Python. The SDK list shape is unchanged; paginated HTTP Jobs
is a separate contract. [Scale evidence](R02_JOB_HISTORY_RESULTS.md).
`.control(job_id, action, confirm_retry=False)` requires `jobs.control`, an action
and the same permissions; action is pause/cancel/resume. Resuming uncertain/failed
work requires deliberate `confirm_retry=True`. The SDK offers no hidden launch
of paid jobs. The existing translator interface approves their creation.
[Full queue contract](JOBS.md).

## Events and transaction boundaries

`context.on(event, callback)` is the public event-service subscription interface.
Event names and payloads are listed in [PLUGINS](../PLUGINS.md#backend-hooks).
There is no arbitrary event publication impersonating user edits. In
`editor.before_save` and `translation.before`, context is read-only; the SDK
prohibits document writes, job controls and plugin-state mutation.
A validator runs inside the edit transaction: no network, side effects or
recursive writes. Read the proposal from the payload rather than an old DB
snapshot. A validator exception, including an unexpected one, blocks the whole operation.

`editor.after_save` has durable retry with a separate acknowledgement per
plugin, `event_id` and `revision`. Its failure neither rolls back the write nor
blocks export. It may update its own state but cannot recursively write documents.
`translation.after` is not a durable notification of a saved translation.
External effects can repeat after a crash between HTTP and acknowledgement;
the Discord receiver documents this boundary in its README.

## Formats

Units returned in `Document.units` become ordinary managed dialogue entries
and can be selected by translation jobs. `Unit` has no editability or lock
field; an informational diagnostic does not lock an imported unit. Expose
only literals the renderer can safely change. Preserve opaque/read-only
literals in the original raw document and private state, and use a separate
inspection adapter when a broader projection is useful. Keep stable keys
and order for the editable import projection.

Declare the `formats` capability and, for example, `"formats":["my_plugin:dialogue"]`.
Call `context.register_format(adapter)` during setup. The adapter has api_version=1,
a manifest-matching format_id, synchronous parse(raw_bytes, config) → Document
and render(document, translations, config) → bytes. Document and Unit are available
in the public SDK. Do not read or write files inside the adapter; work on the
supplied snapshot. [Format API 1](FORMATS.md) defines diagnostics and limits.

A recipe uses the same ID as template_type. The host registers a proxy before
loading recipes; plugin code executes only when the format is used. A disabled
or broken plugin produces FormatError; other adapters remain available.
`host.formats.parse(...)` / `.render(...)` expose the same validated service
in callbacks declaring the formats service. Do not invoke the adapter recursively
through its own format. The Workbench example preserves metadata and the original
with an empty projection; the test harness checks translated-value roundtrips.

## State and project configuration

Plugins are installed and enabled installation-wide. Callback `settings`
contains installation-administrator configuration, including secrets. Provider,
language and recipe selection belong to the project. There is no hidden
inheritance of secrets from payload fields or automatic plugin activation by a project member.

`host.storage.read()` and `.update(transform)` expose the plugin's own JSON
object. Scope is automatically `project:<stable ID>` in project callbacks and
`installation` in global administrator actions. Panel authors may store their
own project preferences here. This is not a general API for host project settings.
Each scope is limited to 1 MiB; only finite JSON values are allowed.
`update` reads, transforms and writes in one transaction. The transform is pure
and synchronous; an exception rolls back the write. Do not call other services,
storage or the network inside it. Concurrent increments do not lose data.

The host stores state in `plugin_data/<id>/state.sqlite3`. This is a private
adapter format: use the SDK rather than reading plugin tables. `context.data_dir`
is for special resources, such as a pinned tunnel executable; do not escape to
parent directories or use it instead of host services.

## Importing project context — SDK 2.1

A catalog plugin declares `services: ["project.read", "enrichment.prepare",
"enrichment.apply"]` and project administrator actions.
`host.enrichment.read()`, `.preview(proposal)` and `.apply(preview_id, operation_id)`
recheck the current administrator and project. Actor, plugin and project come
from invocation; they are not parameters an extension can use to widen access.
Preparation and application are available only inside an action.

```python
from scriptneko.sdk import EnrichmentProposal

def review(actor, payload, settings):
    proposal: EnrichmentProposal = {
        "source": {"namespace": "my_catalogue", "id": "game-1",
                   "url": "https://example.org/game-1", "label": "Game",
                   "license": "Source terms", "snapshot_sha256": payload["snapshot_sha256"]},
        "characters": [{"source_id": "person-1", "target_id": None,
                        "name": "Alice", "gender": "N", "desc": "",
                        "aliases": [], "speakers": payload["selected_speakers"],
                        "selected_fields": ["name", "speakers"]}],
    }
    return host.enrichment.preview(proposal)

def apply(actor, payload, settings):
    return host.enrichment.apply(payload["preview_id"], payload["operation_id"])
```

The transport retrieves data before preparation. Supply optional images as
bytes with an origin URL, never a host path. The host validates images, binds
the saved preview to revisions and atomically saves context, glossary, cover,
portraits, provenance and receipt. Apply performs no network requests or plugin
callbacks. `selected_fields` distinguishes omitted fields from deliberate clearing.
A later import compares the source, previous import and local changes. Explicitly
replacing a conflict requires preparing a new preview.

An uncertain response requires retrying the same `preview_id` and `operation_id`.
A definitive `conflict` requires another review, not an automatic overwrite.
Disabling the plugin retains approved data. Full types, limits and rules:
[Project Enrichment](PROJECT_ENRICHMENT.md). Example with durable caching:
[VNDB Companion](../../plugins/integrations/vndb/README.md).

## Character and wizard panels — browser SDK

The manifest declares slots and permissions for each surface, for example:

```json
"ui": {
  "dashboard": {"js": ["panel.js"], "css": ["panel.css"],
                "slots": ["wizard.enrichment"], "access": "admin"},
  "editor": {"js": ["panel.js"], "css": ["panel.css"],
             "slots": ["characters.import"], "access": "admin"},
  "translator": {"js": ["panel.js"], "css": ["panel.css"],
                 "slots": ["characters.import"], "access": "admin"}
}
```

The manifest above requires `min_sdk: "2.18.0"` because of the new wizard step.

`host.mount(title, {slot: "characters.import"})` requires a declared, available
slot and SDK 2.3. The slot belongs to the project's **Characters** view on the
`editor` and `translator` surfaces; the dashboard does not expose it.
It is an optional source-import location, for example for VNDB. Core characters,
context, manual editing, CSV and visual speaker relationships belong to the host
and work without a plugin. Each mounted importer receives a separate tab and
an item in the mobile section selector. Its name comes from the `title` passed
to `host.mount`, without host dependencies on a specific plugin. Switching sections
retains the mounted panel and state; removing the panel also removes its tab
and restores the character list if that tab was active. The extension uses
enrichment services and publishes their result through `host.enrichmentApplied`;
it does not change forms or relationships in another module's DOM. The host
synchronizes this view through `project:configuration-state` and protects
unsaved changes/import through `project:enrichment-before-apply`. Import must not
depend on the project settings tab. Slots have no compatibility aliases.

`wizard.start` works only on the dashboard, from the first wizard step, before
a project exists. Declaring it requires SDK 2.2. `wizard.enrichment` (SDK 2.18)
is a separate optional step after the glossary. The host shows it only when
an active extension mounts a panel there. The project and sources already exist
at this point; the host saves local glossary changes before entering. This is
the appropriate place for additional catalog data such as VNDB, instead of
expanding the initial file-selection step. The dashboard also exposes
`wizard.context`; after upload, the wizard publishes `wizard:project-changed`
with `projectId` and `active`. A panel may request the current state again with
`document.dispatchEvent(new CustomEvent("wizard:project-state-request"))`;
it need not wait for another step change. A dashboard panel action passes this
ID explicitly: `host.action(name, payload, {projectId})`. It does not read the
ID or changes from the wizard's private DOM. Before waiting for a save on close,
the host publishes `wizard:closing`; the plugin should cancel deferred
preparation timers then. `active: false` means actual closure after a successful draft save.

### Wizard bridge and data before project creation

`host.wizard` is available only on the dashboard of a plugin declaring
`wizard.start`, `wizard.context` or `wizard.enrichment`. It is unavailable in
the editor and translator. One wizard owner stores plugin data with the project
name, files and user options; extensions do not create a second draft store.

The wizard stores characters, glossary and story context in an explicit data
model rather than format-step forms. Importing and merging characters preserves
this data across step changes and draft restoration. In AI mode, provider selection
and translation instructions are separate steps; `suggest({prompt})` fills the
instruction step. Manual mode skips both AI steps. Account creation in the access
step belongs to the host; passwords are neither draft data nor plugin data.
The account is created immediately; project roles are assigned only when the wizard completes.

- `read()` returns a copy of the plugin's own JSON object or `null`.
- `await write(value)` saves a JSON object or `null` and returns `boolean`.
  The limit is 256 KiB encoded as UTF-8. Functions, accessors, cycles, non-finite
  numbers and class instances are not JSON data. A `false` result blocks the
  dependent operation; do not continue an import whose intent was not saved.
  Reads and writes use copies.
- `await suggest({name?, prompt?})` suggests a name (up to 200 characters) and
  translation instructions (up to 100000 characters), also returning `boolean`.
  The host retains fields previously edited by the user. Do not change wizard
  inputs directly. Other keys are rejected.
- `busy(true)` blocks wizard navigation and closing during plugin preparation.
  Always call `busy(false)` in `finally`. The SDK also releases the lock on
  disposal or failed registration. The preparation lock does not replace
  checking saved context through `projectState`.
- `onReady(async ({projectId}) => boolean)` registers a stage executed after
  upload, when a canonical project exists, before wizard completion. Return
  `true` only after receiving acknowledgement of all work. `false` or an error
  blocks completion; the next attempt must recover the same import intent.
  The returned function removes the callback; SDK disposal also removes it.
  If the dashboard declaration includes `wizard.enrichment`, the host defers
  this callback until the user explicitly continues from that step. Restoring
  a draft at the start, formats or glossary step does not trigger late import.
  Later steps and completion may recheck an acknowledged result; the callback
  must be idempotent and recover the same operation. Execution timing follows
  the manifest; plugins do not pass their own stage to `onReady`. Declaring
  both slot types also selects the late stage.

```js
ScriptNeko.register('catalog', host => {
  if (!host.wizard) return;
  const panel = host.mount(host.t('import.title'), {slot: 'wizard.enrichment'});
  const pending = host.wizard.read();
  // Render panel with DOM nodes. Persist source/choices through write(),
  // then suggest a prompt through suggest(). The project name is already frozen.
  host.wizard.onReady(async ({projectId}) => {
    // Use the same persisted import command when retrying an uncertain response.
    return await applySelectedCatalogData(projectId, host.wizard.read());
  });
});
```

The bridge does not make network requests or mutate DOM on the plugin's behalf.
Calls use the public `ScriptNekoWizardBridge` owner, check activity after await
and reject results after plugin deregistration. An unavailable bridge is an error,
not permission to skip a save or import stage.

`host.projectState({projectId})` returns `ready`, `dirty`, `busy`. Before import,
require a ready, saved context and successful `host.beforeEnrichmentApply(projectId)`.
Publish busy state through `host.enrichmentApplyState(projectId, busy)`; after
receiving the receipt, call `host.enrichmentApplied(snapshot)`. The host refreshes
canonical configuration while preserving local fields outside the import. Pass
the server receipt unchanged: `configuration_revision` (64 hex characters) must
match the exact configuration read; `revision` belongs to the separate enrichment
resource. A newer read does not acknowledge your write. On mismatch, the wizard
retains local fields and requires explicit reloading of the entire configuration.
Aborting the browser wait does not roll back the server transaction. Clean up
resources with `host.onDispose`. [JS/TS types](../plugin-sdk.d.ts) and
[localization](PLUGIN_LOCALIZATION.md).

`host.commandJournal(name, {projectId, validate})` stores command intent in
the current tab's `sessionStorage`, separating installation, account/guest,
project, plugin and command name. It returns `read()`, `write(command)`, `clear()`
and `problem()`. Reads and writes use copies; the limit is 256 KiB. Recover an
existing intent before preparing a new one. Call `write` before every transport
attempt, including retries; `false` prohibits sending the command. A pending
command cannot be replaced; damaged/foreign or modified records remain evidence
and block writes. Clear only after checking receipt identity or explicitly
resolving a definitive rejection. Do not automatically discard an uncertain
write on reload. Closing the tab ends this journal; durable operation receipts
still belong to the server.

## Portable project content (SDK 2.5)

A plugin may explicitly declare project data carried by the full project package.
The package format stores a `ProjectExtension` envelope with `plugin_id`,
`plugin_version`, an independent `data_version` and JSON `data` object (at most
1 MiB, without binary data, code or non-JSON values). Import `ProjectTransferContext`,
`JsonObject` and callback types from `scriptneko.sdk`.

```python
def export_project(state, context):
    # Explicit field list; no cache or other private state field enters the package.
    return {'bookmarks': [
        {'document_id': mark['document_id'], 'entry_id': mark['entry_id'],
         'note': mark.get('note', '')}
        for mark in state.get('bookmarks', [])
    ]}

def validate_project(version, data, context):
    if version != 1 or set(data) != {'bookmarks'} or not isinstance(data['bookmarks'], list):
        raise ValueError('Unsupported bookmark data')
    for mark in data['bookmarks']:
        if (set(mark) != {'document_id', 'entry_id', 'note'}
                or not isinstance(mark['document_id'], str)
                or type(mark['entry_id']) is not int or not isinstance(mark['note'], str)):
            raise ValueError('Invalid bookmark')
    # Validator returns None without modifying data or host services.

def import_project(version, data, context):
    # Migrate supported earlier format versions into the native plugin scope here.
    return {'bookmarks': data['bookmarks']}

def remap_project(state, context):
    return {'bookmarks': [
        dict(mark, document_id=context.document_ids[mark['document_id']],
             entry_id=context.entry_ids[mark['entry_id']])
        for mark in state['bookmarks']
    ]}

def setup(context):
    context.register_project_transfer(data_version=1, export=export_project,
        validate=validate_project, import_data=import_project, remap=remap_project)
```

Every callback must be synchronous and pure. The host supplies detached JSON
copies and immutable context. Import order: validate the original version,
`import_data` creates the native scope, then `remap` maps explicit references.
The portable format has its own version; `migrate_data` still concerns the plugin's
native SQLite data. `source_plugin_version` and `target_plugin_version` describe
the code on each side.

`source_project_id` and `target_project_id` identify the project. `document_ids`,
`entry_ids` and `character_ids` contain old ID → new ID maps. `row_ids` contains
ID maps by host table name, including `translator_tasks`, `translator_comments`,
`translator_editor_history`, `translator_edit_history`, `task_poll_options`,
attachment tables and group tables. A revision or image version number is a
counter, not a row identity; `revision_ids` and `version_ids` may be empty. Map
only fields that really are references. Do not replace text in notes, paths or external IDs.

The host does not supply settings, installation scope, actor, database handles
or active invocation services. Never export credentials, private caches, transport
receipts, installation configuration or unselected raw state. The host does not
identify secrets by field names: trusted authors are responsible for the
explicitly selected callback content. Trusted Python is still not sandboxed;
network retrieval, file writes and side effects in these callbacks violate the
contract even when technically possible.

Reading/validating a package neither installs nor loads plugin code, and invokes
no `on_start`, actions or observers. Automatic preparation may use only an enabled,
already-loaded handler. A missing, disabled or unloaded plugin, or a newer data
version, remains an inactive host-owned envelope, preserved on re-export. Later
application requires an explicit operation after loading a compatible trusted
plugin and revalidating. A nonempty existing project scope without a handler
blocks full-package export with `portable_content_unhandled`; the host does not
pretend that nothing was omitted.

The host persists pure preparation results with the target code and native-data
versions. Publication into a new scope after commit is repeatable: it may create
a missing scope or confirm exactly the same state. Different existing state
produces `portable_extension_conflict` and is never overwritten. The export
snapshot holds a common write boundary for core and plugin state until content
is detached. Installation state remains outside the package.

## Migrations and lifecycle

```python
def setup(context):
    context.migrate_settings(lambda old, settings: {'new_name': settings.get('old_name', '')})
    context.migrate_data(lambda old, state: {'count': 0} | state)
    context.on_start(start_resources)
    context.on_shutdown(stop_resources)
```

1. Discovery validates manifests/paths without importing code.
2. First load imports code into its own namespace and runs setup. Registrations
   must exactly match the manifest. Failure runs cleanup, removes imports and
   does not publish partial context.
3. Migrations are pure `(old_version, object) -> object` functions taking any
   supported old version to the declared version. Increasing a version without
   a callback blocks the plugin. Every existing scope migrates in one transaction;
   a new project migrates from 0. Resulting settings are schema-validated and
   saved atomically with settings_version.
4. Data and configuration are **two independently versioned resources**, not a
   distributed transaction. The host commits data first, then configuration.
   Failure of the second write may leave data already upgraded; restart continues
   settings migration without repeating the completed data migration. Do not
   manually lower versions. Backup/downgrade must cover both resources and their matching code.
5. `on_start` runs lazily before the first admitted operation, only for an enabled
   plugin. `--load` alone does not run it. Invocation services are unavailable
   there. Startup failure cleans up resources and blocks that plugin.
6. Disabling rejects new operations, signals cancellation and waits until the
   last admitted operation before cleanup. The disable HTTP request may return
   earlier with warnings. Re-enabling waits for cleanup; its first callback
   retries on_start without reimport/setup. Initialize resources in on_start or lazily.

No migration declaration is needed while the version remains 0. CLI `--load`
uses a temporary directory and configuration, checking registrations and migrations
without writing to the private installation. Setup/cleanup is still trusted code
that can execute arbitrary instructions; there is no sandbox guarantee.

## Authoring and release

```text
uv sync --locked --group dev
uv run --locked python tools/check_plugins.py --root examples/plugins --load
uv run --locked python -m unittest discover -s tests -p "test_sdk_*.py" -q
uv run --locked python tools/check_architecture.py
```

`scriptneko.sdk.testing.exercise(context, request=..., settings=..., formats=...)`
runs a synthetic provider case and format roundtrips. Without a request argument,
it does not call the provider. It blocks Python socket connections during the
test but does not claim process isolation against malicious code. Test production
providers with mocked HTTP; shared registration/lifecycle tests also apply to them.

Registration tests need neither the application factory nor the private manager:

```python
from scriptneko.sdk import PluginContext, TranslationRequest
from scriptneko.sdk.testing import exercise
from plugin import setup  # your plugin.py beside the test script

context = PluginContext('my_provider')  # ID matching the manifest
setup(context)
results = exercise(context,
    request=TranslationRequest(system='', user='one::NEUTRAL_CONTEXT::Hello',
                               project_id='a'*32, file_key='dialogue.json', batch_id='author-test'),
    settings={'model': 'fake-model'})  # supply your provider settings
assert results[0].text.startswith('one::')
```

This registration context has no `host`: it does not check ACLs, invocation
services, lifecycle or manifest consistency. Add a mocked transport for network
providers. For a standalone offline example, run
`python examples/plugins/phrasebook/selftest.py`. Pass explicit test settings
to `exercise`; the harness reads neither secrets nor manifest defaults. Do not
disable service errors to make tests pass; check `host` callback integration
on a separate test instance.

Before publication, check valid/invalid inputs, rejected async callbacks, setup
rollback, start/stop/re-enable, data upgrades from every supported version, denied
access, conflict and retry, disabled state, project isolation, timeout with
uncertain cost, secret-free logs, UI cleanup/mobile/dark and a fresh locked
installation. Document network addresses, transmitted data, dependencies and
rollback. Do not upgrade dependencies in global Python. Align new libraries with
host dependencies and update pyproject/uv.lock in a separate tested distribution change.

## Author migration from API 1.0

Change the manifest to `api_version: 2`, `min_sdk: "2.0.0"` and the
`plugin-v2.schema.json` schema. Import only `scriptneko.sdk`. Replace
`request.project`, `context.project` and `host.invocation.project` with
`project_id`; in JS, replace `host.project`/`ScriptNeko.project` with `projectId`.
Obtain IDs from the project catalog or host context, never a folder name.
Python hooks use `project_id`; JS events use `projectId`. `TranslationRequest`
and `ActionContext` constructors accept `project_id` instead of `project`;
keyword arguments are recommended. SDK jobs also return `project_id` without
a folder. Document entries and hooks do not expose storage columns.

Update every consumer together. The host neither runs API 1 nor adapts its
payloads. Database migration V20 rewrites persisted queue requests and events
to IDs once; it does not change job state, attempts, results or delivery
acknowledgements. Provider code/manifest changes still block old snapshots with
`provider_changed`; migration does not approve another charge. Back up the
installation before upgrading; returning to V19 requires restore.

Send custom writes to `documents.apply`, state to `storage`, and resource
management to `on_start`/`on_shutdown`. HTTP API v1, Format API 1 and Local Device
API 2 are separate contracts; their numbers do not change with the plugin SDK.

Private `_callback`/`_invoke` methods are not public API. Remove those imports
from extensions and register callbacks through PluginContext methods. Validate
your plugin with `tools/check_plugins.py --root <plugin-directory> --load` on a
test instance; it executes trusted setup and cleanup without calling the provider.

`public_tunnel.tunnel_manager` was also removed. Administration tools use
POST `/api/v1/plugins/cloudflare_quick_tunnel/actions/start`, `status` or `stop`
with an administrator session, CSRF and JSON `{"payload": {}}`. The host selects
the port. Do not import the plugin module or its process manager into extension code.

Gemini/OpenAI/DeepSeek and Cloudflare import only the public SDK. All plugin
settings have one source: `PLUGINS[id].settings`; `legacy_key` is rejected.
A one-time [configuration migration](CONFIGURATION_SCHEMA.md) moves historical
fields. Discord remains disabled by default. Luna uses the
[Local Device API](LOCAL_DEVICE_SDK.md); native UI was extracted in E09.
See [NATIVE_CLIENT](NATIVE_CLIENT.md).


### Providers used by AI features

A plugin declares `capabilities: ["translation"]` in `plugin.json` and registers
a provider through public `PluginContext`. The host checks that declarations
and callbacks match. An active, correctly loaded provider automatically becomes
available in translation, AI teams, project chat and optional diagnostics.
Lists do not hard-code built-in model names. Team roles specify tasks and result
formats; provider/model selection remains configuration.

`TranslationRequest.project_id` always contains the catalog ID for project
operations. Only synthetic installation diagnostics may receive `None`; they
then have no access to project or document services. `surface` describes the
call site (`ai_team`, `ai_assistant`, `support_diagnostics`), not write permission.
Chat and diagnostics invoke providers in read-only scope. A provider snapshot
includes version, code, settings and model selection; disabling the plugin or
changing its code blocks execution. Saved parameters and model remain immutable,
while secrets come from current configuration. Details:
[project chat](AI_ASSISTANT.md), [diagnostics](SUPPORT_DIAGNOSTICS.md).


SDK 2.12 added public `SingleFileArchiveCodec`, BMP in `RasterImageCodec` and
the historical 4,096-source boundary; since SDK 2.21, `MAX_GAME_SOURCES = 8192`.
Folder import/export uses the same limits as resume and project transfer.
Detailed contracts: [Game Asset Plugins](GAME_ASSET_PLUGINS.md#loose-native-files-and-source-budgets-sdk-212).


SDK 2.13 adds `GamePackage`, `NativeFile`, `PackageCodec` and
`context.register_package_codec` registration. The codec receives explicit stream
maps; the host publishes every output atomically. Shared `JsonNode`,
`parse_json_spans`, `json_field` and `json_literal` support lossless JSON documents
while preserving native spans.
[File-group and JSON contract](GAME_ASSET_PLUGINS.md#multi-file-native-packages-packagecodec-api-2--sdk-216).

SDK 2.14 adds `GameAssetRule.excludes`: explicit exclusion patterns within
a rule. A match must satisfy `pattern` and none of `excludes`. Passthrough rules
remain fallbacks; two matching editable rules are still an error. Literal
passthrough entries shadowed by an editable rule are rejected during profile
registration. Recipe authors using exclusions declare `min_sdk: "2.14.0"`;
there is no dependency on array order and no separate engine API.

SDK 2.15 extends public `RasterImageCodec` and `decode_png_rgba` with explicit
support for noninterlaced RGB16/RGBA16 PNG. The editable view remains RGBA8 using
the most significant bytes; unchanged samples retain all 16 bits, and a changed
channel `v` is stored as `v * 257`. Export preserves PNG16; RGB16 may become RGBA16
when transparency editing requires it. Size and decompression budgets remain
bounded. Plugins relying on this feature declare `min_sdk: "2.15.0"`. This does
not imply support for grayscale16 or Adam7 PNG16.
[Detailed raster contract](GAME_ASSET_PLUGINS.md#native-png16-views-sdk-215).


## Immutable native-package languages (SDK 2.16)

`PackageCodec` has one API 2 contract: mandatory pure `validate_context` and
a required keyword-only `context` in `inspect`, `read_member` and `rebuild`.
Public `NativePackageContext(source_locale, target_locale)` is frozen, with no
default languages. Its strict serializers are `native_context_to_dict` and
`native_context_from_dict`. The snapshot binds a copy of the exact pair; it does
not read languages from ambient invocation, paths, the system or mutable profile
configuration. Package and package-profile manifests require `min_sdk: "2.16.0"`.
ArchiveCodec/ImageCodec/Format remain API 1; Unit retains six fields. Workspace 2
and portable project 4 carry the same context. There is no legacy API call or
language fallback. Details, signatures and harness:
[Game Asset SDK](GAME_ASSET_PLUGINS.md#multi-file-native-packages-packagecodec-api-2--sdk-216).

## Single-file native packages (SDK 2.26)

Use a `GamePackage` with one required physical file when its codec needs the
frozen native locale context. The package API stays at version 2. For recipes
and codecs that use this feature, declare `min_sdk: "2.26.0"`. The input map
contains the primary file and the rebuild output map has the same key. Archives
that do not require native context can use `GameSource`.
