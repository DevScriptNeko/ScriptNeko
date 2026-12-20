# Recipe wizard sources — API v1

Decision: [ADR 0035](../adr/0035-recipe-source-boundary.md).

The wizard reads a raw project sample. It needs no assigned recipe,
neither parses/imports dialogue nor changes entries, TM, history or files.
This also applies to a `draft` project created by ZIP import. It is separate
from FileCatalog and DocumentImports, which serve dialogue work.

## Interface and permissions

[OpenAPI](../../schemas/recipe-sources.openapi.json) is the HTTP contract.
All operations are GET with an active-account session. Guests have no access.

| Operation | Response | Access |
|---|---|---|
| `/api/v1/projects?limit=100&offset=0` | `items` page with `id` and `folder` | Existing ProjectsService; projects visible to the account |
| `/api/v1/projects/{project_id}/recipe-sources` | `{project_id, files: [source_key]}` | Current administrator/project member |
| `/api/v1/projects/{project_id}/recipe-sources/content?source_key=...&encoding=...` | `{project_id, source_key, content, encoding, size, sha256}` | Current administrator/project member |
| `/api/v1/projects/storage-folders` | `{folders: [name]}` | Current administrator |

Project ID: 32 lowercase hex characters. Folder name is a label, not an API selector.
Sample keys are project-relative; build queries through URLSearchParams.
Unknown/repeated parameters are rejected. Current account/membership is checked
before and after I/O; a retired project or revoked access returns no sample. Missing project
and missing membership both yield 404 to avoid exposing another project's catalog.
Missing/inactive account: 401; nonadministrator storage-folders access: 403.

```javascript
const {files} = await scriptNekoApi.request(
  `/api/v1/projects/${project.id}/recipe-sources`);
const query = new URLSearchParams({source_key: files[0], encoding: 'cp1250'});
const sample = await scriptNekoApi.request(
  `/api/v1/projects/${project.id}/recipe-sources/content?${query}`);
// Before changing the form, check opening/selection generation and response ID.
// Retain sample.encoding in the saved recipe config.encoding.
```

## Files, encoding and boundaries

The list includes `.json`, `.xml`, `.xliff`, `.csv`, `.xlsx`, `.xls`, `.ods`, `.txt`, `.sc` (case-insensitive),
including `output`, `output2`, `msg` and other subdirectories.
These are sample formats supported by the current wizard. FormatRegistry declares no
file extensions; adding a parser/plugin does not automatically extend this UI.
Do not use already-assigned recipes to discover samples for a new recipe.

Hidden paths, `.git`, `.svn`, `__pycache__`, links/junctions and
`languages.is_project_metadata` metadata (prompt, glossaries, characters) are skipped.
Direct reads apply the same policy. Traversal, absolute paths,
backslashes, ADS, Windows reserved names and missing keys yield 400.
Only regular files are read, not directories/devices.

Limits: 8 MiB raw sample, 10 000 visited scan items,
32 key levels, 2048 key characters. Overflow yields 413 instead of an incomplete
list or truncated content. There is no pagination; the scan bound includes
skipped items so work cannot grow unbounded.
Storage-name listing is also limited to 10 000 items.

A read opens the file once and obtains a bounded byte snapshot. Decoding
through `formats.Text.decode` is strict. Default UTF-8; UTF-8/16/32 BOM identifies
effective encoding and is stripped from `content`. Without BOM, explicit choices are
UTF-8, cp1250, cp1252, shift_jis, cp932, utf-16-le/be, utf-32-le/be,
iso-8859-1. Decoding failure yields 400 without content. There is no guessing,
`errors=ignore` or encoding judgment based on valid JSON.
An empty sample or syntactically invalid JSON is a valid raw-file read;
the wizard interprets it. An incorrectly selected single-byte encoding
may produce readable but wrong characters—inspect the sample.

`sha256` and `size` describe the same original bytes; `encoding` is effective
encoding after BOM handling. For `.xlsx`, `.xls` and `.ods`, `content` contains
canonical base64 of raw bytes, while `encoding` is `null`; the workbook is not
decoded as text. Do not add `encoding` to its configuration.
Identity, length and mtime are checked before/after reading,
and the path checked again after handle closure. Changes yield 409; GET may be retried.
Windows `fstat` and `stat` differ in ctime meaning, so this
field is not compared between them. We provide no atomic snapshot against a malicious
local process replacing directories/bytes and restoring metadata; the data
directory must be managed by a trusted host account. There is no OS file lock.
Disk/DB errors yield 503 without private paths or exception text.

## Occupied names and interface

`storage-folders` serves only new-project wizard suggestions.

### Mobile sample selection

The host selector retains existing `select#editor-file-list` and full
`source_key` values; themes need no new mandatory elements.
The host adds full-relative-path search and a status showing the selected
file's complete path. Filtering is local, a case-insensitive literal substring,
without further requests or HTML interpretation.

Native-select labels are limited to 32 code points and include their position
in the received list. The number remains unchanged after filtering and distinguishes
shortened labels; it is not file identity. The API always receives
the full key. Long names have shortened middles; their full value appears
in wrapping status or can be found through search. Identical basenames
in different subdirectories also have distinct labels. System presentation of the expanded
list still depends on browser/device.

A matching selection survives filter changes. If it no longer matches, the select
returns to empty rather than automatically choosing another source. No files
and no search matches have separate messages. An empty catalog disables
search/select; a filter without matches stays editable. Changing project
or reopening clears filter, path and old list. A filter change
invalidates an in-flight read like a file change; a late response cannot
replace another sample. Existing list-generation checks remain.

Text is in EN/PL/KO in `static/i18n.js`; behavior is in `static/editor.js`,
appearance in Neko. Mobile step 1 has reduced repeated internal padding,
with controls at least 44 px high and 16 px text.
API/ACL/limit checks are unchanged.

R02/F10 acceptance (30.09.2026): 12 UI scenarios in Chromium/Firefox/WebKit
on Windows (4 × 3 engines), plus 4 dependent existing-wizard scenarios,
all PASS. Corpus: 161 files, empty subdirectory, 320/390/844 px light/dark.
Evidence: `.artifacts/r02-picker-browsers*`, `r02-picker-regression*`, details
in [PROGRESS](../implementation/PROGRESS.md). This is neither native-popup acceptance
on physical iOS/Android nor a 10000-item boundary benchmark.
Unmanaged names, files and links also count as occupied (links are not followed).
They are not exposed to members/guests. Suggestion failure does not
block the form: create/import is authoritative. Project creation
uses `mkdir(exist_ok=False)` and returns 409 for an occupied name without adopting
existing data or leaving a DB record. ZIP import retains
its own create-only publication and same-upload retry acknowledgements.

Dashboard/translator use the same `editor.js` selector.
Entry from the ZIP wizard selects the saved draft ID there; it does not reference
nonexistent elements of a separate form. Changing project/file,
encoding or closing the window invalidates fetching. An old response cannot
change the sample or restore a newer fetch's button. Folder suggestions
have a separate wizard-opening generation. A selected sample saves effective
encoding in the recipe. Since M04ah.1, the same encoding field applies to both sources: a local file uses
[the same decoder through the sample API](RECIPE_PREVIEWS.md).

## Migration and tests

Removed: POST `/projects/list_files`, POST `/projects/read_file`, GET
`/utils/list_project_folders`. No aliases. Integrations move to project IDs
and new DTOs. No DDL or private-file migration; refresh tabs
after deployment to obtain new JS/HTML.

`test_recipe_sources.py` checks local/team HTTP, drafts, current ACL after I/O,
retirement, raw encodings/BOM, limits, paths, collisions, errors and schema.
`test_admin_workflows_ui.cjs` checks both wizard entry points, late reads,
real cp1250 sample import and encoding retention on save.
Fixtures use separate directories/ports; no real projects/APIs are required.


## Keyboard and read retry (R02/F10.1)

Load has stable ID `recipe-load-source` in both Neko templates. The host does not
pick an arbitrary first selector button. Additional
`recipe-retry-projects` and `recipe-retry-files` buttons are created by editor.js using
theme classes and EN/PL/KO translations. They appear after the relevant list fails,
retry only its GET, stay disabled during reading and disappear after success.
There is no need to close the wizard or select another project to try
again. An invalid file-list contract enters the same error state.
Without an available list, the select stays disabled.

Focused-action state is retained through holdActionFocus on step 1.
After fetch failure focus returns to Load; after a failed list retry it stays on
Retry, and after success moves to the relevant select (project for an empty
file list). Opening/list generations and current focus
protect a new workspace from an old response. Selection/encoding changes
or closure still invalidate fetching and unlock the correct button.

Fetching also includes waiting for asynchronous SC/Unity analysis:
Load does not unlock between sample GET and analysis completion.
Parser contracts and encoding choices are unchanged. During step transitions,
form fields take focus priority over sample-navigation
buttons. Duplicate JSON-form construction that detached a newly focused
field was removed. Normal filtering stays local;
the source list has no pagination.

`source keyboard` tests cover both entry points at 390/1280, Tab/ArrowDown/Enter,
503/fetch retry, mapping-field focus, list retries, late error after
moving to another field, and locking during analysis. Existing
161-source, empty-folder, encoding-change and late-response checks still apply.
Native-list and physical-phone-keyboard acceptance remains separate.
