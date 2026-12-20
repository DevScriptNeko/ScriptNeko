# JSON import audit and adversarial fixture matrix

Audit date: 2026-10-14. Repository: ScriptNeko V3. All samples are invented; no
project data, model calls, network access or live database writes are involved.

Current reading, 27 October 2026: baseline findings, test totals and deployment
observations below are dated evidence. The structural `config.mapping` contract
remains in the JSON adapter and public recipe schema; it does not infer arbitrary
game semantics. References to the running installation's version describe the
14 October deployment, rather than its current schema or package state.

## Goal

A user should be able to describe where dialogue text, character identity and
gender live in an unfamiliar JSON document. Import must preserve game commands,
unselected branches, source text when a separate target exists, and the original
order. A recipe must produce a reversible write location for every imported unit.

Supporting every possible JSON *syntax tree* is different from inferring every
game's *meaning*. The latter cannot be guaranteed. A nested object may contain
dialogue, a filename, a script or a checksum; the application should show exact
examples and extraction counts and require a deliberate mapping rather than
translate every string automatically.

## Baseline findings

Before this implementation, `JsonFormat` supported direct object records inside one object or
array. A dotted `text_path` traverses fixed object keys and numeric array indexes.
Source, target, speaker and gender fields are literal keys in each record.
`__key_id` uses the selected dictionary key or array index as the dialogue ID.

Good existing properties:

- Strict JSON parsing rejects duplicate object members and nonfinite numbers.
- Translation keys not present in the snapshot are rejected.
- Rendering no changes returns the original bytes, including a BOM and whitespace.
- Rendering changes copies the tree and preserves every value outside the
  selected target locations. Lexical whitespace is reserialized after edits.
- Separate source and target fields, fallback fields, gender normalization,
  explicit empty translations and detached preview rows already work.

Gaps found by executing the samples below:

- Scalar strings and tuple records are skipped, often producing zero units
  without a diagnostic identifying the unsupported structure.
- A wildcard cannot select records across chapter arrays or event trees.
- Nested record fields are interpreted as literal keys, so `actor.name` does not
  read the nested character name.
- Dotted container keys cannot be addressed unambiguously.
- Character references are imported as catalog IDs (`c1`, `c2`), not joined with
  catalog names or genders.
- Locale maps cannot select `text.en` and write `text.pl` as nested values.
- Embedded speaker metadata remains part of the dialogue text; no bounded
  metadata extraction transform exists.
- An empty dictionary key is silently omitted because the resulting ID is empty.
- Unit IDs repeated in different chapters need a qualified identity or a stable
  location-based identity. Their local ID alone is insufficient.

These are observed baseline results, not intentional assertions to preserve
limitations. The new structural mapping should close them while keeping the
existing safety and round-trip properties.

## Fixture matrix

Directory: `tests/fixtures/json_recipes/`.

| Fixture | Shape / important detail | Executed baseline result | Required behavior |
| --- | --- | --- | --- |
| `flat_records.json` | Dictionary of records, source/target, voice and timing | 2 units; source/target/gender preserved | Keep supported; edit target only |
| `root_records.json` | Root record array, numeric ID `0`, markup, newline | 3 units in original order | Keep supported; canonical identity must retain `0` |
| `nested_fixed_container.json` | One fixed chapter array selected through numeric index | 2 units; other chapter untouched | Keep supported; exact nested selection |
| `literal_keys.json` | IDs and literal field keys containing `.`, `/`, `~`, `*`, Unicode, leading zeroes and empty ID | Punctuation works in direct fields/IDs; empty ID omitted | Unambiguous literal paths and fallback location identity |
| `fallback_and_empty.json` | Missing/null/empty fields, false/zero required-field values, target priority | 4 selected units; explicit empty targets survive | Document null policy; never confuse `false`/`0` with absence |
| `mixed_commands.json` | Dialogue, choice, audio, background, script, null | 2 units; commands and null preserved | Filter deliberately; never translate scripts or asset names |
| `object_strings.json` | Dictionary of raw dialogue strings | 0 units | Scalar value records with dictionary-key identity |
| `list_strings.json` | Array of raw dialogue strings, intentional empty line | 0 units | Scalar value records with stable location identity |
| `chapter_events.json` | Two chapters, repeated local ID `1`, mixed events | Fixed `chapters` selects 0; wildcard path errors | Repeated structural selection; unique qualified/path IDs |
| `deep_record_fields.json` | Nested ID, nested source/target, nested speaker/gender | 0 units with dotted nested field selectors | Independent safe paths for each logical field |
| `tuple_rows.json` | Positional array records with 6 columns | 0 units | Index-based source/target/speaker/gender; preserve other columns |
| `catalog_join.json` | Dialogue actor IDs reference a separate character dictionary | 3 units; speakers are `c1`, `c2`, null | Declarative bounded lookup; no code execution |
| `locale_maps.json` | Text keyed by `en`/`ja`/`pl`, one target absent | Nested path selects 0; whole object fails string validation | Read chosen locale; create only declared target leaf |
| `unusual_container_keys.json` | Container keys contain `.`, `/`, `~` | Dotted selector errors | Explicit path tokens or escaped JSON Pointer |
| `regex_speaker.json` | `[Karen\|F] Hello…` embeds speaker/gender before source | 2 units; no speaker; prefix remains in text | Optional controlled per-string extraction with safe render template |
| `wrong_text_types.json` | Number, boolean, object and array selected as source | Each rejected as non-string | Useful location/type diagnostic; never stringify game structures |
| `duplicate_ids.json` | Same explicit ID twice in one selected container | Rejected | Fail ambiguous identity or choose explicit location-ID recipe |
| `duplicate_member.invalid.json` | JSON object repeats a member name | Rejected | Reject rather than lose one original value |
| `nonfinite.invalid.json` | `NaN` used as game metadata | Rejected | Strict JSON; explain malformed input without overwriting |
| `inherited_speaker.json` | Speaker/gender inherited from the chapter above an array | Not representable | Explicit ancestor reference and exact parent depth |
| `recursive_events.json` | Dialogue records at different depths alongside metadata text | Not representable | Bounded recursive selection with typed filters |
| `typed_filters.json` | Boolean false, numeric zero, string false, null and missing | No value-equality filter | Keep JSON scalar types distinct and missing separate from null |

## Recommended structural contract

Use one declarative JSON mapping model. Parse the JSON first, then select nodes.
Do not use regular expressions against raw JSON to locate or replace records.
Raw JSON regexes cannot safely account for escaped quotes, nesting, repeated
field names or identical text in metadata.

The mapping should express:

1. **Record selection:** literal object-key/array-index tokens plus an explicit
   wildcard token. A literal `*` key must remain distinguishable from a wildcard.
2. **Value location:** source, target, speaker, gender and optional explicit ID
   resolved relative to each selected record. Scalar record values require an
   explicit self selector rather than implicit coercion.
3. **Identity:** explicit stable ID if unique, otherwise the canonical escaped
   location of the selected source/record. Repeated IDs should never merge rows.
4. **Lookup:** an explicit character catalog, reference field and bounded
   catalog identity/name/gender selectors. Unknown references must appear in the
   preview; they must not be guessed or silently assign another character.
5. **Filtering:** typed equality and field presence, ideally with a visible
   preview of skipped commands. Filtering must not execute Python/JavaScript.
6. **Writing:** preserve the selected source unless the recipe explicitly writes
   in place. Missing targets may create the declared leaf; traversal must not
   replace an existing scalar or manufacture unrelated branches silently.
7. **Preview:** show original source location, resulting ID, source, target,
   speaker, gender, total selected rows and diagnostics. Zero extraction should
   have an actionable explanation and must not look like a successful import.

A restricted string transform can optionally extract a dialogue/speaker/gender
from a single already-selected text value. Capture groups should be named and
the write template explicit so voice markers and tags survive a round trip.
Any regex engine must enforce time/size bounds; accepting catastrophic regexes
in a server process would create a denial-of-service path. Existing dedicated
format adapters remain the appropriate extension for executable or exceptionally
complex game formats.

## Acceptance criteria

- Parse → edit → render → parse returns the intended translated text, speaker,
  normalized gender, identity and order for every supported matrix scenario.
- The decoded output tree is exactly the original tree with only declared target
  leaves changed. The test expectations must not derive edit paths from adapter
  internals, otherwise the test would repeat a faulty mapping.
- A parse/render cycle with no translations returns the original bytes.
- Punctuation, empty keys, numeric-looking keys and Unicode do not collide.
- Each imported unit points to one deterministic, writable leaf.
- Duplicate keys, ambiguous identities, malformed JSON and non-string selected
  text fail with location-aware diagnostics; previous good output stays intact.
- Existing file-size, text-size and unit-count limits remain enforced. Traversal,
  candidate counts, path length/depth, lookup sizes and transforms need their own
  bounds before creating an unbounded intermediate tree or preview response.
- Schema validation, parser validation, preview, importer and exporter use the
  same contract. UI-only support is insufficient.

## Executed checks

Command:

```powershell
.venv/Scripts/python.exe -m unittest discover -s tests -p test_json_recipe_matrix.py -v
```

Baseline result: **9 tests passed**. They cover six valid record layouts, exact
metadata preservation, invalid text types, unsafe/ambiguous JSON rejection and
preview detachment. Unsupported fixtures above were inspected using an offline
probe and recorded without adding expected-failure tests that would normalize
missing functionality.

## Implemented structural mapping acceptance

The single runtime contract is now `config.mapping`. Records use explicit typed
selector tokens; reads use scoped RFC 6901 pointers, and writes freeze one exact
destination per imported unit. Recipe `schema_version` stays 2; historical
installed flat JSON configs are adopted by an explicit storage/database
migration rather than a parallel parser path.

The matrix now contains **22 fixture files**, plus generated synthetic trees.
The canonical matrix command above passes **27 tests**, including **40 seeded
generated layouts** with varied Unicode/empty/punctuation keys and nesting.

Verified support:

- Root records, arrays/dictionaries of records or strings, and a single root
  string or record.
- Fixed nested paths, every chapter/event array, recursive selection and typed
  filters distinguishing boolean false, zero, text false, explicit null and
  missing values.
- Positional tuples, nested ID/text/speaker/gender fields, exact ancestor reads,
  and root-scoped metadata.
- Character catalog joins, original and translated locale maps, and creation of
  a missing target leaf inside an existing parent object.
- Separate source/target fields, concrete fallback write locations, empty and
  null targets, repeated local IDs using path identity, escaped slash/tilde
  fields, literal wildcard keys, empty dictionary keys and Unicode.
- Exact decoded-tree preservation outside declared targets, unchanged-source
  preservation where targets are separate, byte-identical no-change rendering,
  detached previews, and absolute actual write paths in preview.
- Strict rejection of duplicate object members, duplicate explicit dialogue IDs,
  nonfinite numbers and non-string selected text; no coercion into dialogue.
- Unicode translations and unknown Unicode metadata survive JSON export even
  under a legacy ASCII codec by using JSON escapes when the codec requires it.
- Explicit empty speaker values keep narrator identity and are distinct from
  missing/null speakers, including after translated export and reimport.

The previous silent omission cases for string maps, arrays, tuples, nested fields
and locale maps now have working declarative recipes. Embedded metadata such as
`[Karen|F] Hello!` can be imported intact but does not imply a generic regex
transform; a dedicated bounded Format API plugin is the appropriate extension
when those markers must be parsed and reconstructed.

The developer guide is `docs/development/JSON_RECIPES.md`. It documents examples,
scope/escaping/identity rules, safe writing, traversal limits and honest limits:
malformed JSON cannot be repaired by a recipe, JSON Lines is a different format,
and location IDs in arrays change when an upstream game reorders records.

## Semantic adoption checks

A write destination must not be confused with an existing saved translation.
Canonical `mapping.target_mode` makes this explicit: `separate` imports an actual
translation field, while `overwrite` keeps `Unit.target` null even when its write
leaf already contains the original dialogue. Omitted mode chooses separate only
when a nonempty target list exists; otherwise it writes the selected source.

`tests/test_json_recipe_migration_matrix.py` passes **6 additional tests** over
**37 scenarios**. They independently verify the old flat recipe's source and
target semantics, not just converted JSON shape or hashes:

- Source-only files import with **zero completed translations**. Enabling
  `skip_existing_targets` does not remove original dialogue text from AI input.
- A source fallback does not change the historical primary write destination.
  Missing, null and empty primary fields are handled separately.
- The 25 combinations of missing/null/empty/nonempty/whitespace target fields
  preserve priority, existing translations, imported progress and skip behavior.
- Numeric nested selectors, required false/zero values, literal slash/tilde/dot
  fields and Unicode speaker metadata remain unchanged.
- Empty target options still mean overwrite; export alters only the declared
  original text leaf and preserves every unrelated JSON value.

The tests use synthetic bytes and temporary files. They do not write live project
data or call translation providers.


## Application and deployment acceptance — 2026-10-14

`tests/test_json_recipe_import.py` passes three full application scenarios:
real recipe commands, reviewed import and exact retries, database entries and
frozen source-gender evidence, editing, exported files, and rejection before
partial import. It includes nested character catalogs and heterogeneous
string/object/tuple records. Test data lives only in disposable installations.

Validation also covered 42 mapping/fuzz tests (150 deterministic variations),
27 fixture-matrix tests (22 fixture files and 40 generated layouts), six semantic
migration-matrix tests, six V61 persistence tests, and existing related format,
recipe, API, transfer, security and UI tests. The related API batch had 134
passing cases and two Windows-specific linked-path skips after focused repairs.
The separate 50-case service/package/security subset passed after correcting a
stale `is_active` assertion, bounding the tiny capture fixture's transfer limits,
and installing the project's declared `xlwt==1.3.0` development dependency.
Production transfer limits and disk-space safeguards were retained. Failed cases
were rerun individually; the large API batch was not repeated.

GUI acceptance covered eight new cases plus eleven existing format-editor cases
and 23 relevant admin recipe/preview cases, including keyboard navigation,
late responses, quoted/newline keys, saving/reopening, overwrite semantics,
1366/390/320 px and both themes. TypeScript boundaries and generated schema-copy
checks pass. `tools/sync_recipe_schemas.py --check` verifies OpenAPI copies against
`schemas/format-recipe.schema.json`; retired JSON options are absent from the
current public schema and rejected by the built-in parser.

At that deployment, the running installation was database V61 / recipe storage V4. Deployment
used a SQLite backup and catalog copy at:
`%LOCALAPPDATA%/ScriptNekoV3/backups/json-tree-v61-20261014-153513/`.
Migration was verified on a disposable copy before restart. All 140 protected
copy tables remained byte-equivalent as SQL values. On the running installation,
139 protected tables remain equivalent; browser sessions legitimately changed
because of the acceptance login. Database integrity and foreign keys are valid.
Applied receipts, revisions, accounts, dialogue history and game bytes remain
intact. Actual provider requests/responses are not rewritten. Pending previews
with old fingerprints still require a new preview.

Read-only comparison against historical extraction covered every assigned
project source: **550 files / 87,457 units**. Island contributes **271 / 43,718**;
other projects contribute **279 / 43,739**. Unit identity, original/target text,
character/gender/order, saved progress and no-change rendering agree. The
non-Island check also compared a synthetic edited export in memory. No live
project import/edit or game-file write was performed.

The live Neko recipe editor opened the migrated `Isla` recipe successfully.
Three read-only preview API probes checked nested chapters with character lookup,
string arrays, and overwrite mode with a fallback destination. No JavaScript
errors or model calls occurred. Evidence is retained under
`.artifacts/json-import-audit/` and GUI evidence under `.artifacts/json-mapping/`.

This is structural JSON support, not a promise to infer every game's semantics.
Packed markers such as `[Karen|F] Hello` need a format-specific adapter if the
metadata must be separated and reconstructed. Invalid JSON/JSON Lines are not
silently repaired by the JSON parser. The developer guide explains these limits.


Final export hardening adds streaming byte-budget tests for deep/wide metadata,
excessive indentation, UTF-16 BOM, ISO-2022-JP state transitions and Unicode
escape retries. It confirms that overflow leaves both source and prior output
files intact. Ordinary indentation is bounded to eight characters; larger
indentation is normalized to two spaces. Unsafe domain-name/binary codecs are
rejected. The backend/fuzz count is now **42 passing tests**; matrix plus
semantic migration remains **33 passing tests**.
