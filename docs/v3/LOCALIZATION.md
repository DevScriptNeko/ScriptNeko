# V3 UI localization

`locales/*.json` is the single declarative format for application text. English
is the source language; each installed translation has its own catalog. Every omitted
or empty translated message falls back to English. User content, document
source text, translation results, prompts, task text and protocol identifiers
are never translated. Language packs do not execute code.

## Add a language

Create `locales/de.json` using the example in `locales/README.md`. Metadata is
`schema_version: 1`, `language`, `name`, `native_name`, `direction` and a flat
`messages` object. The language tag must match the filename. Use semantic full
keys, including `v3.` for workspace keys; all message keys must exist in English.
There are no JavaScript dictionaries or compile step. This JSON contract works
in both the browser and native overlay instead of requiring separate gettext
and browser catalogs. It is validated by `schemas/locale-v1.schema.json` plus
runtime limits, English key coverage and named parameter parity.

Opening global Settings or focusing its language selector rediscovers files.
A newly added valid file immediately appears by its native name. Page loads and
`GET /api/v1/localization?language=de` also rediscover; no restart is necessary.
Invalid optional catalogs are excluded and reported by relative file name.
English must be valid and complete; damage is a visible configuration failure.
Deleting a selected locale causes English fallback without discarding drafts.

Only English and the selected locale are sent to a page. The metadata list
contains every valid locale. The server caches validated snapshots by file
state; adding, editing or removing a file invalidates this cache. Adding many
languages does not download all their messages to every browser.

## Add application text

Add `messages[semanticKey]` to `locales/en.json`, then translations to each
language being maintained. Mark template text and attributes explicitly:

```html
<span data-i18n="v3.config.sourceLocale">Source language</span>
<input data-i18n-placeholder="v3.config.sourcePlaceholder">
<button data-i18n-aria-label="v3.shell.openNavigation">☰</button>
<optgroup data-i18n-label="editor.wholeFile" label="Whole file">…</optgroup>
<td data-i18n-data-label="chars.name">…</td>
```

`I18N.t(key, values)` renders dynamic text. Workspace owners can use the thin
`ScriptNekoWorkspaceI18n.text(relativeKey, values)` wrapper and `.label(node,
relativeKey, attribute, values)` to retain markers across language changes:

```js
ScriptNekoWorkspaceI18n.label(button, 'glossary.deleteSelected', 'text',
    {count: selectedTerms.size});
```

Only strings and numbers are substituted into `{namedParameters}`. They remain
literal text; no HTML, URLs or user content are interpreted. Existing explicit
`data-i18n-html` captions allow exact `b`, `strong`, `em`, `code` and `br` tags
without attributes. Interpolated values are escaped even in those captions.
Use a separate caption span beside inputs so translation cannot replace a
field, draft, selected option identifier or event handler.
`data-i18n-label` updates an option group's label without replacing its children;
`data-i18n-data-label` updates a responsive table cell's caption attribute.

## Browser lifecycle

Include `@host/runtime/localization.html` before `static/i18n.js`, then the thin
`static/workspace-i18n.js` before workspace owners. The host JSON bootstrap is
safely serialized by Jinja and contains English, the cookie-selected locale and
all metadata. There is no alternate `register`/executable catalog API.

`await I18N.ready` waits for the first stored-language selection when an older
browser preference has no corresponding server cookie yet. Normal subsequent
loads already have the chosen catalog synchronously. Critical initializers
should await this promise before their first dynamic render.

`await I18N.setLang(language)` lazy-loads an uncached language and commits only
when its validated catalog has arrived. The current language remains active if
loading fails. The latest selection wins when requests finish out of order.
`getLang()` returns the committed language. The non-sensitive
`scriptneko_ui_language` cookie (`Path=/`, `SameSite=Lax`, HTTPS Secure) allows the
next page to bootstrap that catalog; localStorage remembers the tab selection.
Storage failure does not prevent changing the current tab's language.

Document `apply()` updates marked text, `lang` and `dir`, then emits
`i18n:changed` with `{language}`. Feature owners rerender their accepted snapshots
and labels, preserving unsaved drafts and pending commands. Scoped
`apply(language, scope)` translates known loaded text without emitting a global
language event. `await I18N.refresh()` rediscovers metadata and reloads the active
locale; concurrent discovery reads coalesce. Registry responses have `no-store`.
`I18N.languages` and `.langs` are immutable current metadata views.
Language selectors marked `data-ui-language-select` are owned by this runtime:
it discovers catalogs on focus and commits changes atomically. Do not add a
second inline change handler or maintain a separate language list.

## Plugins and native overlay

Each plugin can supply `locales/{language}.json` next to its manifest using the same file
schema. These messages use **relative** keys (`name`, `description`,
`settings.API_KEY.label`, `actions.start.label`). The host prefixes them with
`plugins.<id>.`, preventing overwrites of application text or another plugin.
Plugin English is required; incomplete other locales use plugin English.
The native resolver's `text(key, language, values)` reads its accepted in-memory
catalog without filesystem work. Use `snapshot()` once at an explicit catalog
refresh or settings boundary to discover changes; never refresh per label or
paint frame. Browser metadata requests use `bundle()` and discover files on read.
Plugin-only locales do not advertise a partially translated application: add
an application locale in `locales/` to make that locale selectable.

Browser extensions use SDK `host.t(relativeKey, values)` and listen for
`i18n:changed` using their existing lifecycle-owned listener. Labels supplied by
English plugin metadata remain source fallbacks, not a second translations map.
See `docs/development/PLUGIN_SDK.md` and the bundled plugin language directories.

Python uses `Localizations(root=None, plugins=None).text(key, language, values)`.
An application instance owns `runtime.localization`. Native overlay receives the
chosen language in its canonical launch request and reads the same language
files; it does not maintain separate Python dictionaries. Text identifiers and
project source/target translation languages are distinct from UI language tags.

## Validation and audit

`python tools/check_locales.py` validates host and discovered plugin catalogs
and checks active runtime usage. It fails for missing English keys, malformed
source or confirmed unused host keys. Node and the locked Acorn development
dependency are required for its JavaScript AST pass; Python source uses `ast`.
The inventory matches the reviewed source distribution and includes native UI,
HTML/Jinja, bundled plugins, SDK examples and example themes. Tests, docs and
catalog files are not counted as runtime references.

The analyser follows global/injected translation calls, prefixed local
wrappers, maps, arrays and tuple loops, conditional captions, composed error
keys and DOM bindings. SDK `host.t(relativeKey)` is checked against its package's
English namespace, including examples outside the installed registry. Host
cleanup does not delete plugin catalogs. Unknown dynamic families are retained
with their source expression; they are not classified as unused by a missing
grep match. Formal key-forwarding parameters are recorded as boundaries rather
than treating a generic wrapper as evidence for every application key. The
Translator's state captions are bounded by its actual response validators and
the server workflow enum. Static analysis limits fail closed before cleanup.

Use `python tools/check_locales.py --output .artifacts/locale-usage/current.json`
for the repeatable full report (`retained_direct`, `retained_dynamic`,
`bounded_dynamic_contracts`, `confirmed_unused`, source digest and coverage).
`--allow-unused` is a review mode that reports removal candidates without
failing for them; malformed catalogs, missing keys and parse errors still fail.
The command never edits or prunes catalogs. Review dynamic evidence and affected
feature contracts before removing any candidate. For new UI text, add an English
source key together with its runtime use; partial translations are valid.

The historical 2026-10-06 cleanup is recorded in `LOCALE_USAGE_AUDIT.json`: 188 confirmed
old/unused host keys were removed from English and Polish, and their 132 existing
Korean entries were removed. The earlier cleanup narrative recorded 1,748 host keys and 614 Korean
translations. The retained JSON ledger represents a later snapshot with 1,744
host keys, 612 Korean translations and 1,779 assembled messages. These are
separate historical snapshots; the current distribution has additional
languages and messages. A partial
catalog is not a different feature set. Do not fill catalogs with English copies:
omitted entries
clearly express coverage and automatically receive newer English source text.
Installed plugin captions add their own namespaces; assembled runtime counts
are reported separately from host coverage. This historical ledger is evidence
for this cleanup; the checker computes current counts from files.

`tools/i18n_audit.py` inventories every reviewed source file and classifies
literal values by their sink. That inventory is an audit aid: a technical token,
English protocol diagnostic or user-provided message is not automatically a
missing translation. Prior architecture evidence is not a claim that every
older dynamically surfaced backend message is already a localized UI caption.

Audit safety contracts are in `tests/test_locale_usage.py` and
`tests/test_locale_usage.cjs`. Runtime contracts are in `tests/test_localization.py` and
`tests/test_workspace_i18n.cjs`: hot file discovery/removal, missing-key fallback,
validation, bounded files, namespace isolation, lazy payload scope, immutable
snapshots, latest-selection-wins, first preference bootstrap and safe values.
The browser regression tests preserve project/task drafts through a live locale
switch. Public transport is documented by `schemas/localization.openapi.json`;
checked browser signatures are in `docs/workspace-i18n.d.ts`.
