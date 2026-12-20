# Project configuration in V3

The project Settings page uses `ScriptNekoProjectConfiguration` and the existing
`/api/v1/projects/<project-id>/configuration` resource. It does not launch a
hidden dashboard configuration dialog or create a second configuration API.
Global provider credentials, saved instruction presets and installation options
remain in global Settings. Project roles and the configuration's write policy
continue to be enforced by their canonical services.

## Draft and command ownership

The command owner stores the snapshot, its configuration revision, an editable
draft and at most one pending command. A command contains only the documented
configuration fields and the captured revision. The glossary has its own
resource and is not copied into this command.

Language tags use the same syntax as the backend's `LanguagePair`:
`[A-Za-z]{2,8}(?:-[A-Za-z0-9]{1,8})*`. The legacy English-to-Polish instruction
preset requires that exact language pair after canonical normalization. Invalid
form text remains an editable draft; saving it publishes no pending command and
sends no request. Correcting the form enables an ordinary save against its
original revision.

Uncertain responses retain the exact pending command for explicit retry. A
concurrent save cannot replace a newer draft or silently adopt another revision.
Explicit reload discards a draft only after a successful authorized read. Page
suspension aborts obsolete reads and invalidates presentation; it does not repeat
a write or pretend that an unknown result succeeded.

## Preset availability

Every Settings activation fetches and validates the current global preset
catalog. The chooser and Apply button stay disabled while the read is pending,
failed or obsolete. The catalog must contain at most 100 records, each with
exactly `id`, `name` and `prompt`, valid Unicode, the canonical field limits and
unique nonempty IDs. A failed catalog does not erase the project's instruction.
Opening Settings again performs a fresh read.

DOM option values describe their source without colliding with arbitrary API
IDs:

| Option | DOM value |
| --- | --- |
| No selection | empty string |
| Installation instructions | `global:instructions` |
| Saved preset | `preset:<canonical-preset-id>` |

The API still stores the unchanged canonical preset ID. For example, the valid
ID `__global__` is represented by `preset:__global__`; it never aliases the
installation instruction option. Applying either source changes the local
project draft after confirmation. Saving that draft uses the project
configuration revision.

## Character CSV

The configuration panel receives the bundled Papa Parse parser through its
required `parseCsv` port. `parseCharacterCsv()` tests comma and semicolon
dialects with that parser and accepts only an unambiguous parse containing
exactly three string fields per row: name, gender and description. An optional
first-row name/gender header is supported. Gender is normalized to `M`, `F` or
`N`; an empty name represents the narrator.

UTF-8, an optional BOM, quoted delimiters, escaped quotes and multiline Unicode
fields are supported. Newlines become LF, as in the editable text fields. The
import rejects parser errors, ambiguous delimiters, invalid genders, invalid
Unicode, files above 4 MiB, fields above 100000 characters and combined character
lists above 10000 rows.

File selection is not itself a configuration edit. The importer stages and
validates the whole file before appending any character, then publishes one
draft change. A newer form edit or a changed page generation cancels the old
read's presentation. Importing a CSV sends no configuration PATCH; the explicit
Save action commits the resulting draft through the same CAS owner. CSV export
quotes all fields and escapes embedded quotes.

## Keyboard operations and lifecycle

Save, Reload, sample loading and sample translation may disable their launchers
while a request is running. The panel restores a surviving launcher only for the
current page generation and only when disabling it left focus on the document
body. It preserves focus deliberately moved to another field, another project
tab, or another page. Sample translation also checks its own preview generation
and never automatically retries a provider call after an uncertain response.

Focused tests are in `test_project_configuration_client.cjs`,
`test_project_character_csv.cjs`, and `test_v3_configuration_ui.cjs`. The project
Settings, global presets and translation-preview browser suites cover their
actual page controls and keyboard behavior. Test counts and acceptance evidence
are recorded separately from this contract.
