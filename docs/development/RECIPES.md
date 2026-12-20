# Recipes/v1 — Catalog and conditional recipe writes

HTTP contract: [OpenAPI](../../schemas/recipes.openapi.json). Decision:
[ADR 0037](../adr/0037-conditional-recipe-storage.md). Preview/decoding:
[RecipePreviews](RECIPE_PREVIEWS.md). These are file-format recipes, not UI themes.

Every operation requires a current active administrator. Session/CSRF
apply in local/team profiles; guests and project members have no access.
The service checks role before the operation and after reads; for writes it checks after parsing,
immediately before publication. HTTP bounds bodies before JSON middleware.
No dialogue-edit event, database entry or paid provider call is created.

| Operation | Input | Result |
|---|---|---|
| GET `/api/v1/recipes` | No query | `success`, `templates`: metadata without samples/project assignments |
| GET `/api/v1/recipes/item?name=…` | One logical name | `success`, `template`: full recipe/sample, `revision` |
| POST `/api/v1/recipes` | `operation_id`, `revision`, `recipe` | `success`, `name`, new `revision`, `deleted:false` |
| DELETE `/api/v1/recipes/item` | `operation_id`, `revision`, `name` | `success`, `name`, new `revision`, `deleted:true` |

Names have 1–256 characters and are not paths. Case, Unicode,
punctuation and slashes remain significant. Encode queries through URLSearchParams.
Lists have at most 1000 items (no pagination); `type:GenericFileTemplate`,
`template_type`, `schema_version`, `file_extension`, `description` and `revision`
are available even for recipes of a disabled format plugin. Fetch assignments
separately from paginated [Projects/v1](PROJECT_LIST_AND_RETIREMENT.md).

## Commands, conflicts and retry

`revision:null` creates a new recipe; it never overwrites an existing one. Updates
and deletion require the read/list revision: 64 lowercase hex digits. Changing
the name in the wizard creates a copy (`revision:null`) and preserves the original. The
`create_only` field is not a new-transport parameter. There is no force update.

Operation identifiers have 16–128 ASCII letters, digits, `_` or `-`. Use
`scriptNekoApi.operationId()`; retain the identical command until acknowledgement.

```javascript
const query = new URLSearchParams({name: 'My recipe'});
const current = await scriptNekoApi.request(`/api/v1/recipes/item?${query}`);
const command = {
  operation_id: scriptNekoApi.operationId(), revision: current.revision,
  recipe: {...current.template, description: 'Updated description'}
};
const result = await scriptNekoApi.request('/api/v1/recipes', {json: command});
// After timeout/503, retry command with unchanged operation_id and content.
```

The latest command for a name has a durable receipt in the same file as its data.
An identical retry by the same administrator returns the same revision,
including after restart. Within the same name, different content/identity under the same
ID yields 409. After another
mutation, an old command conflicts; the API does not promise an archive of all
results. Creation-ID history prevents a delayed create from recreating a deleted
recipe. A new explicit create with a new ID may reuse
a deleted name. Random revisions prevent ABA in application writes.

On 409 the UI retains the draft and permits copying it under another name or closing
the form and reading the current version. After an uncertain response it locks
fields and allows exactly the same write to be retried; closure does not cancel the operation.
The form command is not a durable draft across browser reload.
After losing the form, read server state before another write.
Deletion retains its retry command on the current page.

## Format and durability

The service uses active FormatRegistry, validate_recipe and the write-target
validation shared with preview. It preserves unknown author fields and plugin config.
Omitting `sample_content` during update preserves the old sample; null explicitly
removes it, while empty text stores an empty sample. A nonempty sample is parsed before
saving. Validation covers the whole document, not only five visible rows.

RecipeStore belongs to the application instance; the same store supplies ProjectRecipes.
Writes use one atomic file replacement with content fsync. Managed file:

```json
{"storage_version":3,"record":{
  "name":"My recipe","revision":"…","deleted":false,"recipe":{"name":"…"},
  "receipt":{"operation_id":"…","fingerprint":"…"},"creations":["…"]
}}
```

This is an internal storage format, not a recipe to share. Downloaded wizard JSON
and the API's `template` are plain schema_version=2 recipes. Historical
flat `.json` files, `.sample` files and V1/V2 envelopes undergo a one-time
[migration before services start](RECIPE_STORAGE_MIGRATION.md). Runtime reads
only V3 with a catalog-version marker. External filenames are preserved.
New files receive random names. Two identical declared names produce 409;
the runtime registry does not publish a partial damaged catalog.

Delete replaces the file with a tombstone without recipe/sample content. Tombstone/receipt
prevent ambiguous retries and overwriting a newly created object.
An old sidecar stays on disk but is ignored; delete does not guarantee
irreversible erasure (backups can also contain data). Do not manually delete
receipts/tombstones while the server runs. Manual repairs/imports require
a stopped instance and a copy of source data.

## Limits and errors

- Sample: 8 MiB UTF-8 and 8 MiB after recipe encoding; metadata without sample: 64 KiB.
- HTTP envelope: `(8 MiB + 64 KiB) * 6 + 4096`, allowing JSON escaping.
- Storage file: 51 MiB; catalog scan: 64 MiB; 1000 files,
  including tombstones. List result: 2 MiB. Writes do not exceed the list limit.
- Up to 1000 creations of the same name; overflow is explicit, without deleting
  history or silently re-enabling old commands.
- Symlinks/junctions and directory escapes are rejected. The launcher blocks a second
  writing process. This is not a sandbox against an untrusted local process.
- Plugin CPU is not isolated; format plugins are trusted in-process code.
  Atomic replacement does not claim power-failure testing.

400: invalid data/file/diagnostics; 401/403: session/role/CSRF; 404: absent or
deleted; 409: CAS, duplicate name or reused ID; 413: limit; 503: storage,
authorization or unexpected plugin failure. With 503, the write outcome may be
uncertain—repeat the identical command. Private exceptions do not reach clients.
Public FormatError has bounded diagnostics as in RecipePreviews.

## Consumer migration

`/templates/list`, `/templates/get/<name>`, `/templates/save` and
`/templates/delete`, their handlers and legacy rules were removed. No aliases. Lists,
wizard, project configuration and translator use v1. At this checkpoint, on-disk recipes
needed no bulk migration, and DB V12/plugin SDK versions were unchanged.
Evidence: test_recipes.py (local/team), test_recipe_store.py and
test_admin_workflows_ui.cjs browser scenarios, including CAS and lost responses.


M06.3a: the host constructs ProjectRecipes with an explicit project catalog and the
same RecipeStore used by Recipes/v1. A shared store means a shared
lock and plugin-format registry. There is no TemplateManager() or
template_manager import; this changes a private host adapter. Public
Format API, Recipes/v1 and SDK remain unchanged. The adapter no longer exposes
project-status/deletion setters—ProjectsService implements those operations.


## Web-editor keyboard (R02/F05.1)

Neko opens the editor from Global Settings or the project-configuration
Template tab. Local-sample upload uses a native type=button,
with its hidden file input alongside. Enter/Space use native
button behavior. Project/file and name/description/extension labels
are linked to fields through for. Format comes from the sample or saved recipe;
no separate format switch was added to the save step.

When a step transition hides the focused field/button, switchStep
focuses the next step's first visible enabled field. Moving to
save selects the name. Loading data does not move focus from the header
or outside the changed step.

Button save retains focus on the container before disabling. Errors
restore the enabled button only in the same form session and read
revision if the user still focuses the container. An uncertain outcome preserves
pendingCommand and disabled fields; the identical command can be retried or
the window closed. A new form receives neither focus nor messages from an old
write. Receipt/CAS and API-format mechanisms are unchanged.

When entered from project configuration, the parent remains open with
its draft. The shared modal coordinator remembers the parent's button and returns
to it after Escape or save. Global entry closes Global Settings;
exit then returns to its page button.

Recipe-keyboard tests in test_admin_workflows_ui.cjs: dashboard/global
and translator/project at 390/1280, Enter filechooser, manual JSON mapping,
accessible names, Tab, required field without POST, 503 and explicit retry,
saved-recipe read, parent return and late rejection after reopen.
This replaces neither a physical phone picker, screen reader nor keyboard acceptance
of all tree mappings.
