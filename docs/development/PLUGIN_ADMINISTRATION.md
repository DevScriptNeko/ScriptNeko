# Plugin administration — H01

Installation from an HTTPS catalog or local ZIP, catalog format and trust
boundaries are described in [Plugin distribution](PLUGIN_DISTRIBUTION.md).

As of 01.10.2026. Settings, activation and default-provider selection use
`services/plugin_administration.py`. The `adapters/plugin_administration.py` adapter
connects the plugin registry with the `Config` store; `plugin_web.py` handles HTTP,
and `static/plugin-settings.js` owns form state. The service imports neither Flask,
the plugin registry nor the store implementation. Its port describes reading, resource
locking, command checking, preparation, publication and lifecycle completion.

`/api/v1/settings/plugins`, `/api/v1/settings/plugins/<pid>` and
`/api/v1/settings/translation-provider` are the current contract after H03.
Old `/plugins/api/*` addresses were removed without aliases. **The old write body is
unsupported**; tabs open during an update must load the new client code.
There are no aliases or fallbacks bypassing revision checks. Action
and provider-catalog contracts did not change in H01. See
[OpenAPI](../../schemas/frontend.openapi.json) and the [audit](API_MIGRATION_AUDIT.md).

## Reads and commands

GET settings returns the existing catalog and redacted settings. Each
plugin has a `revision`; default-provider selection has its own `default_revision`.
Revisions are opaque 64-character hex strings. Clients must neither calculate
nor interpret them. Secrets are not returned in `values`;
the field declaration contains only `configured`.

Settings POST accepts exactly three fields:

```json
{
  "revision": "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef",
  "operation_id": "0a72e63a-b637-4abf-a20d-b3f6ef39c4cd",
  "values": {"enabled": true, "settings": {"model": "wybrany-model"}}
}
```

Replace the example revision with the relevant GET settings row's value,
and the ID with a new UUID. A revision has 64 lowercase hex characters. Command ID: 16–128
ASCII characters from `[A-Za-z0-9_-]`. `values` contains `settings`, `enabled` or both; unknown fields are
rejected. Settings are a manifest-validated patch. Omitting a secret
preserves it; an empty secret removes the value according to the field type.
Default POST has the same envelope but uses `values: {"provider": "deepseek"}`
and `default_revision`. The provider must be available and enabled.

A 200 response contains `success: true`, a new `revision`, the same `operation_id`,
`replayed` and a `warnings` array. Changing another plugin's settings does not invalidate
this form's revision. Default-provider selection has a separate conflict scope.
Disabling a provider does not change the saved default preference; the catalog still
returns its configured ID. Without a saved preference, the registry chooses the first
available provider by priority. Calling a disabled provider is rejected.

A request requires a current administrator, session, CSRF and the same origin.
Write queries are rejected. The raw-body limit is 2 MiB, set
before the JSON parser; the normalized UTF-8 JSON command is limited to
1 MiB. JSON must have finite numbers and valid Unicode.

| Result | Meaning and action |
|---|---|
| 400 | Invalid fields or plugin validation; correct the form and assign a new ID |
| 401/403 | Session/role lost access; do not retry automatically |
| 404 | Plugin absent |
| 409 | Stale revision, ID reused for another command, or state changed after writing; retain the draft and explicitly reload the catalog |
| 413/415 | Request too large or incorrect content type |
| 503 / no valid acknowledgement | Outcome may be uncertain; repeat the identical command with the same ID and revision |

A conflict contains neither secret values nor full configuration. The current catalog
is available through a separate, reauthorized GET. The client must also handle
non-JSON responses, such as an HTTP-layer error.

## Authorization, locks and lifecycle

1. The service checks current identity and role through the credentials repository.
2. Under the plugin's lock it checks revision/receipt, validates the patch,
   loads the required plugin and invokes its validator. It holds neither a DB
   transaction nor the entire configuration/registry lock during this work.
3. It opens an identity unit of work with a SQLite write reservation, then rechecks
   account, session and role. Under registry and configuration locks,
   it repeats command checks and atomically publishes values with the receipt.
4. After releasing the DB, it reconciles the disabled plugin's lifecycle. Failed
   cleanup does not undo a committed disable; it returns a warning.

Order: **plugin → identity DB → registry → configuration**.
Do not add plugin callbacks inside the publication section. Registry/configuration
operations in this section use only current data,
without loading the plugin. A catalog read also checks access before and after
collecting settings because plugin migration can take longer.

Plugins remain trusted Python code. Their initialization, migrations and
validator-owned effects are outside this command's transaction and cannot be rolled back.
A validator should be side-effect free. A load-time migration
may change settings revision; form publication then returns 409 instead of
automatically overwriting migrated values. This does not change SDK 1.1.

## Engine and game-profile catalog

Each `GET /api/v1/settings/plugins` row contains `registrations`: five always-present
arrays, `formats`, `archive_codecs`, `package_codecs`, `image_codecs`,
`game_profiles`. These copy manifest declarations to organize settings.
They are neither the result of executing `setup` nor proof that a codec handles a particular
file. They change neither revisions, commands nor plugin activation rules.

A separate descriptive catalog is available through:

```text
GET /api/v1/settings/game-profiles?q=&plugin_id=&state=all&limit=12&offset=0
GET /api/v1/settings/game-profiles/<profile_id>
```

Each catalog row also returns `platform` and `distribution`, defaulting to
`unknown`. Platform (for example, PC/Windows) and release channel (Steam, GOG, Epic,
Microsoft Store, itch.io, boxed, standalone, other) are separate
labels. Search includes these fields and channel names. They come from explicit
index metadata, without inference from the user's library.
Profile details and the wizard attach them only for a matching ID and version.
They are neither part of the canonical recipe nor proof of game-file compatibility.

The list returns `{success, items, total, limit, offset}`. A row contains
`profile_id`, `plugin_id`, `plugin_name`, `plugin_version`, `enabled` and
`catalog_state`. Optional `name`, `version`, `engine`, `edition` come
from the declared `game_profile_catalog` file; generation is described in the
[SDK](PLUGIN_SDK.md). `indexed` means a valid descriptive index,
`unindexed` means no index, and `error` means a damaged index or known engine error.
An absent index does not remove the profile: its explicit ID remains its label.
Error messages are limited to safe descriptions, without file paths or
content. The catalog does not calculate import/export availability.

`q` is limited to 200 characters and searches identifier, game name, engine,
edition and plugin labels case-insensitively. `plugin_id` filters by
owner; `state` accepts `all`, `enabled`, `disabled`, `error`. Limit is
1–100 and offset 0–2147483647. Unknown/repeated parameters are rejected.
Sorting: indexed name or ID, case-insensitively, then
full ID. Loading engine context changes neither names nor ordering.

List reads use manifests, one activation snapshot and bounded
index files. They invoke neither `load`, `settings`, `operation`, migrations nor
codec validators, and do not read installed games. This endpoint serves settings;
the existing `/api/v1/game-assets/profiles` still serves full import profiles.
These are two projections of the same declarations and registrations, without a second
recipe store. The index contains neither sources, hashes, rules nor codec configuration.

Only an explicit detail GET may initialize the selected engine and codecs referenced
by its profile. It returns `{success, item}`, with `item` in canonical import-profile
format and calculated `availability`. An absent declaration yields 404; a disabled
owner yields 409 before code runs. Disabling during a read also
blocks result publication. Every read checks current administrator credentials
before and after work. Details accept no query.

A profile has no independent switch: it is available through its enabled owner
plugin. Do not persist a second activation or replace import validation
with index data. `tests/test_plugin_profile_catalog.py` checks the catalog,
pagination, queries, error redaction, authorization after callbacks, selective
detail loading and no plugin execution while listing.

## Durable acknowledgement and its boundaries

`PLUGIN_ADMIN_STATE` in configuration stores the **latest receipt per resource**
(plugin ID or internal `@default`) and a random revision nonce. A receipt
contains actor, operation ID, command HMAC and resulting revision. It stores
neither another patch copy nor secrets. A plugin revision includes its manifest,
raw PLUGINS configuration and nonce. There is no `legacy_key` read.
Installation migration and receipts predating the contract change:
[CONFIGURATION_SCHEMA](CONFIGURATION_SCHEMA.md).
The default revision includes the saved preference and its separate nonce.
Revisions and fingerprints use HMAC-SHA256 with the installation key.

Values and receipt enter **one atomic Config write**. Changes
to other plugins and other services' state are not replaced by an older snapshot.
A write failure neither changes in-memory values nor triggers cleanup.
Repeating the latest command by the same actor, with an identical body
and unchanged state, returns its receipt without another validation/write.
After a later change, the old command conflicts even if the values
were subsequently restored—the nonce distinguishes these states.

This is a bounded registry, not a full history of all IDs. Clients must create
new IDs for new intents. Restart retains the receipt. Configuration restoration,
manifest or installation-key changes, or writes outside the service may invalidate
revision and replay. We do not provide exactly-once execution for arbitrary
external plugin effects.

Cleanup is reconciled after replay too. The manager does not repeat a successful
shutdown but may retry a failed one; `warnings` can therefore
change. The receipt acknowledges configuration publication, not an immutable response
from every callback. State after a process crash is reconstructed from saved activation.
A damaged receipt produces 503, not automatic protection reset. The catalog
rejects reads if it detects a resource's damaged command state.

There is no DB migration or new dependency. The journal is created on the first
write and belongs to the configuration included in installation backups.

## Forms and tests

Global settings separate plugins into Utilities, Engines and codecs, and
Game profiles. Capabilities determine classification, not an identifier list.
Translation, image-analysis and image-editing providers remain in the
Translation tab; a hybrid plugin has one shared form and command state.
Lists have search, a state filter and 12-item pages. Profiles can additionally
be filtered by engine. Their configuration opens the owner plugin.

A form is created only when configuration opens. Changing category, page
or filter does not delete its draft or uncertain command. Profile reads are canceled
after a query change; read generation prevents publication of a late
result. Search waits 250 ms after the last text change.

`pnpm test:plugins:catalog` starts a separate fixture server with 300 inert
engines and 600 additional profiles. It checks no engine-code initialization
while browsing lists, pagination, draft/secret retention,
identical command retry after a lost ACK and canceled reads.
It also covers light/dark appearance on a laptop and 320/390 px phones.
It imports no real games and uses no production configuration.

The client retains an uncertain command only in tab memory—never API
keys in localStorage/sessionStorage. Explicit “Retry save” sends the frozen
command, including after a lost ACK. Fields remain locked meanwhile. A conflict
preserves the draft; reading current settings requires deliberate replacement
of drafts. A failed read retains the existing command. A write cannot start
during a read. Saving one plugin does not clear other drafts.
Refreshing the whole page removes tab state; it does not undo a server write.

- `tests/test_plugin_administration.py`: real local/team, access revoked
  during a validator, conflicts, receipt reads after reopening the store,
  failed publication, lifecycle, limits and no replay of an older operation.
- `tests/test_frontend_http.py`: commands and real responses against OpenAPI.
- `tests/test_plugin_settings_client.cjs`: immutable retry, missing receipt,
  conflicts and double submit.
- `tests/test_plugin_settings_ui.cjs`: lost ACK, two forms,
  conflict and explicit reload, default selection and a failed read during retry.
- Existing plugin tests also check cleanup, concurrent writes
  to different plugins, migration failure and Cloudflare/SDK-author integrations.

Exact results are in [PROGRESS](../implementation/PROGRESS.md). H02 implemented
equivalent appearance writes; [H03](HOST_API_V1.md) removed old addresses and migrated
consumers. H04 remains the shared regression gate.
