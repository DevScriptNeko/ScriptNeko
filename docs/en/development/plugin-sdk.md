# Write a ScriptNeko plugin

[Manual index](../README.md) · [SDK reference](sdk-reference.md)

The public plugin contract is **API 2**, currently **SDK 2.27.0**. Pin the minimum
SDK your actual capabilities require. Manifests require `api_version: 2`.

## Choose a starting point

| What you want to build | Start here |
| --- | --- |
| A translation provider or document format | [Your first plugin](plugin-tutorial.md): a complete offline example, synthetic import/edit/export and installable ZIP |
| An editor panel or wizard integration | [Browser panels](browser-sdk.md): registration, actions, lifecycle, durable writes and documented slots |
| An engine codec and game edition profile | [Your first game plugin](game-plugin-tutorial.md): invented archive, parser variant, recipe, rebuild and packaging |
| A real game integration | [Game plugin design](game-plugins.md): responsibilities, format evidence and support boundaries |
| Exact Python types and service contracts | [SDK reference](sdk-reference.md): exported symbols, signatures, result shapes and errors |

There is no separate SDK installer to obtain. Extract `ScriptNeko-source.zip`
from `system/app/` or use the source checkout, and create its locked development
environment. The tutorials use separate test data; they do not require your
normal database, game assets or paid credentials.

Choose only the exercise that matches your extension. Each tutorial uses its own files and installation instructions. Copying an example into the application's bundled plugin directory makes it visible to every data directory using that checkout. A separate writable data directory isolates normally installed plugins.

## Find a bundled plugin

The application groups bundled packages under `plugins/` by function.

| Directory | Contents |
| --- | --- |
| `ai/<id>/` | AI providers such as OpenAI, Gemini and DeepSeek |
| `engines/<id>/` | Engine codecs and native game formats |
| `games/<game>/<part>/` | [Data-only game profiles](game-plugins.md#organize-bundled-profiles-by-game) |
| `integrations/<id>/` | VNDB, Discord and Cloudflare services |
| `resources/<id>/` | Resource and image codecs |
| `tools/<id>/` | Utilities such as the tag validation example |

Use the ID from `plugin.json` in settings, dependencies and API requests.
The application tree also accepts a flat `plugins/<id>/` package. The
[loader](../../../src/scriptneko/plugin_layout.py) checks category names and
directory depth. In a game group, only a data-only `profile_*` package may
use a part name different from its ID.

A ZIP must contain one `plugin.json`, either at the root or inside one shared
top-level directory. The game packaging tool uses `<id>/` as that directory.
The installer writes to `<data-directory>/plugins/<id>/` and rejects IDs
already present in either collection. The host keeps persistent plugin
state separately under `<data-directory>/plugin_data/<id>/`.

## Build against the public contract

1. Validate your manifest against the
   [plugin schema](../../../schemas/plugin-v2.schema.json).
2. Use `examples/plugins/workbench/` for a normal extension, or
   `examples/game_plugins/` for independent codecs/data profiles. These complete
   examples are included in the application source archive.
3. Declare identity, version, dependencies, capabilities, setting schema and
   localized labels in `plugin.json`.
4. Register implementations through the documented `setup()` context. Import
   public symbols from `scriptneko.sdk`; do not reach into Flask, repositories,
   another plugin's private implementation or a global application object.
5. Add synthetic tests and package documentation, provenance and license notices.

## Capability contracts

| Extension | Contract responsibility |
| --- | --- |
| Translation provider | Structured translation, bounded output, usage and cancellation/timeout behavior |
| Image input/edit provider | Declared supported models and bounded verified image envelopes |
| Format | Parse, preview, validate and preserve its native structure on export |
| Engine codecs | Validate and rebuild a known archive/script/image variant |
| Game profile | Pin codecs/configuration and declare an exact edition's sources |
| Enrichment | Preview external metadata and apply selected validated data |
| UI/hook | Use documented host slots/services and preserve host permissions/lifecycle |

Provider credentials stay in private settings. Public model/capability plans
must not expose keys or include arbitrary URLs/paths supplied by the model.
Plugins must correctly report uncertain network outcomes rather than pretend
that cancellation refunded a dispatched call.

### From manifest to a working action

For a project button like **Show project documents**, declare the UI assets and action in the manifest, give the action project access and request `documents.read`. Register the same action ID in Python. Let the browser call it through `host.action` and display the result as text. A declared service makes the host method available within an authorized invocation. It does not grant access to an arbitrary project.

For a write, add the appropriate write service and test the command separately with an account that lacks edit access. Confirm that a rejected write leaves the project unchanged. [Service contracts](sdk-reference.md#service-authorization-and-result-shapes) describe the checks for each service. The [browser guide](browser-sdk.md#durable-writes-and-command-journals) shows how to retain a command after a lost response.

## Packaging and activation

Use the flat plugin layout in the [installation tutorial](plugin-tutorial.md)
and validate the package before release. Game packages have a separate
[packaging helper and required files](game-plugin-tutorial.md).
The catalogue/ZIP installer installs disabled and will not overwrite an existing
identity. Data-only profile packages cannot execute setup code. Dependencies
are not automatically downloaded just because a profile names them.

Plugins are trusted executable code, not sandboxed apps. Local byte limits and
validated manifests protect data contracts; they do not contain malicious Python.

## Check locally

```sh
uv run --locked python tools/check_plugins.py --load
uv run --locked python tools/check_architecture.py
```

The first command checks the source tree's `plugins/` collection with
temporary storage. To check a separate installation's packages, pass its
`plugins/` directory as `--root`. Use the example roots to check the starters.

```sh
uv run --locked python tools/check_plugins.py --root examples/plugins --load
uv run --locked python tools/check_plugins.py --root examples/game_plugins --load
```

`--load` executes trusted setup/cleanup. Use it only for code you have reviewed.
The tutorials include the example-specific selftests and acceptance commands.

Run your focused unit/integration tests and a clean-host round trip. UI plugins
also need keyboard, narrow-layout and both-theme verification. Do not use paid
credentials, original game assets or the developer's database as public fixtures.

## Which API version applies?

| Interface | Supported contract | Purpose |
| --- | --- | --- |
| Plugin manifest | API 2 | Python/JavaScript extensions |
| Public host SDK | 2.27.0 | Available plugin types and services |
| HTTP | `/api/v1` | Application endpoints, independently versioned |
| Format adapters | API 1 | Parse and render document formats |
| Game asset codecs | API 1 | Archives, scripts and image variants |
| Native package codecs | API 2 | Bounded file groups with explicit locale context, including one-file packages on SDK 2.26.0+ |
| Web appearance | API 4 / DOM contract 2 | Page and controller mounts |
| Native overlay CSS | API 1 | Windows overlay styling |

These version numbers belong to separate interfaces. A Format API 1 parser is
valid inside an API 2 plugin; its manifest still declares `api_version: 2`.

## Minimal translation provider

This is the **manifest** (`plugin.json`). The entry point `plugin.py` must also define `setup(context)`. See the [complete Phrasebook registration](plugin-tutorial.md#understand-the-files-and-registration) to connect those files and test one phrase without credentials.

```json
{
  "id": "my_provider",
  "name": "My provider",
  "version": "1.0.0",
  "api_version": 2,
  "min_sdk": "2.6.0",
  "entrypoint": "plugin.py",
  "enabled_by_default": false,
  "capabilities": ["translation"],
  "settings": {
    "api_key": {"type": "secret", "label": "API key", "default": ""}
  }
}
```

Implement `setup(context)` and register a synchronous provider callback.
It receives an immutable `TranslationRequest` and this plugin's settings, and
returns `TranslationResponse(text=..., tokens=...)`. Respect `system`, `user`,
`timeout`, the project language pair and any `max_output_tokens` cap. Register
`output_token_limit=True` only if the transport actually enforces the host cap.
Do not add hidden retries or silently switch providers.

The host selects the response protocol: file translation uses complete
`id::translation` rows; AI chat and review roles use their structured contracts.
A provider forwards that contract rather than rewriting every request into
translation rows. Known usage settles the host's reservation; missing usage
must not be represented as a free call.

## Public services and lifecycle

Declare the services your extension needs and use the invocation-scoped `host`.
Document reads and writes use canonical IDs. Writes require the current expected
revision and a durable operation ID; the host rechecks project permissions and
locks. Storage is namespaced by plugin, with separate project and installation
scopes. Enrichment prepares a reviewed proposal and applies it through the
canonical project owner, rather than editing forms or private tables.

Registration happens through `setup`. Resource initialization belongs in
`on_start` or a lazy callback, with idempotent `on_shutdown` cleanup. Disabling
rejects new calls; admitted calls can finish before cleanup. Settings and data
have explicit versioned upgrade callbacks. Keep them pure and preserve a matched
backup when changing stored structures.

Browser extensions use `ScriptNeko.register`, declared slots, literal text
rendering and disposal callbacks. They must not replace host globals or use
private DOM state as a second project model. See the
[browser guide](browser-sdk.md) and [full SDK reference](sdk-reference.md).
Complete executable examples are also supplied under `examples/plugins/` and
`examples/game_plugins/` in `ScriptNeko-source.zip`.

## Choose the minimum SDK for native profiles

Check the [profile validator](../../../src/scriptneko/game_assets/profile_bundle.py)
for each pinned dialogue codec and version. The formats in its
`reconstructed_formats` set require at least `min_sdk: "2.25.1"`. Use the
highest minimum across all the features in your manifest and profiles.

SDK 2.26.0 allows a one-file game package when its codec needs the native locale context. Declare `min_sdk: "2.26.0"` in that profile and its codec provider.

Declare `min_sdk: "2.26.1"` for profiles using `vn_unity_wee_xml:hd-native-display-text`. The host uses this version to verify that native XML changes are limited to editable text.

Declare `min_sdk: "2.27.0"` when using the [native codec helpers](sdk-reference.md#native-codec-helpers)
added in that version. Existing profiles keep their original minimum.

Native replacement verification remains format-specific. The host reconstructs
selected changes from the original document and rejects unrelated byte changes.
The pinned compiled display-text adapter may additionally verify an explicit
fill of an empty native translation with its unchanged lookup text. Its
`validate_native_replacement(candidate, canonical, config)` callback runs in a
read-only invocation and must reconstruct the candidate exactly from permitted
fills, or raise an error. A successful callback returns `None`. This does not
permit arbitrary RPYC program, lookup, language, trailer or metadata changes.
SQLite adapters use the same read-only forwarding boundary for logical layout
verification; exports still publish the host's canonical SQLite bytes.
