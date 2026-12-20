# Installation configuration — schema 3

The current `config.json` contains `CONFIG_SCHEMA_VERSION: 3`.
K01 introduced version 1; K03 introduced version 2 for project-ID device credentials.
This installation-configuration version is independent of SQLite, plugin API
and each plugin's `settings_version`. Implementation:
[conversion](../../src/scriptneko/bootstrap/configuration.py) and
[atomic Config store](../../config.py).

## Current model

Plugin values exist only in `PLUGINS[id].settings`. An absent field uses its
manifest default; an explicitly empty secret stays empty. `enabled` is not
derived from secret presence. API 2 manifests disallow `legacy_key`; runtime
does not read provider keys from configuration root. `secret_list` is a string
list, not separator-delimited text. Forms convert entered lines before sending commands.

Higher, negative or noninteger versions block opening without writing. Schema 3
rejects old fields, including through `Config.update`, and attempts to downgrade
to 0, 1 or 2. Manually reintroducing obsolete fields does not rerun migration.
Unknown settings owned by other modules are retained; plugin manifests validate
their own types on read and in snapshots.

## One-time migration from unversioned configuration

Missing version or explicit0 is migration input. Historical mapping is closed
inside the migration module, independent of manifests/plugin-code availability:

| Old field | Destination in PLUGINS |
|---|---|
| DEEPSEEK_API_KEY | deepseek.settings.api_key |
| ENABLE_KEY_ROTATION | deepseek.settings.rotate_keys |
| GEMINI_API_KEY | gemini.settings.api_key |
| OPENAI_API_KEY | openai.settings.api_key |
| DISCORD_WEBHOOK_URL | discord.settings.webhook_url |
| CLOUDFLARE_SITE_KEY | cloudflare_turnstile.settings.site_key |
| CLOUDFLARE_SECRET_KEY | cloudflare_turnstile.settings.secret_key |

An existing destination wins, including `""`,`[]`,`false`. Historical DeepSeek
text lists split into trimmed nonempty lines, including text already under
`PLUGINS.deepseek.settings`. Existing lists retain contents. Invalid types and
unknown-plugin schemas are not guessed; invalid values stop migration. A root
legacy-key `null` meant absent and does not create a setting.

Converted old fields are removed, as are `ADMIN_USERNAME`/`ADMIN_PASSWORD`, which
no longer create accounts. SQLite accounts/passwords remain unchanged. Other
modules' settings, preferences, disabled plugins and receipts are not deleted.
The explicitly retired folder-bound device generations are removed as described
below. Valid SECRET_KEY is retained; empty/known historical
session secrets are replaced with randomness as before.

## Version 3 — separate technical and project instructions

Upgrade from versions 0, 1 or 2 moves the literal historical `system_message`
into `default_project_prompt` when that destination is absent, removes the old
field, and fills an absent `technical_prompt` with the host default. Existing
explicit destination values remain. This does not rewrite persisted provider
requests or project custom prompts. Current validation rejects a reintroduced
`system_message`; it does not run the migration again.

## Publication, failure and recovery

Factory/first-administrator tooling owns the installation lock before creating
Config. Conversion works on an in-memory copy without importing/running plugins.
Only after validating the whole result does it write one temporary file,
flush/fsync and `os.replace`. Values, version and old-field removal publish
together. Failure is not acknowledged as success; services/account are not
created and original remains. After process interruption, the next start sees
the complete old or new file. Valid configuration is not rewritten on restart.

Direct Config consumers own installation exclusivity; never create a second
writer beside an active server. One process uses one Config instance/RLock.
Duplicate JSON keys and NaN/Infinity are rejected. Diagnostics omit values.

Rollback backup must include previous code/data following [backup/restore](../OPERATIONS.md).
No second active secret copy remains in old fields. K01 tests did not migrate
the private installation; deployment remained subject to R04.

## Plugin settings versions, forms and queue

`settings_version` and `context.migrate_settings` remain the plugin's own
evolution mechanism. First load persists the new version/values; first live read
does not repeat completed migration. Older snapshots may need a pure projection
through that callback; input is copied and output does not overwrite current
configuration. Callback must be deterministic, without network, writes or side effects.

Plugin-administration revision binds current manifest, record and nonce, without
compatibility fields. Earlier receipts remain, but their old revisions do not
authorize automatic write retry. Form conflicts require reload; operation_id is
not silently changed. New receipts survive restart/lost ACK.

Changing provider code/manifest changes queue implementation hash. Existing
verification blocks work prepared for another implementation; it neither rewrites
snapshots/cost history nor automatically retries paid work. [Controls and explicit resume](JOBS.md).

Tests: test_configuration_upgrade, test_security_bootstrap, test_plugins,
test_plugin_contract, test_sdk_state, test_cloudflare_plugins, test_provider_plugins,
test_plugin_administration, test_global_settings and test_plugin_settings_ui.cjs.

## K03 — device-credential generations

Upgrade0/1→2 removes LOCAL_DEVICE_GENERATIONS for folder-based tokens. Tokenv2
uses a separate signing salt and binds project_id; devices must be paired again.
Installation secret/plugin settings remain. Current project-ID generations are not
cleared on restart. Version update/old-generation removal share one atomic write.
[Client details](LOCAL_DEVICE_SDK.md).
