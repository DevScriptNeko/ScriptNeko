# JSON recipes: reversible game dialogue mappings

JSON import uses one declarative structural mapping. The parser reads a JSON
tree, selects dialogue records, and keeps each unit's exact source and write
location. The same mapping powers preview, import and translated export. No
expression, script or regular expression runs against the raw document.

Recipe `schema_version` remains **2**. JSON configuration uses the current
`mapping` contract below. Retired flat options such as `text_path`, `id_field`
and `text_field` are not runtime alternatives; installed old recipes pass
through the explicit installation migration.

## Minimal recipe

Given game data containing `entries` records with `id`, `source`, `translation`,
`speaker` and `gender`, use:

```json
{
  "schema_version": 2,
  "name": "Game dialogue JSON",
  "description": "Preserves original text and writes only the translation field.",
  "file_extension": ".json",
  "template_type": "json",
  "config": {
    "mapping": {
      "records": ["entries", {"each": true}],
      "id": {"mode": "field", "value": {"pointer": "/id"}},
      "sources": [{"pointer": "/source"}],
      "targets": ["/translation"],
      "speaker": {"pointer": "/speaker"},
      "gender": {"pointer": "/gender"}
    },
    "gender_map": {"female": "F", "male": "M"}
  }
}
```

Editing a line writes only its `translation` field; source text, character
metadata, build data and record ordering remain unchanged.

## Selecting records

`mapping.records` is an array of typed tokens, not a dot-separated string.

| Token | Meaning | Example |
| --- | --- | --- |
| A string | Exact object key; canonical numeric strings also index arrays | `"scene.data"` means a literal key containing a dot |
| An integer | Exact array index | `0` selects the first array element |
| `{"each": true}` | Every immediate object value or array element in original order | `["entries", {"each": true}]` |
| `{"descendants": true}` | Recursive descendants for irregular nesting | Use with explicit filters |

`[{"each": true}]` selects a root array or dictionary's immediate records.
`["chapters", {"each": true}, "events", {"each": true}]` selects every event
in every chapter. `"*"` is a literal key, never an implicit wildcard. Empty
`records: []` selects the root value itself.

On an object, `"0"` addresses its literal key. On an array, `"0"` indexes its
first value. Leading-zero strings such as `"01"` stay literal object keys and
do not index arrays; use integer `1` for an unambiguous second array element.

Prefer precise paths when the format is known. Recursive selection should be
paired with typed filters to exclude scripts, filenames and non-dialogue labels.

## Value references and escaping

Source, ID, speaker, gender, filter and lookup values use a reference:

```json
{"scope": "record", "pointer": "/dialogue/original/text"}
```

`scope` defaults to `record`. Its other values are `root`, meaning the document
root, and `ancestor`, meaning an exact positive number of parent steps above the
selected record. Set `levels` for an ancestor; it defaults to one. Arrays also
count as parent steps. It does not search for the nearest matching parent.

The `pointer` is an RFC 6901 JSON Pointer. Empty `""` selects the value itself.
Escape `~` as `~0`, and `/` as `~1`. A dot has no special meaning.

| Desired object field | Pointer |
| --- | --- |
| Literal `source.text` | `/source.text` |
| Literal `translation/pl` | `/translation~1pl` |
| Literal `gender~value` | `/gender~0value` |
| Empty key | `/` |
| Nested `dialogue.original.text` fields | `/dialogue/original/text` |
| Tuple column 3 | `/3` |

For character metadata stored above dialogue records:

```json
{
  "records": ["chapters", {"each": true}, "lines", {"each": true}],
  "id": {"mode": "field", "value": {"pointer": "/id"}},
  "sources": [{"pointer": "/text"}],
  "speaker": {"scope": "ancestor", "levels": 2, "pointer": "/speaker/name"},
  "gender": {"scope": "ancestor", "levels": 2, "pointer": "/speaker/gender"}
}
```

Two steps move from the dialogue, through the `lines` array, to its chapter.

An explicitly empty speaker string denotes a declared narrator and remains
different from a missing/null speaker. A character catalog does not overwrite
that deliberate empty speaker with a guessed name.

## Identity

Every dialogue requires one unique, nonempty identity.

| Mode | Result | Use |
| --- | --- | --- |
| `field` with `value` reference | String or integer converted to a string | Unique game-defined IDs |
| `key` | Immediate dictionary key or array index | Unique dictionary keys |
| `path` | `json:` plus the absolute escaped record pointer | Raw strings or repeated local IDs |

Examples: `json:/chapters/0/events/1`, `json:/scene.data/lines~1a~0b/01`, and
`json:/` for a root dictionary's empty key. The root value's ID is `json:`.

Array location IDs change if the game inserts or reorders rows. Prefer explicit
stable IDs when available. Repeated explicit IDs fail; they never merge rows.
Choose path IDs when local IDs repeat between chapters. Root values and empty
dictionary keys cannot use key IDs. Booleans, objects and arrays are invalid IDs.

## Sources and targets

`sources` is ordered: first present nonempty string, otherwise first present
empty string. Missing/null values are ignored. Numbers, booleans, arrays and
objects selected as text fail with a location diagnostic and are never
stringified.

```json
"sources": [{"pointer": "/source"}, {"pointer": "/fallback"}]
```

`targets` is an ordered list of **record-relative JSON Pointer strings** that
choose the write destination. Existing nonempty strings take priority, then
existing empty/null fields, then a missing leaf whose parent object exists.

```json
"targets": ["/translation", "/legacy_translation"]
```

Empty translations are meaningful. A missing declared target leaf can be added
to an existing object. Missing parent objects, replacing a parent scalar with an
object, or appending array columns are not silently invented.

Omitted or empty targets write the selected source leaf in place. This supports
game files with one text field. The concrete selected fallback location is kept
for export. Root/ancestor scopes are allowed for reads; targets remain relative
to each record. Duplicate, overlapping or protected metadata writes fail.

`target_mode` describes what the destination means, independently of where it
lives:

| Mode | Import semantics | Write semantics |
| --- | --- | --- |
| `separate` | A destination stores a saved translation; its string/null value is imported as `Unit.target` | Write the selected declared target; nonempty `targets` required |
| `overwrite` | The file stores original/source text, not evidence of a saved translation; `Unit.target` remains null | Write the selected declared target if provided, otherwise the concrete selected source |

When omitted, the mode is `separate` for a nonempty target list and `overwrite`
for omitted/empty targets. Choose overwrite explicitly when a declared write
field is still the original game text:

```json
{
  "records": ["rows", {"each": true}],
  "id": {"mode": "field", "value": {"pointer": "/id"}},
  "sources": [{"pointer": "/text"}, {"pointer": "/fallback"}],
  "targets": ["/text"],
  "target_mode": "overwrite"
}
```

This can read `/fallback` if `/text` is missing/empty but still writes the
declared `/text` location. Import does not count original nonempty `/text` as a
completed translation. Existing game files with only one text field cannot
prove translation progress from that field alone; ScriptNeko keeps saved edits
and job progress in its project data.

Preview `record_pointer` is the absolute selected record location. Preview
`target_field` is always the absolute actual write pointer, including explicit
target and fallback source cases. For `/entries/0` with target `/translation`,
it is `/entries/0/translation`.

## Raw strings

For `{"dialogues": {"d1": "Hello", "d2": "Goodbye"}}`:

```json
{
  "records": ["dialogues", {"each": true}],
  "id": {"mode": "key"},
  "sources": [{"pointer": ""}]
}
```

For `{"lines": ["Hello", "", "Goodbye"]}`:

```json
{
  "records": ["lines", {"each": true}],
  "id": {"mode": "path"},
  "sources": [{"pointer": ""}]
}
```

These use in-place writes. Other arrays, metadata and intentionally empty
dialogue strings remain intact.

## Tuple rows

For `[id, speaker, gender, source, target, voice]` rows:

```json
{
  "records": ["rows", {"each": true}],
  "id": {"mode": "field", "value": {"pointer": "/0"}},
  "sources": [{"pointer": "/3"}],
  "targets": ["/4"],
  "speaker": {"pointer": "/1"},
  "gender": {"pointer": "/2"}
}
```

Export changes only column 4. Source text, voice and column order stay intact.

## Locale maps

For `{"entries": [{"id": "one", "text": {"en": "Hello", "ja": "こんにちは"}}]}`:

```json
{
  "records": ["entries", {"each": true}],
  "id": {"mode": "field", "value": {"pointer": "/id"}},
  "sources": [{"pointer": "/text/en"}],
  "targets": ["/text/pl"]
}
```

The English source remains intact; Polish is added inside the existing `text`
object. Japanese and other locales remain unchanged. No built-in rule assumes
that every JSON document uses English or Polish.

## Character catalog lookup

Dialogue records can refer to characters by `actor_id`, while names/genders live
in a separate catalog:

```json
{
  "records": ["dialogues", {"each": true}],
  "id": {"mode": "field", "value": {"pointer": "/id"}},
  "sources": [{"pointer": "/text"}],
  "targets": ["/translation"],
  "characters": {
    "records": ["cast", {"each": true}],
    "id": {"mode": "key"},
    "link": {"pointer": "/actor_id"},
    "name": {"pointer": "/name"},
    "gender": {"pointer": "/gender"}
  }
}
```

Catalog selection starts at the document root. Catalog `name`/`gender` references
resolve against its character record; `link` resolves against the dialogue.
Add `config.gender_map` for the catalog's own codes. Export keeps the whole
catalog untouched. Inspect unresolved references in preview: names and genders
are not guessed from IDs or names.

## Filters and required fields

Typed equality distinguishes dialogues from commands:

```json
"filters": [{"value": {"pointer": "/type"}, "equals": "dialogue"}]
```

`equals` accepts JSON scalars. Boolean `false`, numeric zero and string `"false"`
are different filters. Missing fields do not equal explicit null. All configured
filters need to match.

Required references must be present and not null:

```json
"required": [{"pointer": "/ready"}]
```

`false`, `0` and an empty string still count as present. This is a structural
check, not a truthiness check.

## Metadata embedded in text

`[Karen|F] Hello!` is one valid string and can be imported intact. Structural
pointers cannot know if its prefix is a character, an engine command or literal
dialogue. Keep it intact or implement a dedicated Format API plugin.

If a plugin uses regular expressions, apply them only to an already parsed and
selected string, with explicit size/time bounds, named captures and a reversible
write template. Do not replace raw JSON with regexes. Do not evaluate user
Python, JavaScript or query expressions as code.

## Authoring and boundaries

1. Load a representative source file into the format editor.
2. Select records, map source and metadata, choose an identity strategy.
3. Inspect extracted rows, skipped commands and actual source/write locations.
4. Check untranslated, empty, translated and narrator rows.
5. Preview an edit and confirm only the intended target changes.
6. Import a disposable project, export it and reimport the result.

Limits include the 64 MiB document budget, 100,000 units, depth 128, one million
document value/container nodes, 32 selector tokens and two million selector visits.
Pointers have at most 8,192 characters and 128 segments. Sources, targets,
required fields and filters each have at most 32 entries. Existing per-unit text
limits still apply. Mapping validation and traversal are bounded before preview
or export can grow without control.

Strict parsing rejects malformed JSON, repeated object members and nonfinite
numbers. JSON Lines is a separate format, not a single JSON document. A recipe
cannot safely repair invalid syntax. Zero extraction, invalid text, ambiguous
identity or impossible target paths need correction before import.

No-change render returns the original bytes. Edited render preserves the decoded
tree outside selected targets, ordering, BOM, newline convention and indentation;
lexical whitespace and numeric notation may be reserialized.

For legacy JSON encodings that cannot represent a new Unicode character, export
uses JSON Unicode escapes. The decoded translation and unknown Unicode metadata
stay intact. Other formats still fail when their codec cannot represent a value;
they do not replace characters or overwrite a previous good output.

Migration of historical flat recipes preserves ordinary numeric path segments
such as `0` on both arrays and objects. Historical ambiguous leading-zero or
non-ASCII numeric segments require an explicit reviewed selector before adoption.

Historical JSON recipes without target options are adopted with explicit
`target_mode: "overwrite"` and their old primary write field. A fallback source
does not silently move the export destination. Recipes with explicit separate
target fields retain their priority, null/empty semantics and imported progress.
`tests/test_json_recipe_migration_matrix.py` checks these semantics independently
of recipe shape/hash migration, including original source-only progress staying
zero and export preserving the exact historical destination.

Use top-level recipe properties for author metadata. JSON `config` is a strict
runtime contract, so misspelled options fail instead of being ignored.

Synthetic acceptance fixtures: `tests/fixtures/json_recipes/`.
Round-trip tests: `tests/test_json_recipe_matrix.py`.
Original gap inventory and executed results: `docs/v3/JSON_IMPORT_AUDIT.md`.


## Schema maintenance

The canonical contract is `schemas/format-recipe.schema.json`. Run
`python tools/sync_recipe_schemas.py` after changing it, and run the same command
with `--check` in validation. The generated self-contained OpenAPI schemas use
the same mapping constraints without requiring a network schema resolver.
JSON-only retired options are not part of the generic config property catalog;
custom adapters own their own config names and validation.


## Export resource and encoding policy

Export streams JSON through the selected incremental text codec and stops before
buffering more than 64 MiB of actual bytes, including BOM, newlines and codec
flush. A failed export never replaces the source or an existing good output.
Ordinary indentation up to eight spaces/tabs is preserved; larger indentation
is normalized to two spaces to prevent whitespace amplification. No-change
rendering still returns the exact original bytes. Stateful encodings and Unicode
escape fallback are tested. Domain-name codecs (`idna`, `punycode`), binary
codecs and codecs without an incremental text encoder are rejected.
