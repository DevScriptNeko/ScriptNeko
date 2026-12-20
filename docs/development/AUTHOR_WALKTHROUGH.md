# Your first extension without host changes

Author trial,2026-09-22. Use a separate data directory and test server.
Extension code is trusted; the SDK is not a Python sandbox.

## Provider and format

Start with [Phrasebook](../../examples/plugins/phrasebook/README.md) for the
smallest complete example. [Workbench](../../examples/plugins/workbench/README.md)
also demonstrates a panel,document services,state and migrations.

Phrasebook has four files needed to understand the contract:

- `plugin.json`: ID,versions and `translation`/`formats` declarations;
- `plugin.py`: synchronous provider and bytes → Document → bytes adapter;
- `recipe.json`: mapping the format to project files;
- `selftest.py`: the author's own test through public `PluginContext` and `exercise`.

Use the application interpreter to obtain a compatible SDK version:

```text
python examples/plugins/phrasebook/selftest.py -v
python tools/check_plugins.py --root examples/plugins --load
python tools/check_architecture.py
```

The selftest starts no server and requires no private manager. It verifies
provider output,empty targets,metadata,repeated rendering and invalid input.
The harness blocks socket connections during calls; new network providers also
need a mocked HTTP client. Do not put API keys in tests. The separate
`check_plugins.py` tool validates the manifest.

After installing the directory into `plugins/phrasebook` and enabling it in
settings,import `recipe.json` through public Recipes/v1. In an authenticated
administrator's browser console on the application page,you can select a file:

```javascript
const input = document.createElement('input');
input.type = 'file'; input.accept = '.json';
input.onchange = async () => {
    if (!input.files[0]) return;
    const recipe = JSON.parse(await input.files[0].text());
    const command = {operation_id: scriptNekoApi.operationId(), revision: null, recipe};
    console.log(await scriptNekoApi.request('/api/v1/recipes', {json: command}));
};
input.click();
```

The store creates the revisioned record and receipt. Do not copy the author's
definition directly into migrated `game_templates/`;see the
[storage contract](RECIPE_STORAGE_MIGRATION.md). Then create an en → pl project
with provider `phrasebook` and the **Phrasebook messages** recipe. That label
comes from `recipe.json.name`;it is not a plugin ID,filename or `template_type`.

Import the example `.phrasebook`,translate `Hello`,and ask editor AI for
`Goodbye`. Expected results are `Cześć` and `Do widzenia`,respectively. Save a
manual correction,download the export and verify source/metadata preservation.
Disabling the plugin must produce an explicit error when its provider or format
is used;it must neither select another provider nor treat the file as empty.

For your own extension,change the directory/manifest ID,format namespace and
`template_type` together. Replace Phrasebook.generate with your transport,
request timeout,`PluginError` classification and tests. Do not import the host
manager,repositories or SQLite. Document services require explicit `services`
and callback context;see the [SDK](PLUGIN_SDK.md).

## Your first web theme

A palette change needs only an API3 package explicitly inheriting Neko views.
Create `appearance/my_theme`,use the [Plum manifest](../../examples/themes/plum/template.json)
and change its ID/name. Each of the nine HTML files can contain its corresponding include:

```jinja2
{% include 'neko/editor.html' %}
```

The other eight are index,translator,editor_stats,editor_access,login,
my_projects,appearance_settings and plugins. List all of them in `templates`.
Do not copy JS controllers. In `theme.css`:

```css
@import url('../neko/theme.css');
:root, :root[data-theme="dark"] {
    --primary: #247b64;
    --primary-soft: rgba(36,123,100,.14);
    --primary-line: rgba(36,123,100,.35);
    --ring: 0 0 0 3px rgba(36,123,100,.3);
}
```

Add a separate `overlay-editor.css` importing `../neko/overlay-editor.css`.
Declare both stylesheets and the mascot raster (`scriptneko-mascot.png`)
in `assets` when distributing it with the theme. The inherited brand mark
uses the explicitly named Neko assets; other asset URLs keep the current package.
This is an explicit dependency on Neko;
independent layouts need their own views that maintain the DOM contract.
`native-overlay.json`/CSS are a separate optional feature;a web theme does not
automatically become a native-window theme.

```text
python tools/check_themes.py --require-contract
```

Restart the test instance,choose the theme in Global Settings → Templates and
refresh. Check light/dark,320/390/1280px,popup focus/Escape return,no horizontal
clipping,persistence after reload and a separate browser overlay. Manifest
validation alone does not test colors or browser behavior.

## Host acceptance evidence

`tests/test_new_author.py` installs Phrasebook in a temporary directory and
builds an Author Mint theme using this contract. It checks a real job,editor AI,
import,save/conflict/idempotency,export and disabling the plugin. This integration
test belongs to the host;it uses fixtures/services to prepare data and run the
queue deterministically. The plugin and its selftest need none of that access.

`tests/author_fixture.py` builds a temporary presentation package without
changing production appearance files. Browser tests install it in their own
instance and run the same scenario as bundled Plum:

```text
python -m unittest discover -s tests -p test_new_author.py -v
pnpm exec playwright test tests/test_themes_ui.cjs
```

This trial by the implementation author does not replace an independent human
review of documentation clarity. It makes the technical contract reproducible
without guessing private tables/classes. [E11_RESULTS](E11_RESULTS.md) records
acceptance limitations.
