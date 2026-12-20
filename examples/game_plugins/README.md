# Independent engine-plugin and profile-package starter

This is a working example for the **invented** `SNDEMO1` format, not game support.
Do not copy its parser into a real engine without documenting that format.
Two separate directories demonstrate codec code and a nonexecutable JSON profile package.
The host does not discover `examples/` as installed plugins.

Run from the ScriptNeko directory:

```powershell
.venv/Scripts/python.exe tools/check_plugins.py --root examples/game_plugins --load
.venv/Scripts/python.exe -m unittest discover -s tests -p test_new_plugin_starter.py -v
```

Check SDK version in `scriptneko.sdk.SDK_VERSION`; this example requires 2.20.0.
The data package has no `plugin.py`, services, actions, Python dependencies or settings.
The host checks pinned codecs before reading the game. A missing,
disabled or incompatible engine is rejected without automatically
downloading or running another package.

After copying the example, assign your own IDs, versions and code license.
First document format-fact provenance and protection analysis. Replace the parser,
add engine-required streaming codecs and separate game variants.
Pin verified-edition fingerprints in the profile. Omit `vndb_id`
if unconfirmed; it is optional `v` plus a positive number without leading zeros.

Example tests cover the public harness, empty/shorter/longer/Unicode text,
alpha images, unchanged export, invalid input, configuration/snapshot
immutability and rejection without the engine. Real-codec tests must additionally
cover limits, cancellation, large streams, commands, metadata, offsets,
unknown records and unsupported variants. The harness blocks Python sockets during
tests; it is not a sandbox for untrusted code.

Separately check complete local import/export and delta size after a small edit.
Patching is a shared host feature—the plugin does not install files into the game itself.
Record actual game behavior, fonts and branching tests separately;
a writer or byte-exact no-op alone is not such evidence. Do not include assets,
keys or others' samples without a basis. Generate published fixtures yourself.

Standard and publication gates:
[NEW_GAME_PLUGIN_STANDARD](../../docs/development/NEW_GAME_PLUGIN_STANDARD.md),
[GAME_ASSET_PLUGINS](../../docs/development/GAME_ASSET_PLUGINS.md),
[LEGAL_AND_SOURCES](../../docs/development/game-plugin-rewrite/LEGAL_AND_SOURCES.md).

This example's code/generated samples: MIT (LICENSE in both packages).
