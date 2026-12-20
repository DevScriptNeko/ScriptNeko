# Format editor and project wizard

The 8 October 2026 redesign used recorded UX recommendations; later changes separated basics/files and refined the layout on 19 and 27 October. Home/standalone Translator share appearance/neko/recipe-editor.html and project-wizard.html. Controllers remain static/editor.js, script2.js and wizard-drafts.js.

## Format editor

Stages are sample, mapping, review/save. From 761 px, source structure occupies the left column; fields/preview stack on the right. Each pane scrolls independently. Up to 760 px, Structure/Fields/Preview buttons switch panes. Selecting a field opens source structure and returns to fields after choosing its value. Pane headings/command footer stay visible.

Sample info/change belongs in the left pane, not a full-width extra toolbar. Laptop JSON/XML mappings use horizontal labels/34 px controls. Translation destination/advanced sections collapse; a configured target opens its section and form rebuild preserves state. Mobile retains larger touch controls.

CSV left pane contains delimiter/header/encoding and real cells. XLSX/XLS/ODS show sheet list/header/data-start options and paginated source rows. ID/text/speaker/gender columns can be selected from dropdowns or table. Per-sheet working mappings are retained, but one exact sheet is saved per recipe. A target column need not exist yet. [Spreadsheet contract](SPREADSHEET_FORMATS.md).

Separate required ID/text, optional speaker fields, target storage and advanced parser options. SC/Unity auto-map; plugin parsers retain JSON config. Preserve JSON/XML/CSV options and fallback/target order. Preview shows up to five actual units; selecting a number changes dialogue/structure without another request. Expandable details retain full source/current target/destination. Refresh uses parsed output and offers retry after errors. Text is literal. Desktop truncates visually but retains DOM/title/details; mobile wraps with 44 px row controls. Acceptance requires four primary fields and five preview rows simultaneously at 1366×768/1280×720/1440×900 in both themes.

DOM2 schema defines semantic sections/buttons/preview dd/command footer. Panes create no parallel mapping state. Existing draft journal, revision and retry identity remain format-controller-owned.

## Standard project wizard

Manual mode is default. Stages: basics(name/languages/mode; generated folder), files(unified folder/ZIP/files/installed-game discovery/expert import), formats(omitted for graphics-only or an exact confirmed native profile with generated recipes), glossary(manual/atomic CSV), conditional character mapping, review/access. Optional enrichment follows glossary. AI adds character, provider and prompt stages. Experimental automation has additional policy in [Madman](../en/features/madman.md).

Searchable source/target languages default en→pl and persist independently of provider. [Languages](../development/LANGUAGES.md) defines variants/source_language/target_language variables. Standard creation requires no API key/characters/prompt and starts no translation. Manual finalization clears provider/prompt even if a draft previously had AI data. One global Translation→AI providers panel owns keys/models.

Persist named stage start/files/formats/glossary/enrichment/characters/mapping/ai/prompt/review, not visible numbers. Mapping is conditional on characters; manual mode can map imported characters. Display numbering follows the current route, so adding a screen cannot misplace resumed drafts.

Default access is private, always including installation administrators. Selected people require active accounts with translator/editor/proofreader roles, not guest access. Existing `PUT /api/v1/projects/{id}/members/{user_id}/roles` changes membership/roles; empty roles revoke. Read/verify results before finalization; partial assignment can be safely retried.

## Draft recovery and integration

Installation/account-scoped version 11 journal stores stage, mode, access, selected people, link expiry/tunnel choice, import identity and immutable finalization intent, never link secrets. Canonical source_locale/target_locale freeze with configuration revision. Isolated plugin drafts and previous automatic name/prompt suggestions are included. speakerReview is null or exactly nonempty unique recipeNames plus 64-character sourceRevision. Mappings are canonical characters[].speakers, never duplicated plugin state. Mapping requires project/characters; finalization intent is written only at review. Start/files may precede a project; splitting import changes no cancellation/retry protocol.

Versions 1–10 migrate one way after strict original-field/step validation. Old numerical stages map using their old manual/AI route. Character drafts beyond formats may return for required mapping review. Canonical IDs/named stages/local collections survive. Versions 1–2 lacked canonical characters: conversion assigns IDs and requires explicit server configuration review. Old link preferences gain defaults with tunnel off and never select link access automatically.

No pre-version 8 finalization intent auto-replays. Recover editable text/collections, inspect current configuration and issue a new command deliberately. Uploaded old drafts read server language pair while preserving unsaved prompt/context/original CAS. Read failure retains old evidence. Reading migration does not rewrite storage; the next explicit save writes version 11 without step aliases. Version 10 gains the explicit assisted-automation default without starting work. Old start with projectId/uploadIntent/native game selection becomes files, keeping original intent/source data. Reads do not import/rewrite the old journal. Returning from files to basics retains confirmed import.

Recovered drafts grant no access and do not select AI. Uncertain ordinary import needs identical bytes/paths/name/folder/dialogue-graphics scope/initial languages. SHA-256 identifies ZIP or canonical file set; retry uses original upload_id. Confirmed pre-publication 400/413 rejection unlocks new source choice. Network/uncertain responses retain identity. Native import retains its own immutable selection/protocol.

Finalization conditionally saves config, reconciles access and invokes the existing finalization command. Lost config ACK is recognized by reading all intended fields. Changed server data requires explicit conflict resolution, never automatic new-revision overwrite. Uncertain commands block incompatible form edits. Delete draft only after confirmed finalization.

Selected people/account creation use a nested searchable role dialog while the main dialog stays inert at its scroll position. Link access offers 7/30/90 days and optional enabled Quick Tunnel. Generate only after project finalization; result exposes copy/expiry and independent tunnel retry. Token exists only in open-result memory; API cannot recover it. Lost ACK needs explicit rotation. Retrying tunnel neither recreates project nor token. Later manage/revoke links under project access.

VNDB Companion mounts ID/URL in wizard.enrichment after glossary; existing draft/sources are reused, not a second project. Defaults select characters/aliases/full descriptions/available images/context/glossary suggestions, including spoilers, with editable choices. Continue uses the same atomic enrichment and rereads canonical data, preserving custom glossary. Suggested initial prompt is editable and costs no AI call; manual name/instructions win. host.wizard keeps preparation in the shared draft and blocks continuation for uncertain writes. wizard.enrichment requires SDK 2.18. [VNDB](../../plugins/integrations/vndb/README.md).

## Character mapping

After formats, [speaker discovery](../development/SPEAKER_DISCOVERY.md) reads original files without publishing editor documents or another VNDB request. The view shows portraits, exact labels, dialogue counts/examples and connecting lines. Mouse/touch/keyboard can bind multiple labels to one character, unbind or leave unmapped. Exact matching uses unambiguous names/aliases, never dialogue fragments.

Explicit empty-string narrator can be mapped; missing speaker is different and creates no fake narrator. File-read errors require explicit acknowledgement. Rediscovery preserves existing/out-of-result labels. Before leaving/finalizing, validate sources/format revision. Changes require another review; config conflict never overwrites another administrator. Conditional PATCH updates canonical mappings/draft revision.

## Verification

Synthetic fixtures cover light/dark, desktop/320/390 px, mappings, writes/retries, manual/AI routes and actual permissions. Historical 8 October acceptance is not evidence for later redesigns. `pnpm test:wizard:redesign` checks separated basics/files, resume and layout; artifacts use .artifacts/wizard-redesign-ui/playwright. Original commands/screenshots remain archived.
