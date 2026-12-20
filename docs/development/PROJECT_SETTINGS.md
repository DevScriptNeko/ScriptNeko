# Project settings in V3

Project configuration is a full Settings screen in the editor workspace.
A project card opens it at `/editor/<folder>/?project_id=<id>#settings`;
the folder describes storage location and the captured ID identifies the owner. Link-binding
details: [PROJECT_LINKS](../v3/PROJECT_LINKS.md).

The `static/project-configuration.js` controller uses existing
GET/PATCH `/api/v1/projects/{project_id}/configuration`, GET `/{id}/sample`
and POST `/{id}/translation-previews`. The form host is
`@host/runtime/project-configuration.html`. The theme owns markup/style,
not another read/write implementation. There is no separate
project configurator in the dashboard or translator page.

## Draft, read and write ownership

`ScriptNekoProjectConfiguration` has one CAS-command owner. Snapshot,
draft and unresolved write belong to a durable project ID. Each opening
has its own generation; leaving the tab invalidates and aborts old reads.
The form waits for authorized configuration and parser-catalog reads.
A failure retains values plus a message and explicit Reload button.

A write captures configuration and revision. One in-flight command blocks
duplicates. A newer draft entered before acknowledgement is not replaced.
A conflict or lost response preserves the original command for explicit
retry. There is no automatic PATCH or baseline-revision change merely from
refreshing. Explicit reload discards the draft only after a successful fresh read.
Draft and command are stored in browser storage bound to account,
installation and project. Changing tabs or reloading the page does not assign
a new owner to an unresolved command.

Languages pass `LanguagePair`-compatible validation before command publication.
An invalid tag remains an editable draft without a server request.
`prompt_mode=default` inherits the default project prompt; `custom` uses
custom game/style instructions. The global technical instruction and host contract
are always separate. The preset catalog is validated and must be available
before selection; its failure does not remove project instructions.
UI contract and required ports: [PROJECT_CONFIGURATION V3](../v3/PROJECT_CONFIGURATION.md),
[controller types](../project-configuration.d.ts).

## Glossary, characters and CSV

The glossary is a separate screen/aggregate with its own revision. Configuration saves
do not submit its draft. CSV/JSON import/export, pagination and selecting
replace or append belong to `static/editor-glossary.js` and the
Glossary/v1 client. Contract: [GLOSSARY](GLOSSARY.md).

Characters belong to project configuration. Fields use `.value`, labels
use `textContent`; quotation marks, apostrophes and HTML fragments remain text.
An empty name means the narrator. CSV import uses existing Papa Parse
through an explicit port and accepts three unambiguous columns: name/gender/description.
It supports comma/semicolon separators, quoted separators, multiline text and UTF-8.
The whole file is validated before rows are appended to the local draft.
A newer form edit or generation change prevents appending an old file.
Import does not save automatically; export changes neither draft nor database.

## Sample and model call

A sample comes from the project format, with an optional key or random selection.
Reading a new sample removes the previous one and blocks translation until valid
source is available. The controller rejects older read results. The model uses instructions,
languages and provider selected in the current form plus saved character/glossary
context. The result is a local preview; it does not save dialogue.

A provider call is not a command with a durable receipt. It is not automatically
retried after error, and closing the view does not prove cancellation of costs.
Changing a field, sample or view invalidates display of a late response.
Full contract: [TRANSLATION_PREVIEWS](TRANSLATION_PREVIEWS.md).

## Wizard and other settings

The new-project wizard remains a real dialog. It saves configuration
atomically before activation through finalize v1; failure leaves the project as draft.
The wizard/parser editor retain shared recipe-selection and canonical-configuration
reading functions. Creation/retry lifecycle: [PROJECT_IMPORTS](PROJECT_IMPORTS.md).

Members/roles, project features, guest access, avatars, file groups,
replacements and description remain in their Settings-screen sections and separate
resources. A member can read permitted configuration; writes and administrative
controls still require current permissions checked by the backend.

## Tests and appearance documentation

`test_project_settings_ui.cjs`, `test_v3_configuration_ui.cjs` and
`test_translation_previews_ui.cjs` use real V3 screens.
They check CAS, drafts, late responses, CSV, samples and keyboard; model calls
are local stubs without paid APIs. Acceptance results are in
[ACCEPTANCE](../v3/ACCEPTANCE.md), not historical popup descriptions.

Appearance authors preserve the current DOM contract and host includes. Workspace
panels are not modals and do not block focus or scrolling like popups.
Appearance-package API, DOM, SDK and database schema are versioned independently.
Current rules: [APPEARANCE](../APPEARANCE.md),
[configuration backend](PROJECT_CONFIGURATION.md).
