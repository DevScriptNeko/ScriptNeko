# Add a browser panel

[Plugin author guide](plugin-sdk.md) · [Python SDK reference](sdk-reference.md)

Use this guide for a panel, wizard integration or browser action. The browser
SDK is **API 2 / SDK 2.27.0**, exposed as `window.ScriptNeko`. It is a trusted
same-origin extension, not a sandbox. It does not grant permissions beyond the
server action and the signed-in account.

The complete [browser declarations](../../../docs/plugin-sdk.d.ts) and
[HTTP client declarations](../../../docs/frontend-sdk.d.ts) are downloadable
text files. Keep them beside your editor's project for type checking; they are
not scripts to load into the page.

## Start with the Workbench panel

`examples/plugins/workbench/` in `ScriptNeko-source.zip` is a complete offline
example. Prepare the source environment as in the
[installation tutorial](plugin-tutorial.md), then copy the complete Workbench
directory into a separate test installation:

```powershell
New-Item -ItemType Directory -Path .artifacts/browser-plugin-authoring/data/plugins -Force
Copy-Item -Recurse examples/plugins/workbench .artifacts/browser-plugin-authoring/data/plugins/workbench
uv run --locked python tools/check_plugins.py --root .artifacts/browser-plugin-authoring/data/plugins --load
```

Use `.artifacts/browser-plugin-authoring/data` for the tutorial's test-host
`--data-dir`, then enable **SDK Workbench (offline example)** under **Global settings → Translation → AI providers**. Refresh the application page. Follow the [recipe import steps](plugin-tutorial.md#import-the-format-recipe-through-the-public-api) using the copy at `.artifacts/browser-plugin-authoring/data/plugins/workbench/recipe.json`. Workbench has no standalone `selftest.py`; its host coverage is in
`tests/test_sdk_services.py`. Its synthetic `.nekojson` input is:

```json
{"dialogues":[{"key":"a","source":"Hello","target":""}],"metadata":{"keep":true}}
```

Select the **Workbench dialogue** recipe when importing that file. Keep the
complete panel assets and `locales/` directory when packaging Workbench;
Phrasebook's six-file ZIP command does not package this different example.

### Check the panel before changing the code

1. Save the example JSON as `sample.nekojson`. In **New project**, choose **Manually** and add the file using **Game folder or files → Files or ZIP**. Check **Workbench dialogue** in the project formats.
2. Open **Editor**, select the imported file and find **SDK Workbench** in the scrolling dialogue pane. Choose **Show project documents**. Expect the file key `sample.nekojson`. The shipped button calls only the document-list action.
3. If you see **No documents imported**, verify the project and its imported files. If the panel is missing, verify the plugin ID and enabled state, reload the project and check that the manifest declares the editor assets.
4. In the Workbench plugin settings, set **Maximum characters** to `5` and save the configuration. In the test project translate the sample as `Hello`. Wait for the save, then try `Hello!`. The sixth character triggers `editor.before_save`. Expect `Workbench: translation exceeds configured character limit`.
5. Keep a copy of the rejected draft, then reopen the saved line. It should still read `Hello`. Restore the original limit (default `100000`) before trying the provider separately. That provider adds a `DEMO: ` prefix. **Show project documents** only lists files.

| Part of the example | File | Check |
| --- | --- | --- |
| Permissions and availability | `plugin.json` | `ui.editor` lists the assets, the `documents` action requires project access and `services` includes `documents.read`. |
| Server handler | `plugin.py` | The callback calls `context.host.documents.list()` for the current authorized project. |
| Presentation | `panel.js` and `panel.css` | The registered plugin ID matches the manifest. The panel displays file keys as text. |
| Button names | `locales/en.json` | The local keys are `panel.title`, `panel.documents` and `panel.empty`. |

### Trace the document-list action

The relevant manifest declarations are shown below.

```json
{
  "capabilities": ["actions", "ui"],
  "services": ["documents.read"],
  "actions": [{"id": "documents", "access": "project"}],
  "ui": {
    "editor": {"js": ["panel.js"], "css": ["panel.css"]},
    "translator": {"js": ["panel.js"], "css": ["panel.css"]}
  }
}
```

This is a fragment, not a complete manifest. Keep the example's identity,
versions, entrypoint, locales and other capability declarations when running
its existing code. The corresponding Python registration is:

```python
def setup(context):
    context.register_action(
        "documents",
        lambda actor, payload, settings: context.host.documents.list(),
    )
```

Keep `context.host` in the callback closure as shown. Its services use the
current invocation when the callback runs; they have no active invocation
during setup or a later timer. The host supplies the actor and checks project
access. Do not create a direct database connection to bypass the service.

Use this readable panel implementation as `panel.js`:

```javascript
ScriptNeko.register('workbench', host => {
    const body = host.mount(host.t('panel.title'));
    const button = document.createElement('button');
    button.type = 'button';
    const output = document.createElement('pre');
    output.setAttribute('aria-live', 'polite');
    body.append(button, output);

    let disposed = false;
    const label = () => { button.textContent = host.t('panel.documents'); };
    label();
    host.on('i18n:changed', label);
    host.onDispose(() => { disposed = true; });

    button.addEventListener('click', async () => {
        button.disabled = true;
        try {
            /** @type {{items: Array<{file_key: string}>}} */
            const result = await host.action('documents');
            if (disposed) return;
            output.textContent = result.items.map(item => item.file_key).join('\n')
                || host.t('panel.empty');
        } catch (error) {
            if (!disposed) output.textContent = error instanceof Error
                ? error.message : String(error);
        } finally {
            if (!disposed) button.disabled = false;
        }
    });
});
```

Enable Workbench, open a synthetic project with an imported document and press
the panel button. It lists the first 50 file keys, ordered by file key and
document ID. To show more, add pagination to the Python action with
`context.host.documents.list(limit=50, offset=...)` and return the host's
`total`, `limit` and `offset` alongside `items`. An empty project
shows the translated empty-state message. Switching language updates the
button. Disposing the panel removes its mount and subscriptions.

Render untrusted content through `textContent`, not `innerHTML`. Keep styles
scoped to your panel and use the host theme variables. Avoid fixed viewport
widths, global selectors and intercepting editor keyboard shortcuts.

## Registration and cleanup

| Operation | Contract |
| --- | --- |
| `ScriptNeko.register(id, setup)` | Synchronous setup for an enabled, declared plugin; duplicate registration fails. May return synchronous cleanup. |
| `host.mount(title, {slot})` | Creates a host-owned panel body. Without a slot, uses the current surface's default mount. |
| `host.t(key, values)` | Reads this plugin's locale, falling back to its English catalog. |
| `host.on(event, listener)` | Returns an idempotent unsubscribe function; listeners are also disposed with the plugin. |
| `host.onDispose(cleanup)` | Registers synchronous cleanup; release timers, observers and plugin-owned resources here. |
| `ScriptNeko.dispose(id)` | Cleans up this page's registration; it does not disable the installed server plugin. |

The host surfaces are `dashboard`, `translator` and `editor`. Read
`host.projectId` rather than parsing an internal DOM element. Registration and
cleanup must not return promises. Handle failures inside asynchronous event
handlers, and stop updating detached nodes after disposal.

## Actions, errors and retries

`host.action(name, payload, {projectId})` calls only an action declared by this
plugin. Its default timeout is 120 seconds. It performs **no automatic retry**.
For project-scoped actions, an omitted project ID uses the panel's current
project. Dashboard integrations may provide the canonical project ID explicitly.
Global actions reject an explicit `projectId`. The server enforces each action's
declared `access` independently of where the panel is visible.

The manifest's `scope` defaults to `project`. The client sends a POST with
`{payload: {...}}` to the corresponding [action endpoint](../../../schemas/frontend.openapi.json).

| Scope | Path |
| --- | --- |
| `project` | `/api/v1/projects/{project_id}/plugins/{pid}/actions/{action}` |
| `global` | `/api/v1/plugins/{pid}/actions/{action}` |

Pass the payload object directly to `host.action`. The host wraps it once
and returns the response's `result`. The server limits the HTTP body to
2 MiB and the decoded command to 1 MiB. Action callbacks run outside a shared
transaction. Use a service that issues receipts for a recoverable write.

HTTP errors expose `code`, `status`, `requestId`, `current` and `uncertain` through
`ApiError`. Preserve the request ID in a useful error message. A timeout or abort
can leave a write's result uncertain: cancelling the browser wait does not undo
the server operation. A conflict requires reloading the current resource and
letting the user resolve it, rather than blindly replacing its revision.

For lower-level documented HTTP endpoints, `window.scriptNekoApi.request()`
throws `ApiError`; `.result()` returns an `ApiFailure` for a failed request.
Their default timeout is 30 seconds. `responseType: 'empty'` accepts a successful
204 response. `.raw()` has no JSON parsing or automatic timeout/retry. Prefer
`host.action()` for plugin actions so disposal and ownership stay with the host.

## Durable writes and command journals

Use one stable operation ID and the exact expected revision for a logical
write. Never generate a fresh operation ID merely because the first response
was lost. For pending browser intent use:

```javascript
if (!host.projectId) throw new Error('Select a project before creating a journal');
const journal = host.commandJournal('save-selection', {
    projectId: host.projectId,
    validate: value => value !== null && typeof value === 'object'
        && 'operation_id' in value && 'expected_revision' in value
        && typeof value.operation_id === 'string'
        && typeof value.expected_revision === 'string'
});
```

Choose a journal name matching `^[a-z][a-z0-9_-]{0,63}$`. The same project,
plugin and name reuse the first journal and its validator on this page.
The example uses a string revision for a custom action. Your
validator must check the full shape required by your action, including IDs,
bounds and expected resource revisions. Journal revisions follow the action's
resource contract; dialogue entry revisions, for example, are integers.

Call `write(command)` **before every transport attempt**, including a retry.
If it returns `false`, stop: stale intent, storage failure or corruption must
not fall through to transport. `read()` returns a clone. A pending command is
immutable; do not replace it with a different edit. Clear it only after a
validated matching receipt or explicit user resolution. Use `problem()` to
explain a blocked journal. Commands are limited to 256 KiB of UTF-8 JSON and
are scoped to the installation, actor, project and plugin in this browser tab's
session storage. A journal is not a server-side transaction or backup.

## Wizard and enrichment slots

Declare slots in the relevant surface's manifest entry before mounting them:

| Slot | Manifest location | Minimum SDK |
| --- | --- | --- |
| `characters.import` | `ui.editor.slots` or `ui.translator.slots` | 2.3.0 |
| `wizard.start` | `ui.dashboard.slots` | 2.2.0 |
| `wizard.context` | `ui.dashboard.slots` | 2.1.0 for the slot; 2.2.0 for the wizard bridge |
| `wizard.enrichment` | `ui.dashboard.slots` | 2.18.0 |

The target slot must exist on the current surface. The wizard bridge is
available only on the dashboard with a declared wizard slot.

| Wizard method | Use |
| --- | --- |
| `read()` / `write(value)` | Read/write this plugin's JSON field within the single core wizard draft; write is asynchronous and a false result blocks dependent work. |
| `suggest({name, prompt})` | Suggest a name or prompt while preserving fields the user already edited. |
| `busy(true)` / `busy(false)` | Hold/release navigation while preparation is running; disposal releases the lock. |
| `onReady(callback)` | Reconcile work after upload creates a canonical project; return true only after acknowledgement. Returns unsubscribe. |

Drafts accept a plain JSON object or null, up to 256 KiB UTF-8, 100,000 nodes
and depth 64. Use finite numbers and ordinary data properties. Suggested names allow
200 characters and prompts 100,000. Declaring `wizard.enrichment` defers ready
work until the user continues past enrichment after Glossary; restoring an
earlier draft does not start a network fetch.

With SDK 2.20.0 or later, listen to `wizard:project-changed` for `{projectId, active, gameProfile}`.
`gameProfile` is null or contains `profile_id`, `version` and optional `vndb_id`.
Metadata identifies the selected profile; it does not authorize fetching VNDB
or another external service without the configured user flow.

Before an enrichment write, check `host.projectState({projectId})` and
`host.beforeEnrichmentApply(projectId)`. Proceed only if the project is ready,
neither dirty nor busy, and the guard returns true. Call
`host.enrichmentApplyState(projectId, true)` before applying and release it with
`host.enrichmentApplyState(projectId, false)` in `finally`. Pass the
**unchanged acknowledged server receipt** to `host.enrichmentApplied(receipt)`:
its `revision` and `configuration_revision` bind the
applied resource and canonical configuration. Do not manufacture a receipt or
write into private wizard inputs as a second source of truth.

## Verify a panel before distribution

Test with both an administrator and an account lacking the requested access.
Check a populated project, an empty project, a rejected action, a timeout and
disposal during a pending request. For writes, also test a revision conflict,
lost receipt and reload with pending intent. Verify keyboard access, narrow
screens, both themes and missing locale fallback.

The source archive includes focused host tests in
`tests/test_plugin_sdk.cjs` and SDK type checks configured by `tsconfig.boundaries.json`.
Run `node --test tests/test_plugin_sdk.cjs` and `pnpm test:types` in the prepared
source environment. Run `uv run --locked python -m unittest discover -s tests -p test_sdk_services.py -v`
for the Python side of Workbench. Use synthetic data and mocked transport for your own provider tests; this panel does not require
a paid model call.
