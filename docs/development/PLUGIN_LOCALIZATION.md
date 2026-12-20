# Plugin languages

`locales/{language}.json` catalogs are plugin data, not executable code.
They use the same format as host languages described in
[V3 localization](../v3/LOCALIZATION.md). Always provide a complete `en.json`;
other catalogs may translate only some keys. For missing text,
the host selects that plugin's English text. Do not create duplicate dictionaries in JS.

Example `plugins/tools/example_quality/locales/pl.json`:

```json
{
  "schema_version": 1,
  "language": "pl",
  "name": "Polish",
  "native_name": "Polski",
  "direction": "ltr",
  "messages": {
    "name": "Przykład: kontrola tagów",
    "settings.enforce_tags.label": "Blokuj zapis przy zmienionych tagach",
    "actions.inspect.label": "Sprawdź tagi",
    "panel.check": "Sprawdź tagi"
  }
}
```

Keys in a plugin file are local. The host adds the
`plugins.{id}.` namespace, so they cannot replace host or other extension text.
The settings panel localizes `name`, `description`, `settings.{field}.label`
and `actions.{action}.label`. The manifest contains their English source descriptions
for validation, tools and plugins without a catalog. IDs, capabilities,
scope, status codes, model names and service names remain part of the protocol.

In a browser panel, use the public `host.t`:

```javascript
ScriptNeko.register('example_quality', host => {
  const body = host.mount(host.t('panel.title'));
  const button = document.createElement('button');
  const render = () => { button.textContent = host.t('panel.check'); };
  render();
  body.append(button);
  host.on('i18n:changed', render);
});
```

`host.t(key, values)` supports named `{name}` parameters. The language-change
listener and created panel are removed during dispose. Change labels only;
a language change should neither recreate the form nor delete the user's draft.
Insert text through `textContent`, `placeholder` or `setAttribute`,
not by concatenating an untrusted catalog with HTML. Updating a catalog
does not execute plugin code; the language list refreshes from the host catalog.

`PluginError` remains an SDK/API diagnostic with an error code and English description;
it is not a browser UI dictionary. User-entered text,
translated dialogue, project prompts and provider responses are content
that must not be replaced by the interface catalog. A future API-message
extension must use explicit `message_key` and `values` in its contract,
not comparisons of exception text or abbreviated sentences.
