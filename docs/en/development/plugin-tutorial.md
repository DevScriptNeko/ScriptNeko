# Your first plugin: an offline provider and format

[Plugin author guide](plugin-sdk.md) · [SDK reference](sdk-reference.md) · [Game plugins](game-plugins.md)

This tutorial takes the complete Phrasebook example from source files to an
installed plugin, a translated document and an installable ZIP. It uses only
Python's standard library and the public `scriptneko.sdk`. It needs no provider
account, API key or network calls during translation or testing.

Phrasebook deliberately translates only **Hello → Cześć** and **Goodbye → Do
widzenia**, from English (`en`) to Polish (`pl`). Other input is an explicit
error. It demonstrates a working contract; replace its finite dictionary and
tests when building your own provider.

## Prepare a separate development installation

The offline application includes the complete source archive at
`system/app/ScriptNeko-source.zip`. Extract it to a new development directory
and open a terminal there. A source checkout already has the same files.
Use the source project's environment. The public `scriptneko.sdk` module is
included in the ScriptNeko application package and becomes importable in that
configured environment.

The source project requires **64-bit Python 3.14.8 or later within 3.14** and
`uv`. Prepare its locked development environment:

```powershell
uv sync --locked --group dev
uv run --locked python -c "from scriptneko.sdk import SDK_VERSION; print(SDK_VERSION)"
```

The current SDK reports `2.27.0`. Phrasebook needs only `min_sdk: "2.0.0"`.
Environment preparation may download locked dependencies. The example itself
is offline. Node is unnecessary for this Python-only tutorial; browser plugins
also need the JavaScript and type checks in the [browser guide](browser-sdk.md).

The commands below use PowerShell and paths relative to the extracted source
root. Use a new `.artifacts/plugin-authoring` directory for this run. Its test
data directory is separate from your normal projects, accounts and settings.

```powershell
New-Item -ItemType Directory -Path .artifacts/plugin-authoring/data/plugins -Force
Copy-Item -Recurse examples/plugins/phrasebook .artifacts/plugin-authoring/data/plugins/phrasebook
Copy-Item LICENSE .artifacts/plugin-authoring/data/plugins/phrasebook/LICENSE
```

This copies the example without modifying the bundled plugin collection. The
unchanged first-party example inherits the source tree's GPL-3.0-only license;
the copied `LICENSE` supplies its terms. Preserve applicable notices and review
[licensing](../reference/licenses.md) before distributing your own package.

### What counts as a working example?

Use the same file and language pair throughout. These checkpoints isolate setup, import, provider and export problems.

| Checkpoint | Expected result | If it fails |
| --- | --- | --- |
| Local selftest | Three tests pass with no external model | Check the copied example and the active Python environment. |
| Plugin catalog | **Phrasebook — offline author example** appears, then can be enabled | Confirm the test server's data directory and that the plugin folder contains its own `plugin.json`. |
| Recipe | **Phrasebook messages** appears in **File formats** | Verify the provider is enabled, the recipe was registered and its format ID matches the manifest. |
| Imported sample | Key `greeting`, source `Hello`, speaker `A` | Check the filename extension, recipe and JSON structure. |
| File job | The saved result is `Cześć` | Check English to Polish, the exact source string and the selected project provider. |
| Manual edit and export | `Witaj` replaces only the target. An intentionally empty target stays empty. | Compare the exported JSON with the original and inspect the adapter's render logic. |

## Understand the files and registration

Your copied plugin has this layout:

```text
.artifacts/plugin-authoring/data/plugins/
  phrasebook/
    plugin.json
    plugin.py
    recipe.json
    selftest.py
    README.md
    LICENSE
```

`plugin.json` identifies the extension and declares its provider and format:

```json
{
  "id": "phrasebook",
  "name": "Phrasebook — offline author example",
  "version": "1.0.0",
  "api_version": 2,
  "min_sdk": "2.0.0",
  "entrypoint": "plugin.py",
  "enabled_by_default": false,
  "capabilities": ["translation", "formats"],
  "formats": ["phrasebook:messages"],
  "settings": {}
}
```

The host imports the declared entrypoint and calls its synchronous
`setup(context)`. The example registers both implementations there:

```python
def setup(context):
    context.register_provider(generate)
    context.register_format(Messages())
```

`generate(request, settings)` checks the language pair, reads complete
`id::context::source` rows from `request.user`, and returns a
`TranslationResponse` containing `id::translation` rows. Unknown phrases and
languages raise `PluginError`. This row-only example is intentionally limited;
a general provider must forward each host-selected response protocol, including
the structured contracts used by AI features.

`Messages.parse(raw, config)` returns a `Document` with stable message keys and
`Unit` objects. `Messages.render(document, translations, config)` returns bytes
and preserves source text, unknown metadata and intentionally empty targets.
It reads a fresh copy of the snapshot on each render. The adapter declares
`api_version = 1`: that is the current **format-adapter** contract, independent
of the plugin manifest's **API 2**.

`recipe.json` binds `.phrasebook` files to the registered format:

```json
{
  "schema_version": 2,
  "name": "Phrasebook messages",
  "file_extension": ".phrasebook",
  "template_type": "phrasebook:messages",
  "config": {}
}
```

The recipe name is a user-visible selection. Its `template_type` is the exact
registered format ID; neither is a filesystem path. `selftest.py` is an author
test and is never used as the plugin entrypoint.

## Check the copied plugin before starting a server

```powershell
uv run --locked python .artifacts/plugin-authoring/data/plugins/phrasebook/selftest.py -v
uv run --locked python tools/check_plugins.py --root .artifacts/plugin-authoring/data/plugins --load
uv run --locked python tools/check_architecture.py
```

The selftest should pass three tests. It uses public `PluginContext` and
`scriptneko.sdk.testing.exercise` to check provider output, metadata, empty
targets, repeat rendering and invalid input. The validator should report
`1 manifests accepted; 0 errors`. `--root` points to the **collection of plugin
directories**, not to `phrasebook` itself. `--load` also executes this trusted
plugin's setup and cleanup; it does not call a translation provider.

The architecture check scans the original `examples/plugins/` tree and
bundled plugins for dependency violations. It skips your copy under
`.artifacts/`, so run the copied selftest and validator as shown above. Keep your own extension imports limited to
the public SDK and your own helpers. The test harness checks contracts and
blocks Python socket connections during its calls; it is not an execution
sandbox or a replacement for host integration tests.

## Start the test host and enable Phrasebook

```powershell
uv run --locked python app.py --data-dir .artifacts/plugin-authoring/data --profile local --host 127.0.0.1 --port 20135 --no-browser
```

Keep that terminal running. Open the first-setup URL printed there and create
the test installation's administrator account. Continue at
`http://127.0.0.1:20135/` in that account.

Open **Global settings → Translation → AI providers**, find **Phrasebook —
offline author example**, select **Enabled** and click **Save plugin**. It also appears under **Plugins
→ Engines and codecs** because it registers a format. It needs no credentials.
If you copy or change plugin code after startup, stop the host with Ctrl+C and
start it again with the same command before testing the change.

Python plugins execute with the host process's privileges. Use your own reviewed
code and synthetic files in this separate test installation.

## Import the format recipe through the public API

Create the recipe through public Recipes/v1 so the host writes its revisioned
record and receipt. Do not copy `recipe.json` into the host's recipe storage.

While signed in as the test administrator on the application page, open the
browser's developer console and run this file picker:

```javascript
const recipePicker = document.createElement('input');
recipePicker.type = 'file';
recipePicker.accept = '.json';
recipePicker.onchange = async () => {
    if (!recipePicker.files[0]) return;
    const recipe = JSON.parse(await recipePicker.files[0].text());
    const command = {
        operation_id: scriptNekoApi.operationId(),
        revision: null,
        recipe
    };
    try {
        const result = await scriptNekoApi.request('/api/v1/recipes', {
            method: 'POST', json: command
        });
        console.log(result);
    } catch (error) {
        console.error(error.code, error.message);
    }
};
recipePicker.click();
```

Choose `.artifacts/plugin-authoring/data/plugins/phrasebook/recipe.json`.
The application's client sends the same-origin session and CSRF information.
Run this creation step once in the fresh test installation, then refresh the
dashboard. Open **Global settings → File formats**. Look for **Phrasebook messages** with the extension `.phrasebook`.

**Did the connection drop?** Refresh the list first. If the format appears once, open it and verify the extension before continuing. If it is absent, check the earlier response and provider configuration. Repeat creation only after confirming that the first request failed.

## Import, translate, edit and export a synthetic document

Save the following UTF-8 text as `a.phrasebook` outside the plugin directory:

```json
{
  "messages": {
    "greeting": {"source": "Hello", "speaker": "A"}
  },
  "metadata": [42]
}
```

1. Click **New project**. Use English (`en`) as the source language and Polish
   (`pl`) as the target language. Select **With AI assistance → Assisted** so you start
   the translation operation yourself.
2. Use **Game folder or files → Files or ZIP** to add `a.phrasebook`.
   Check the assigned **Phrasebook messages** recipe. If **File formats** appears, choose that recipe. Check the preview
   for the `greeting` message with source text `Hello`.
3. In **AI setup**, select **Phrasebook — offline author example**. Finish
   the wizard, then open **Translator → Files and logs**. Choose **Start file** for `a.phrasebook`. The expected target is `Cześć`. Check the [batch history](../features/translation.md#read-a-batch-and-its-attempts) before trying another job if the target stays blank.
4. Open the dialogue editor, change that target to `Witaj`, wait for **Saved!**, then open [Download files](../features/export-and-patch.md#download-files) and save a fresh export. Check that `source` is still `Hello`, `target` is `Witaj`,
   `speaker` is still `A`, and `metadata` is still `[42]`.
5. Save an intentionally empty target and export again. The result must contain
   `"target": ""`, while retaining the source and metadata. An empty translation
   must not silently become the source text.
6. Disable Phrasebook in plugin settings and try a new translation. Expect an
   explicit error or an unavailable provider. Re-enable it to continue.

Do not select automatic Madman execution for this example: its finite provider
does not implement verified model-cost bounds or general AI roles. Adding other
phrases or changing the language pair should produce the example's explicit
unsupported-input error.

The source tree also includes host acceptance coverage for this example:

```powershell
uv run --locked python -m unittest discover -s tests -p test_new_author.py -v
```

These tests create temporary host instances and exercise recipe registration,
real translation jobs, editor edits, export and disabled-plugin errors. They
also cover an independent appearance example. They do not use your test host's
data directory.

### Compare the two exports

Open `a.phrasebook` from each fresh download. Compare `messages.greeting` with the imported file. JSON formatting can change.

| Checkpoint | `source` | `speaker` | `target` | Root `metadata` |
| --- | --- | --- | --- | --- |
| Input | `Hello` | `A` | absent | `[42]` |
| Provider result | `Hello` | `A` | `Cześć` | `[42]` |
| First download | `Hello` | `A` | `Witaj` | `[42]` |
| After clearing and saving | `Hello` | `A` | `""` | `[42]` |

## Build a ZIP and check installation

A general plugin ZIP contains exactly one `plugin.json`, either at the ZIP root
or inside one common top-level directory. All other package files must be under
that same root. Include the declared entrypoint and every declared JS/CSS asset.
This example needs no runtime dependencies.

Build a flat-root ZIP from an explicit file list, excluding generated bytecode
and any test-host data:

```powershell
uv run --locked python -m zipfile -c .artifacts/plugin-authoring/phrasebook-1.0.0.zip .artifacts/plugin-authoring/data/plugins/phrasebook/plugin.json .artifacts/plugin-authoring/data/plugins/phrasebook/plugin.py .artifacts/plugin-authoring/data/plugins/phrasebook/recipe.json .artifacts/plugin-authoring/data/plugins/phrasebook/selftest.py .artifacts/plugin-authoring/data/plugins/phrasebook/README.md .artifacts/plugin-authoring/data/plugins/phrasebook/LICENSE
uv run --locked python -m zipfile -l .artifacts/plugin-authoring/phrasebook-1.0.0.zip
```

The listing should show these six filenames directly at the archive root.
`README.md` and `LICENSE` are release documentation to include; the general ZIP
validator does not require those filenames. Document supported input, limits,
configuration, dependencies, network use, tests and license terms in your own
README. Do not put credentials, project databases or original game assets in a
package.

The general installer accepts STORE or DEFLATE ZIPs up to **64 MiB**, with up to
**256 MiB** extracted data, **64 MiB** per file, **4,096** entries and a **1 MiB**
manifest. It rejects encrypted, multipart and ZIP64 indexes, links, special
files, unsafe paths and case-insensitive name collisions. Individual entries
over 1 MiB must also expand to at most 1,000 times their compressed size.

For a clean installation check, stop the first test server and start one with
a new data directory:

```powershell
uv run --locked python app.py --data-dir .artifacts/plugin-authoring/package-check --profile local --host 127.0.0.1 --port 20135 --no-browser
```

Complete first setup, then use **Global settings → Plugins → Add plugins → Load
plugin ZIP**. Review the package and choose **Install disabled**. Enable it,
import its recipe using the public API above, and repeat the synthetic
import/translation/export check. The installer does not overwrite an existing
plugin ID or install Python dependencies. ZIP-installed plugins belong to this
data directory, so the first test installation's manually copied Phrasebook
does not collide with this package check.

For engine codecs and data-only game profiles, use the separate
[game-plugin tutorial](game-plugin-tutorial.md) and `examples/game_plugins/` in the
source archive. The existing `tools/package_game_plugins.py` builds selected
`vn_*`, `resource_*` and `profile_*` packages, requires `README.md` and `LICENSE`,
and applies a narrower file allowlist and **32 MiB** package limit. It is not
the packager for general provider/UI extensions.

## Turn the example into your own extension

Change the plugin directory and manifest ID together, and give the format its
own namespace. Update the manifest's `formats`, the adapter's `format_id`, the
recipe's `template_type` and the test expectations together. Give the recipe
its own name. Keep `api_version: 2` and choose `min_sdk` from the capabilities
you actually use.

Replace the finite transport with your implementation and add tests for its
input protocol, timeout, cancellation, usage, errors and secret-free logging.
Use mocked HTTP for network-provider tests. Declare exact tested Python
dependencies and matching `requirements.txt` if needed; the host shares its
environment and does not download them automatically. For panels, actions,
document services, state and lifecycle, continue with the Workbench example in
`examples/plugins/workbench/`, [browser panels](browser-sdk.md) and the
[SDK reference](sdk-reference.md).
