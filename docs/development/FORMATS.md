# Format API 1, languages, and document transfer

Format API 1; original E07/E10/E11.1 update dated 23 September 2026. Formats originated in E05/SQLite V4; the migration registry, not that historical schema number, defines the current database. Decision: [ADR 0006](../adr/0006-formats-and-locales.md). The same contract serves translation, web editing, and exports. Format recipes describe game files; Neko themes describe application appearance. They are separate mechanisms.

## Boundaries and extension

scriptneko.formats provides Unit, Document, Diagnostic, FormatError, FormatAdapter, FormatRegistry. Adapters have api_version=1, unique format_id, parse(raw: bytes, config) -> Document, and render(document, translations, config) -> bytes. They open no files, databases, sessions, or network connections. Each application owns its registry.

Unit has string key/source, optional target/speaker/gender, and order. target=None means no translation; target='' means deliberately empty. Never export through target or source. Document retains original bytes, units, diagnostics, private parser state. Rendering must not mutate the snapshot. Unchanged registry rendering returns identical bytes.

After registry validation, gender is M, F, or unknown. Source m/male and f/female normalize case-insensitively; other text means unknown. Recipes can map custom source values through gender_map. The same units feed the editor, character preview, and AI instructions.

## Plugin-delivered formats — recommended author path

Import Document, Unit, FormatError from scriptneko.sdk. Declare capabilities: ["formats"] and formats: ["my_plugin:single-line"] in the manifest; register in setup(context) through context.register_format(adapter). Data-directory recipes use template_type: "my_plugin:single-line". Do not change host factories, dispatchers, or registries. One plugin may supply providers and formats; service formats is needed only if callbacks also call context.host.formats.

Complete example/tests: [Phrasebook](../../examples/plugins/phrasebook/README.md). Manifest/lifecycle: [SDK](PLUGIN_SDK.md). Host discovery reads declarations before recipes; adapter code loads lazily. Disabled plugins fail explicitly instead of selecting another parser.

## Adapter injection when embedding

This is for application embedders/test fixtures, not ordinary plugin installation:

```python
from scriptneko import create_app
from scriptneko.formats import Document, Unit
from scriptneko.formats.builtins import default_registry

class SingleLine:
    api_version = 1
    format_id = 'example.single-line'

    def parse(self, raw, config):
        return Document(self.format_id, raw, (Unit('line', raw.decode('utf-8')),), None)

    def render(self, document, translations, config):
        return translations.get('line', document.units[0].source).encode('utf-8')

registry = default_registry()
registry.register(SingleLine())
# Use a separate, owned development data directory.
app = create_app(data_dir='development-data', format_registry=registry)
```

Add/assign a recipe in development-data/game_templates/:

```json
{"schema_version":2,"name":"Single line","file_extension":".line",
 "template_type":"example.single-line","config":{}}
```

Internal GenericFileTemplate(recipe, registry=registry) is the compatibility file adapter for extract_texts, extract_editor_units, save_translations, get_progress. It renders completely before fsync/os.replace. ProjectRecipes uses the same registry. MSG directly uses Format API 1: retain Document from registry.parse("msg", raw_bytes, config) and pass changes by Unit.key to registry.render(document, changes, config). Output preserves encoding, commands, line endings; empty changes preserve originals, empty targets are explicit edits. Damaged MSG raises FormatError instead of a misleading empty list.

MSG scans blocks/tag endings in one direction without multiline regex wildcards. It preserves LF line-start anchors, block metadata, boundary tags, speakers, BOM, CRLF. Before Unit creation, budgets are 64 MiB input, 100 000 declared keys, 1 000 000 visible characters per unit, 1 000 000 control tokens per document including unclosed/nested ones. Leading/trailing whitespace outside source text does not consume unit text budgets. Excess returns limit.

Rendering rejects recognized tags, line starts {..., }..., and @KEY, including after CR/CRLF normalization. Text identical to a speaker is changed only in actual dialogue spans. Interior dialogue tags produce msg_controls even if removed tag text occurs in the speaker. The completed result is parsed again under snapshot encoding, verifying key order, expected sources, and speakers. Incomplete translated tags cannot combine with retained boundary tags into new control commands. This is one additional complete-output pass before returning bytes.

M06.1 removed msg_parser, scriptneko.adapters.msg_compat, MsgDialogues, parse_msg_file/reconstruct_msg_file. Do not replace imports with another compatibility layer. Read bytes, use the registry, retain documents, and write rendered results. Creating new MSG files from old dictionary lists is no longer a host contract; importing existing MSG files and preserving unknown commands remain supported.

Manifest/lifecycle registration works since E07. Authors provide import → render → import, empty-target, foreign-data, repeated-render, and error tests.

## Recipes and recognition

[JSON schema](../../schemas/format-recipe.schema.json) and validate_recipe define version 2. schema_version:2 is mandatory; absent/older/future versions fail. Required fields also include name, file_extension, template_type, config. Known options are typed; additional options belong to custom adapters. Parsers validate mandatory format selectors. Web saves validate supplied samples before replacing valid files.

Project templates/API recipe_name refer to the recipe's **name**, not JSON filename/template_type. For Phrasebook use "Phrasebook messages" even if its file is phrasebook.json and adapter phrasebook:messages. Import through public Recipes/v1; see [Author walkthrough](AUTHOR_WALKTHROUGH.md).

### Reading and writing recipes

adapters/recipe_store.py handles HTTP GET/save/delete by exact JSON-internal name. Filenames may differ; new files use recipe-<uuid>.json. Simplified-character/case collisions never overwrite files. Duplicate names across files return 409; the registry cannot publish its catalog until operators resolve them. Make manual changes only while stopped. Lock limits: [ADR 0012](../adr/0012-recipe-file-identity.md).

POST /api/v1/recipes requires operation_id, revision, recipe. revision:null is create-only; update/delete require current revision. Renaming in the wizard copies instead of removing the original. Catalog/retry/migration: [Recipes/v1](RECIPES.md).

Samples validate/publish atomically with recipes, revisions, receipts in storage_version=3 envelopes. Wizard export stays a plain recipe. Omitted samples preserve previous ones; null deletes; empty text stores an empty sample. Plain JSON, V1/V2 envelopes, old sidecars undergo one-time [startup migration](RECIPE_STORAGE_MIGRATION.md). Runtime reads V3 envelopes only. [Definition migration](RECIPE_DEFINITION_MIGRATION.md) also covers queue recipe copies. Delete retains tombstones. Downgrade restores matching code/data backups; older code cannot read storage envelopes.

Plugin recipes in the wizard have JSON-object config and literal samples. Editing retains custom format/metadata/sample; plugin parsers validate at save. Extensions do not cause conversion into built-in JSON/XML recipes. New plugin recipes may arrive by file/API and then be edited in GUI.

registry.identify(raw, recipes) returns **all** matching names/diagnostics. Multiple matches cause ambiguous_recipe; popup selection precedes preview. Approved choice persists with the document for later translator/review reads/export. Older file-list scoring provides initial presentation only for unimported files, not approval of ambiguous imports. Explicit translator template_name still represents caller selection.

| Format | Main options | Guarantees and limits |
|---|---|---|
| JSON | mapping.records/id/sources/targets/target_mode, scoped references, character catalog, filters | Objects, arrays, scalar text, tuples; order/foreign data retained. BOM/newline retained; indentation up to eight characters preserved, larger normalized. Whitespace may change. Duplicate keys/IDs and write collisions fail. |
| XML | base_unit_xpath, id_source, source_path, namespaces | Comments, PI, namespaces, attributes, inline tags retained; lexical syntax may normalize. DTD/ENTITY rejected. write_target=true writes target; historical default writes source. Missing nested target paths are not created. |
| CSV | delimiter, ID/source/target/gender/speaker columns, header, id_mode | Shared quoting parser/writer, multiline cells, foreign columns/order. Prefer separate stable IDs. id_mode=row is explicitly positional. Text-as-ID emits warnings; output aligns positionally only with matching row counts. |
| XLSX, XLS, ODS | sheet, header/first data row, ID/source/target/gender/speaker columns, id_mode | Shared dialogue import/export. Selected text-cell writes preserve other sheets, formulas, file parts. XLS is BIFF8 (Excel 97–2003). [Contract/limits](../v3/SPREADSHEET_FORMATS.md). |
| SC | encoding | Replaces .message text spans, preserving commands/voice/layout. Physical translated newlines fail. |
| Unity text dump | encoding | [n] indexes, 1 string text, quote/newline escaping. Malformed values/missing indexes fail. |
| MSG | encoding | @KEY blocks, preamble, commands, recognized boundary tags. Incomplete blocks, interior controls, injected translated controls need separate adapters. |

CSV enforces budgets while reading, before retaining another record/creating units: 200 000 records including header/empty records; 1 000 000 physical lines; 1 000 000 cells; 16 384 columns; 4 Mi characters per logical record, including multiline cells. Format API limits also apply: 100 000 units, 1 000 000 source/target characters, 64 MiB input/output. The csv library's field limit also remains; adapters never change it globally. Column indexes are 0–16 383; XLS remains 0–255. CSV export checks resulting cell counts/exact encoded bytes including BOM/quoting before extending short rows. Excess raises FormatError limit. Domain-label encodings idna/punycode and aliases fail with encoding because they do not safely stream documents; ordinary text encodings, including UTF-7, remain supported.

### SC/Unity/XML/JSON/CSV sample previews

The wizard sends recipes/sample_content to POST /api/v1/recipes/preview with administrator/CSRF checks. Host import/export adapters produce success, total, and at most five units with key/source/speaker/gender. Built-in XML additionally returns target, target_field (actual write path), and sample_xml: a standalone selected-unit fragment with inherited namespace declarations. The five-unit cap includes fragments. This is endpoint presentation metadata, not an expanded Unit or plugin-adapter requirement.

Built-in JSON adds sample_json (detached selected-record copy), target (null/text, including empty), target_field (full write-location JSON Pointer), record_pointer (full record pointer). Parser references determine filtered import order; five-unit limits include JSON copies. CSV adds sample_csv (copied cell array), target, target_field (zero-based write-column index). Records/keys come from host parsing after skipped header/empty records without ID renumbering. Custom adapters need not implement preview_rows.

Preview creates no recipe/file. Format API limits/validation apply; invalid Unity escapes/missing indexes fail here too. Saved recipe types select parsers independently of extensions, including SC/Unity with .custom. For new samples extensions are hints; unknown-extension Unity dumps are recognized by 1 string text =.

Late recipe/sample reads are ignored after closing, opening another form, selecting another source, or clearing project/file selection. This includes project/file lists. Old downloads cannot enable buttons owned by newer requests. HTTP reads run to completion while clients discard stale results; this is not write-revision control.

Dispatched saves lock fields/buttons until completion, preventing double sends/mid-request edits. Closing **does not cancel** server writes. Late successes/errors neither close subsequent forms nor display messages there. Current-form errors unlock controls, retain data, and allow retry. Commands are conditional/idempotent: create revision:null, update/delete current revision, every command operation_id. Conflicts cannot overwrite others; uncertain replies retry exact frozen commands. Registries refresh after approved recipe publication.

### XML mapping in the wizard

After required fields are supplied, preview text/selected-unit trees come from host parsing. Initial trees for new samples are selection heuristics, not validated recipes. base_unit_xpath, JSON namespace_map, and ID/source/gender/speaker are editable. Parsing supports ElementTree's XPath subset, not full browser XPath. Unsupported expressions fail on the host. Recipe prefixes may differ from file prefixes: URIs define meaning, and equal localName under different namespaces stays distinct.

Trees generate complete parent paths/same-name sibling indexes using recipe prefixes. Inline-tag elements may be selected whole. Attributes can be selected only on the unit; namespaced attributes use @{URI}name. Unknown namespaces require mapping/manual paths. Inline XML previews remain literal adapter-compatible text, never executable HTML.

Field changes debounce preview for 200 ms; responses belong to one configuration/opening. Old results cannot replace new mappings/forms. Next waits for current-sample validation. Parser/namespace errors or zero units clear preview/block progress with retry. Without samples, manual configuration remains possible but unverified. target_path/write_target are exposed. Default write_target=false preserves historical source writes. Target previews show existing translations regardless of switch; write fields indicate source_path or target_path. Empty and absent targets differ. Current XML accepts only canonical selectors; historical aliases convert at installation migration boundaries. Full saves validate on the host; closing cancels no HTTP operation.

With write_target=true, preview verifies target selection/creation for every unit, including beyond the five visible samples. It renders no translations/writes no files; inline/encoding validation occurs during actual rendering. Missing nested targets return target_path and block Next; existing nested paths work. Empty samples prove no write capability.

Missing simple targets may use local names, namespace_map prefixes, or {URI}name. New-element namespace comes from its selector: unprefixed names use namespace_map[""] or no namespace independently of source namespace. Renderers add declarations on new elements; recipe prefixes need not exist in originals. They create neither missing hierarchies nor elements from XPath predicates/expressions. Errors never replace valid output because file adapters publish only complete rendering.

Inline fragments inherit source namespaces/explicit recipe mappings and retain scope after moving, including empty namespaces inside namespaced targets. Tag checks compare namespace/localName and content attributes; xmlns declarations are scope metadata, not attributes requiring lexical identity. Changed tags/attribute values still cause inline_xml. Serialization may add namespace declarations.

### JSON filters and targets in the wizard

Preview/selected trees use host parsing. mapping.required lists required value references: absent/null skips a record, while empty text, false, and zero satisfy presence. mapping.filters compares scalars to distinguish commands/dialogues; booleans are not numbers. Sources/targets are ordered correctly typed alternatives; containers are never stringified/overwritten. No valid alternative plus invalid types produces diagnostics.

target_mode=separate reads separate existing translations; overwrite chooses write location only and does not count original source as saved translation. Without targets, the actually selected source text is written. Parsing freezes locations shown in preview. Advanced controls expose gender/mapping, root/ancestor fields, value filters, character catalogs.

### JSON tree recipes

Built-in JSON uses config.mapping only. records uses literal segments and explicit {"each":true}/{"descendants":true}; fields use RFC 6901 JSON Pointers. Supported records include objects, text maps/arrays, positional rows, nested chapters, separate character catalogs. Values may come from records, root, or exact ancestor levels. Scalar filters separate commands/dialogues.

IDs come from fields, keys, physical paths; prefer stable fields for reordered reimports. Preview shows characters, gender, sources, translations, actual write pointers. Export uses frozen locations without guessing again. It creates no missing containers/array indexes and overwrites no IDs/character metadata. Raw JSON is not parsed by regex. Tree/selector bounds, invalid types, duplicate keys, write collisions produce diagnostics. Full syntax/examples/limits: [JSON recipes](JSON_RECIPES.md).

Storage catalog V4/database V61 explicitly rewrite older flat recipes while preserving dialogue IDs, projects, history, revisions, operation receipts. A prepublication hash journal supports interrupted migration recovery/approved export baselines. Unapplied import previews/queue manifests retain fingerprints and require new previews when recipes change. Current APIs reject legacy JSON options. Pre-V61 project archives convert explicitly after checksum verification. Noncanonical former segments such as index 01 require manual mapping; migration never silently changes meaning.

### CSV columns and wizard compatibility

Columns use indexes even with empty/repeated header names. Saved recipes use their own has_header/delimiter; absent defaults are false/semicolon. New samples start with a header/detected delimiter. Papa Parse only builds the initial column/header list from six records; it does not determine import units. Once mapped, host parsing of the complete sample drives preview/Next, showing at most five units. Header/delimiter changes retain indexes/options; late responses cannot overwrite current forms.

target_column may exceed sample width: renderers extend rows with empty cells. Empty form fields remove the option, restoring text_column writes; they never store null, which remains invalid. Preview distinguishes empty targets, missing columns, existing text, write indexes, import IDs.

id_mode=column uses selected values; id_mode=row uses row:<zero-based-record-index>. Headers/empty records count toward indexes though not units. Quoted-cell newlines create no extra records. Moving rows changes IDs; stable ID columns are preferred. ID/source columns remain required even in row mode under the adapter contract. Parser errors, short required rows, invalid indexes, zero units block Next. Optional fields outside header lists survive reopening; save/preview share a configuration builder. Sample-free edits do not verify compatibility.

Indexes are **zero-based**, independent of header text. speaker_column supplies Unit.speaker/translator/editor; absent/null, empty cells, short rows mean no speaker. gender_column:null explicitly disables gender reads (unknown); **missing** gender_column is invalid. The wizard stores null when no gender is chosen. One-time historical migration explicitly inserts index **1** to preserve former semantics; existing null stays null.

ID/text/target require nonnegative integers; gender/speaker additionally allow null. Booleans, negatives, string indexes fail both recipe validation and direct CSV entry. JSON schema uses the same types. Current recipes use schema 2 while Format API remains 1. Downgrade restores recipes/code together; dropping null would change gender semantics.

Manual recipes without saved samples use numeric CSV indexes and JSON/XML base paths. Editing preserves encoding, gender maps, namespaces, CSV has_header, other adapter options, unknown config keys. Basic fields replace corresponding values. XML accepts only id_source/source_path and rejects former aliases. SC/Unity preserve config when descriptions change. This is not visual editing of every adapter option.

Document limits: 64 MiB, 100 000 units, one million source/target characters. Conditional edits still cap changed entries at 10 000; excess rolls back the full import. Approved operations are not automatically split. Encoding is strict, BOM retained, unrepresentable characters fail. These are text-format contracts, not support for every engine variant.

## Import preview and application

Current HTTP uses session/project ACL and CSRF through DocumentImports/v1; the former folder-based /editor/<folder>/api/import/preview and /api/import/apply routes are historical. See [Document imports](DOCUMENT_IMPORTS.md) for the complete current contract.

1. POST /api/v1/projects/{project_id}/import-plans with document_id or project-relative source_key, optional recipe_name. Response includes success, project_id, plan. Explicit preview can reconsider formerly kept differences.
2. Plans retain ID/document_id/file_key/recipe_name, source/output/recipe hashes, DB revisions, units, and changes new/source_changed/target_changed/missing. Preview may register document identity/plans but changes no dialogues.
3. POST /api/v1/projects/{project_id}/import-plans/{plan_id}/apply with choices mapping **every** changed key to keep or import. Missing keys permit only keep. With changes on both sides, source or target imports the chosen side only.
4. One transaction rechecks actor, URL project, hashes and complete revisions. New sources are adopted. Existing edits use EditService validators, history, translation memory and outbox. Changes to source text, speaker or order require administrator access and an unlocked entry. Changing source text resets the status to untranslated.
5. Identical approved plan/choices return the same acknowledgement. Different choices, changed files/recipes/revisions conflict without partial writes.

Automatic sync accepts only new units. Existing differences return review plans rather than overwrite DB. Baselines retain observed source/output/choices. Unchanged old output cannot overwrite newer DB edits. Sync does not repropose keep; explicit Import may reconsider it. Unchanged pending plans are reused; no changes create no new plan record. id=null means nothing to apply.

HTTP format errors expose diagnostic={code,message,location,severity}; current transport distinguishes invalid format/size according to [Document imports](DOCUMENT_IMPORTS.md). Conditional [EditError](EDITS.md) includes 403/404/409/423. Clients display errors/retain choices pending plan refresh; parser failure never becomes an empty document eligible for overwrite.

## Export and artifact provenance

Current internal runtime.edit_exporter.artifact(project_id, document_id, ...) builds complete documents from source plus one transactional DB-revision snapshot. It checks source agreement/new keys/changed recipes and returns bytes, IDs, path, hashes, key → ID/revision maps. export_artifacts retains ID/provenance; identical bytes share `<data-dir>/exports/<document-id>/blob-<output_hash>.<extension>`.

This is a retention cache: at most two new blobs per document while protecting current projection. Public downloads use detached bytes; internal paths may disappear at subsequent publication. Default installation budgets: 4 GiB/20 000 files; project: 1 GiB/10 000 files; free-space reserve: 128 MiB. Old/unrecognized/changed files count toward budgets but are not deleted by this retention. [Project exports](PROJECT_EXPORTS.md) defines policy/metadata. Historical DB keys missing from source are not recreated. ZIP files have separate snapshots; a ZIP promises no single instant project-wide transactional snapshot.

Automatic post-edit projection changes selected entries in existing output while preserving other output values. Up to 25 document events in a delivery group combine into one render. [Edits](EDITS.md) defines acknowledgements and errors. Artifact revision maps describe DB-derived values. Each stamp records whether the artifact was built for local output. The first stamp of a partial write also records the base file hash. Rebuilding the document around a newly translated key validates and records every newly included row. Unreviewed additions block that write. Historical text-as-ID CSVs use source and full DB entries for complete projection. Full export always uses DB texts. See [reimport and history checks](DOCUMENT_IMPORTS.md#reimporting-generated-output).

If output is missing, automatic projection rebuilds the complete document from saved DB entries even when one dialogue triggered it. Deliberate empty targets remain empty; only null falls back to source. Revision maps then include all reconstructed entries. Validation covers the complete reconstructed source: unapproved text changes/new keys block publication. Historical entries removed from source are not resurrected; the currently edited entry's missing key remains missing_source. On failure, translations stay in DB; outbox retries export after conflict resolution without translating again/adding history.

No file-deletion watcher exists: the next text write or pending-projection retry triggers reconstruction. This changes neither ZIP output file lists nor existing projections with external edits. Regressions: test_document_transfers covers lost output, empty targets, artifact revisions, ZIP, changed/new/missing keys, retry; test_jobs covers reconstruction after job completion without new provider calls.

Rendering/file-change checks precede atomic replacement. Write failure cannot destroy previous valid output; outbox retries projection. Artifacts may exist even when output publication fails. Metadata failures may leave orphan artifacts, never partial output. Editor ZIP downloads fail on document errors instead of silently skipping them. Legacy-output downloads refresh imported documents from DB; unimported extras remain ordinary archive files.

One process owns the data directory. External programs may change files between final checks/replace; SQLite and independent file editors are not one transaction. Blob retention follows these budgets and removes neither metadata history nor sync plans.

## Languages, presets, migration

Projects have source_locale, target_locale, prompt_mode. Projects API 1.1 [OpenAPI](../../schemas/projects.openapi.json) includes PATCH /api/v1/projects/<id>/languages. Locales are validated tags such as en/de/ja-JP, normalized on save, never automatically inferred from text. After first-entry import the pair is fixed; other pairs require separate projects, preserving translations/history/AI-request meaning.

- default inherits the global project-default prompt.
- custom uses a nonempty project game/style prompt.

New projects/wizards start default. Manually chosen prompts/presets become custom. Host technical instructions/actual language-pair contracts remain separate; invalid responses fail. Live Test uses drafts without file/project-setting changes. TranslationRequest/events carry languages through optional fields appended to the old DTO. TM/glossary keys include project/language pair.

Explicit project import/CSV migration uses glossary.csv for en→pl, glossary.<source>.<target>.csv for other pairs. Scanners exclude those from dialogues. Active glossary is SQLite v2, not these files; see [Context migration](CONTEXT_MIGRATION.md). Browser/PiP expose target lang; native spellcheck requests that language's dictionary and reports missing Windows dictionaries.

V4 retains IDs, usage counts, authors, notes, former prompts. Old TM/glossary tables remain legacy_translation_memory_v3/legacy_glossary_v3; active tables add language pairs. Migration has transactional rollback/replay. projects.json remains a retained compatibility copy. Back up/test copies under [Projects](PROJECTS.md). Downgrade restores compatible code/data instead of running V3 against V4. E05 did not migrate the active private installation.

Current sample preview/decoding, limits, and repeated administrator ACL are defined by [Recipe previews](RECIPE_PREVIEWS.md). Public FormatError diagnostics must contain no secrets. Recipes/v1 catalog/CAS/retry/former-route migration: [Recipes](RECIPES.md).
