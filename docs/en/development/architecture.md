# Architecture and data

[Manual index](../README.md) · [Source map](../reference/source-map.md)

## Boundaries

```text
Browser / HTTP / Socket.IO / local desktop / MCP
                     |
              application services
                     |
        domain rules + explicit work/ports
                     |
     SQLite repositories / files / provider adapters
```

`app.py` is a source entry point. `src/scriptneko/bootstrap/` composes an
installation-scoped runtime, data paths, locks, workers and server lifecycle.
The CLI resolves the data directory in `bootstrap/settings.py`.
`bootstrap/factory.py` creates the Flask app, registers routes and connects
services to adapters. `bootstrap/server.py` serves the app through Waitress,
with Socket.IO limited to HTTP polling. Importing a business service must
leave the runtime stopped.

Services own authorization and business decisions. HTTP/browser/native/MCP
adapters translate their contracts; they must not implement competing writers.
Repositories own SQL and use the caller's transaction. Trusted plugins extend
documented SDK capabilities rather than importing host internals.

## Data and concurrency

SQLite stores project identities, dialogue, revisions, roles, history, tasks,
media metadata/bytes and durable work state. Source files, generated exports,
configuration and recovery journals use installation-owned locations where
their contracts require them. The normal data directory is separate from the application files.

Use `python app.py --print-data-dir` in the configured environment to check
the selected root without initializing it. An explicit `--data-dir` overrides
`SCRIPTNEKO_DATA_DIR`, which overrides the OS default. The root contains
`translator.db`, `projects/`, `game_templates/`, installed `plugins/` and
separate `plugin_data/`. Keep data outside the served `static/`, `templates/`,
`appearance/` and bundled `plugins/` directories.

- Project/document/entry IDs are canonical; a display folder is not identity.
- Writes recheck active credentials, project/module/action permissions and
  resource versions at the relevant service boundary.
- Conditional revisions protect against stale edits. For operations with
  durable receipts, retry the same command with the original operation ID.
  A receipt cannot guarantee that an external provider did not bill a call.
  Arbitrary plugin actions have no automatic rollback or replay.
- Events normally publish after commit. Realtime signals invalidate projections;
  clients read canonical state rather than trusting an event as the database.
- Migrations are ordered and explicit. Do not edit old migrations to change an
  existing installation or put compatibility guesses in normal reads.

One installation has one application process/data-directory lock. In-process
workers and long-polling transport are designed for the current small-team
deployment, not an untested multi-node shared-SQLite cluster.

## Trace a dialogue edit

Start with `static/entry-edit-client.js` and the [entry edit contract](../../../schemas/entry-edits.openapi.json).
The HTTP adapter in `src/scriptneko/adapters/http/entry_edits.py` passes the
command to `services/edits.py` in the same package. The service checks access,
the lock and the revision. The SQLite implementation lives in
`adapters/persistence/edits.py`. A plugin's `documents.apply` reaches the same
service through `adapters/plugin_host.py`.

## Trace a game import

Start with the two selectors in the [project wizard](../getting-started/first-project.md). They have different information about the user's machine.

| Step | Browser folder | Installed game library |
| --- | --- | --- |
| Identify a candidate | `static/game-assets.js` checks selected file paths and fingerprints | `static/game-library.js` uses the host's discovery and detection operations |
| Confirm eligibility | `adapters/folder_discovery.py` resolves the bundled index and source descriptors | `adapters/game_library.py` verifies the host-side selection |
| Request activation | `adapters/http/game_assets.py` receives the pinned profile ID and version | `adapters/http/game_library.py` receives an opaque selection ID |
| Transfer originals | The client submits the upload manifest, file parts and seal request | The host copies verified inputs from the selected local installation |

After selection, follow the [native operation contract](../reference/api.md#recognize-a-game-and-start-an-import). Progress and cancellation belong to the same operation. Losing its progress stream can leave the worker running. Keep the operation ID, reconcile its status and observe the terminal receipt before offering another start.

## Trace an AI decision

Consider a file job translating `Hello`. Compare the same entry in the batch record, the saved project and a freshly opened editor.

| Stage | No intervening edit | A teammate saved `Witaj` while the request ran |
| --- | --- | --- |
| Dispatch | Record the original input and target revision. | The job started with the same input. |
| Provider returns `Cześć` | Inspect the recorded response. | The response still belongs to this attempt. |
| Apply | Validate the result against the current entry, then save. | A changed target must be preserved. Inspect the item outcome before retrying. |
| Reopen the entry | Expect `Cześć` after a successful save. | Expect `Witaj`. Review both suggestions before a deliberate edit. |

Begin with the user's intended action. A [file job](../features/translation.md) has a queue, batches and attempts. A [team run](../features/ai-teams.md) has a frozen selection, ordered roles and per-item outcomes. A [private assistant turn](../features/ai-assistant.md) can return a suggestion that the person must choose to apply. A [Madman plan](../features/madman.md) coordinates other work and accounts for its own limits.

Follow the corresponding [HTTP contract](../reference/api.md#trace-a-translation-run) to the owning service. Keep the permission check, model dispatch, recorded provider response and saved project change separate in tests. A response can arrive even when a concurrent edit prevents applying the result.

## Frontend and themes

Common JavaScript controllers live in `static/`; Jinja bootstrap fragments in
`templates/runtime/` supply runtime values. `appearance/<id>/` owns HTML, CSS,
decorations and its manifest. Theme DOM contracts preserve controller mount
points. A theme should not copy the backend or fork common controllers.

Web themes use Appearance API 4 / DOM contract 2. Native overlay styling has
a separate constrained contract. Interface language comes from locale resources;
project source/target languages are independent settings.

## External boundaries

Provider calls are optional and use plugin capabilities. Native game codecs
operate locally on host-owned bytes/streams; AI operations can send explicitly
selected context/images to a provider. MCP is authenticated external access,
not an inference engine. Keep these consent/data flows distinct.

Related guides: [API and schemas](../reference/api.md),
[plugin SDK](plugin-sdk.md), [settings](../administration/settings.md) and
[Luna and overlays](../features/luna-and-overlay.md).
