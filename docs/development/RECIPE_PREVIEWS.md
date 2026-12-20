# Recipe previews and sample decoding

M04ah.1 moves pure wizard operations to RecipePreviews/v1. Recipe writes, catalog
and deletion use [Recipes/v1](RECIPES.md), introduced in M04ah.2. [OpenAPI](../../schemas/recipe-previews.openapi.json),
[ADR 0036](../adr/0036-read-only-recipe-authoring.md).

## API

All three POSTs require an active administrator, session, CSRF and permitted origin. Project
members/guests cannot access global recipe authoring.
Permissions are checked again after decoding/parsing, including before
returning a public parser error. No recipes, samples, entries,
history or events are written; the recipe catalog is not refreshed.

| Operation | Input | Result |
|---|---|---|
| POST `/api/v1/recipes/samples/decode?encoding=utf-8` | Raw bytes, `application/octet-stream` | `content`, effective `encoding`, original-byte `size` and `sha256` |
| POST `/api/v1/recipes/samples/decode?template_type=xlsx` | Raw workbook bytes, `application/octet-stream` | Canonical base64 `content`, `encoding: null`, `size`, `sha256`; also `xls` and `ods` |
| POST `/api/v1/recipes/samples/inspect` | `sample_content`, `template_type`, optional `config`, `offset`, `limit` | Actual sheets, column headers/indices/letters and paginated cells with physical row numbers |
| POST `/api/v1/recipes/preview` | Recipe JSON + `sample_content` | `success`, `total`, first at most 5 `units` |

Decode accepts neither filename nor path. A computer-local sample is
sent to the application server and not durably stored by this operation.
Explicitly saving the recipe later can also save its sample.
Project-source reads still use [RecipeSources](RECIPE_SOURCES.md) and its ACL;
both entry points share `services.recipe_samples.decode_sample` and `formats.Text`.

```javascript
const query = new URLSearchParams({encoding: 'cp1250'});
const sample = await scriptNekoApi.request(`/api/v1/recipes/samples/decode?${query}`, {
  method: 'POST', body: file, headers: {'Content-Type': 'application/octet-stream'}
});
const result = await scriptNekoApi.request('/api/v1/recipes/preview', {json: {
  schema_version: 2, name: 'Preview', file_extension: '.json', template_type: 'json',
  config: {encoding: sample.encoding, mapping: {records: [{each: true}],
    id: {mode: 'field', value: {pointer: '/id'}}, sources: [{pointer: '/text'}]}},
  sample_content: sample.content
}});
```

Before applying a response, the client checks form/source generation.
Both operations may be repeated; they need no idempotency key. Preview retry
runs the parser again. We retain neither a durable cache nor an import plan.

## Parser and DTO

Required: `schema_version: 2`, canonical XML selectors and explicit `gender_column`
for CSV (index or null). [Migration from older data](RECIPE_DEFINITION_MIGRATION.md).
The recipe is validated by `formats.recipes.validate_recipe`; the sample is
encoded using `config.encoding` and passed to active FormatRegistry.
For `xlsx`, `xls` and `ods`, existing `sample_content` contains canonical
base64 of original bytes; binary recipes accept no `encoding`.
There is no separate spreadsheet-sample field or store.
Recipe metadata extensions and author options in `config` are preserved.
We do not automatically choose another parser. An example recipe need not be
saved or assigned to a project.

The whole document is validated, not only five visible units. XML
also checks every unit's write target, so an error in row six
blocks preview. `formats.preview.preview_units` returns detached tree data
from the same selection as the importer:

- Shared `key`, `source`, `speaker`;
- JSON: `sample_json`, `target`, `target_field`, with literal field names;
- XML: `sample_xml` with namespace declarations, `target`, `target_field`;
- CSV: `sample_csv` (column array), `target`, `target_field` index;
- XLSX/XLS/ODS: `sample_spreadsheet` (same-row cell array),
  `target`, `target_field` index;
- SC, Unity and other plugins: shared unit fields, without invented
  format-specific tree fields.

`target: null`, empty string and existing text remain distinct.
`total` describes the whole parsed document; `units` has at most 5 items.
The registry is instance-scoped, so the same port serves author-registered
formats. Parsers/plugins are trusted host code; this operation is not a sandbox.

## Encodings, limits and errors

Decoder: 8 MiB bytes, strict UTF-8 by default; UTF-8/16/32 BOM determines
effective encoding. Without BOM, choices include cp1250, cp1252, shift_jis, cp932,
utf-16-le/be, utf-32-le/be, iso-8859-1 or utf-8. We neither guess nor remove
invalid characters. Encoding errors yield no partial content. Empty samples
can be decoded; the wizard judges usefulness.

Preview: 8 MiB UTF-8 text and 8 MiB bytes after recipe encoding, 64 KiB
recipe JSON excluding `sample_content`, 2 MiB response JSON. NaN/Infinity,
invalid Unicode and incorrect types are rejected. FormatRegistry
retains limits of 100 000 units and 1 000 000 source/target characters per unit.
There is no hard CPU limit for a trusted plugin parser; plugins should perform
neither I/O nor side effects in parse.

The JSON envelope limit is `(8 MiB + 64 KiB) * 6 + 1024` bytes to accommodate
JSON escaping. The adapter sets request limits before JSON-reading middleware.
General legacy path validation skips this blueprint because it has no
file selectors; author metadata named `folder` is not a disk path.
Query must be empty for preview/inspect. Decode accepts a single
`encoding` or a single `template_type`; both cannot be supplied together.

Inspect accepts CSV/XLSX/XLS/ODS without complete field mappings.
`offset` is 0–100000, `limit` 1–20 (default 10); preview width
is limited to 256 columns. Results contain `sheets`, `selected_sheet`,
`columns`, `rows`, `total_rows`, `offset`, `limit`, `truncated`.
Row numbers are physical, starting at 1; pagination occurs after applying
header/first-data-row settings. Without a selected sheet, a workbook
shows its first sheet, but saving requires an explicit sheet name. Encodings
apply only to CSV. ZIP/XML limits and preservation of other cells
are described in [SPREADSHEET_FORMATS](../v3/SPREADSHEET_FORMATS.md).

Errors: 400 validation/encoding, 401 no active session, 403 administrator/CSRF/origin,
413 limit, 503 DB or unexpected parser failure. Public Format API errors
retain `diagnostic` (code, message, location, severity), bounded to
64/512/256 characters. Parser authors must treat these messages as public.
An unexpected exception has a generic message and `recipe_preview_failed`
log marker; the API exposes neither its text nor stack trace. Shared HTTP-policy
errors may lack `code`; they always contain `success: false` and `error`.

## Client and migration

POST `/templates/preview` was removed without an alias. Every unit preview also contains normalized gender.
JSON shows complete record pointers and the exact write location. Dashboard/translator UI calls the API through scriptNekoApi.
Local FileReader was replaced with bounded upload; selecting encoding repeats
decoding of the current local file. For server sources, Load can be repeated.
Effective encoding from the response enters the saved recipe.
Oversized local files are rejected before submission. A custom theme
can add optional #recipe-source-encoding and changeRecipeSourceEncoding;
without a selector, UTF-8/BOM applies, preserving existing DOM behavior.

Changing file/encoding or closing invalidates the read. Reset also removes old
mapping fields from DOM so a new load leaves no previous controls.
A late preview does not replace a new form or mapping configuration.
No DDL or private-data migration; refresh open tabs after deployment.

Tests: `test_recipe_previews.py` (local/team, ACL after work, shared decoder,
limits/CSRF/types/plugin/errors/schema), `test_recipe_store.py` (actual
format preview_rows) and `test_admin_workflows_ui.cjs` (both screens, cp1250,
UTF-32 BOM, writes, CSV and late responses).

Recipes/v1: [catalog, CAS, retry and old-route migration](RECIPES.md).

## Format-editing workspace in Neko

The `appearance/neko/recipe-editor.html` dialog uses up to 1600 px and fits
its height to the window. The mapping step shows sample structure, dialogue fields
and read results together. Field headings and bottom actions stay visible while
the form scrolls. From 761 px, source occupies the left column and mapping/
preview the right; up to 760 px, Structure / Fields / Preview tabs select panels.

On phones, a field's selection button opens Structure and shows the active
field name; selecting a node returns to Fields and focuses its input. Nodes
support Enter/Space. Sample navigation belongs to Structure. JSON
supports nested-field, scalar-text and array-item selection through
JSON Pointer. Collections can be chosen from candidates above the tree; an advanced
selector supports iteration/recursion. XML exposes element paths
and unit attributes. Host preview remains authoritative for the whole sample.

ID and original text form a separate always-open group. Other groups cover
character/context, translation location and expandable parser options. JSON uses only
`mapping`: record selectors, ordered sources/targets, explicit write
mode, value filters, root/ancestor metadata and character catalogs;
XML uses XPath, namespace and `write_target`;
CSV uses header, delimiter, columns and ID mode;
SC/Unity use automatic parsers, while plugins expose full JSON configuration.
Plugin preview uses the same Recipes Preview API; source remains
literal text. Editing a recipe without a sample still preserves
author metadata and effective encoding. Built-in JSON config options
are strictly validated; plugin-adapter config remains the adapter's responsibility.
Full JSON contract: [JSON_RECIPES.md](JSON_RECIPES.md).

The footer leads through validation, summary and save. Mapping errors appear
in the dialog message; missing required fields receive `aria-invalid`
and focus. Summary distinguishes updating a format from copying after renaming.
Step/panel navigation preserves the draft. During saving, fields, steps,
sample changes and footer actions are locked; after an uncertain response, only
exact retry of the frozen command and dialog closure remain available.

Targeted `test_format_workspace_ui.cjs` scenarios cover EN/PL, light/
dark, 1440/1024/390/320 px, keyboard selection, real writes,
JSON fallback/filters/targets, XML namespace/XPath, CSV, SC/Unity, plugins,
missing sample, BOM and identical lost-response retry. Existing
`test_recipe_sources_ui.cjs` still checks project sources and focus after
reads. Isolated test configuration uses only a fixture on port 20324.
