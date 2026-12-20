# SakanaGL FAFA visible-text adapter

> **Historical adapter documentation — reviewed 27 October 2026.** The implementation described below belongs to the engine packages retired from active discovery in the 22 October 2026 rewrite. Its plugin IDs, versions, profiles, registrations and test paths describe that earlier implementation; several cited files are absent from the active tree. They do not establish support in the currently installed rewritten plugins. Use the [current plugin standard](NEW_GAME_PLUGIN_STANDARD.md) and each installed plugin manifest for present capabilities. The retained format facts and recorded checks remain historical evidence.

`plugins/sakanagl/fafa.py` implements Format API 1 using only the public
`scriptneko.sdk`. It edits the verified **RicaMode_trial FAFA prelex
representation**. It is not a Sakana interpreter, source decompiler or generic
replacement of the native string table. The executable's exact SakanaGL
runtime revision was not established and is not inferred from the game name.

## Configuration and integration

Register `SakanaFafaFormat()` under `sakanagl:fafa`, version `1.0.0`. The exact
configuration is:

```json
{
  "variant": "ricamode-trial-fafa-v1",
  "variant_version": "1.0.0",
  "schema": "ui"
}
```

The schema is selected by a fingerprinted recipe:

| Schema | Verified native input | Editable fields |
| --- | --- | --- |
| `ui` | Declarative `.ui` view tree | LABEL property 1200 in `staticparams` and matching property-motion `pid`/`key`/`p` values |
| `script` | Reviewed `.sk` lexical programs | Literal arguments of display methods and direct MessageDialog/ConfirmDialog `.start`, plus the edition's two displayed TitleScene string arrays |
| `dictionary` | `conf/dict.conf` | Values of the native `dict` table; keys remain references |
| `characters` | `conf/character.conf` | Display-name values of `character`; `/call` and `/honorific` alias instructions remain opaque |
| `static-ja` | `conf/staticdict.conf` | Values in the existing Japanese static dictionary |
| `static-en` | Same native file | Values in the existing English static dictionary |

The shipped Japanese edition selects `static-ja`. Changing that schema does
not create a new language entry or combine both languages. The adapter never
guesses a language from the current text, so unit selection remains stable
after translation. Shared literal names do not imply a character's gender;
all units leave gender unknown.

The SX package codec supplies already decrypted/decompressed **logical native
member bytes**. This adapter does not apply SX word transforms, Zstandard or
storage flags. It returns the original FAFA representation, which the package
codec then wraps in the original member's transform and storage layout.

Do not treat FAFA configuration, `.sk3`, `.ptd` or another dialect as this UI
schema merely because the magic matches. Another edition or game-specific
patch requires a reviewed strategy/version and new fingerprints.

## Wire grammar

The verified framing consists of magic bytes `FA FA`, a big-endian 32-bit
token-stream length, a big-endian 16-bit string count, exactly that many token
bytes, and the declared number of NUL-terminated strict UTF-8 strings. The
string table must end exactly at EOF.

Identifiers and string literals are distinct tokens: `0x80` and `0x81`, each
followed by a 16-bit big-endian string index. `0x82` carries a 32-bit integer;
`0x83` carries four native float bytes. Float bit patterns, including negative
zero, remain opaque and exact. `0xFD` and `0xFE` retain native newline
information. Supported keyword/operator opcodes are explicitly constrained
to those observed in the pinned representation. Unknown-width opcodes are
errors, never guessed scalars.

UI decoding uses an inert literal table/array grammar with duplicate-key and
depth checks. It permits the verified native scalar, unary numeric sign and
separator forms. A function call or executable expression is not accepted as
declarative view data. The `script` schema indexes native delimiters once,
then recognizes only the reviewed display-call shapes. A literal constructor
argument such as `MessageDialog("common.dialog.message.save")` is a lookup
key and is deliberately untouched; its dictionary value is editable instead.
Formatted `sprintf` templates are exposed only inside the known display
argument. Arbitrary function strings, resource paths, identifiers, lookup
keys, expressions, labels and debug prints remain opaque.

The supplied `src/scene/_ExtraScene.sk` has an unclosed native delimiter.
Its recipe keeps it as explicit passthrough. The adapter does not repair that
existing program or weaken every other file's structural validation for it.

## Isolated edits and security

Units are identified by their schema and stable native literal-token offset.
The token stream's length remains unchanged. A translated occurrence receives
a new, appended UTF-8 table entry; only that literal's two-byte reference and
the header's string count change. Existing table entries, identifiers,
resources, aliases, other literal references and all other token bytes remain
exact. Equal requested translations may share a new immutable string entry.
If the 16-bit table has no free slot, the edit fails explicitly.

This copy-on-write strategy matters when a display label, resource path and
identifier all share the same original interned string. Replacing the table
entry globally would change program behavior. No-op, including a mapping of
all original unit values, returns the exact original bytes.

Quotes, brackets and newlines in a translated string remain bytes inside one
native literal; they cannot create lexical instructions. Ordered printf
directives, native escapes and balanced `${...}` template expressions are
protected, including nested braces and quoted delimiters. An added/replaced
template expression or changed formatting directive is rejected. No game
script, native DLL, VM, constructor, reducer, dynamic import, `eval` or `exec`
is invoked by the adapter.

Export checks the immutable raw digest, schema, document identity, unit
snapshot, mapping keys, Unicode/NUL constraints and output budget. It then
reparses the result and compares the complete ordered list of units with the
requested changes before returning native bytes.

Limits are 64 MiB per native file, 250,000 lexical tokens, one million
characters per string, 100,000 visible units, 64 delimiter/container/template
levels and 65,535 table strings. Reads occur from already bounded member
bytes. New string bytes are admitted before output construction.

## Evidence and validation

Portable tests in `tests/test_sakanagl_fafa.py` generate inert FAFA fixtures.
They cover typed UI/property motions, program display calls, dictionaries,
language selection, alias isolation, unchanged table bytes, empty/Unicode
targets, quote/code-like text, protected formatting/templates, malformed
headers/references, invalid UTF-8, unknown opcodes, limits and immutable
snapshots. Run with `PYTHONPATH=src;.;tests`:

```powershell
.venv/Scripts/python.exe -m unittest test_sakanagl_fafa
```

The private production-codec proof in
`.artifacts/sakanagl-tests/fafa-roundtrip-report.json` covers 432 admissible
files: 294 UI, 135 script and three explicit configuration tables. It exposes
284 selected units (65 UI, 36 script, 98 dictionary, 73 Japanese static
dictionary and 12 names). All selected files passed exact no-op; all 54 files
with selected text passed a Unicode edit with all other tokens and original
string-table bytes verified exact. The 73 existing English static dictionary
values were checked separately. Source data and research are excluded from
plugin releases.

These checks establish native format reconstruction. They do not establish
that every string is live at runtime, that a requested language's font glyphs
are present, or that longer translated labels fit the original layout.
Runtime font/layout acceptance and interaction with external language
downloads must be checked in a separate game copy.

## Primary provenance

The official
[RPG-Cobo tool repository](https://github.com/djkotori/rpgcobo-tool/tree/bdf74fa5e4502e6ff2fb0b323ddf1950c1da9801)
is pinned to commit `bdf74fa5e4502e6ff2fb0b323ddf1950c1da9801`.
Its [Sakana language specification](https://github.com/djkotori/rpgcobo-tool/blob/bdf74fa5e4502e6ff2fb0b323ddf1950c1da9801/docs/ja/sakana-lang-specs.md)
documents UTF-8 strings, literal tables/arrays and template syntax. Its
[constant list](https://github.com/djkotori/rpgcobo-tool/blob/bdf74fa5e4502e6ff2fb0b323ddf1950c1da9801/docs/ja/list_constants.md)
identifies LABEL as property 1200. The exact older FAFA framing and the
edition's lookup/display behavior were established by independent static
inspection of local native token bytes; current tool UI binaries use another
representation and are not taken as proof of FAFA wire compatibility.

The tool repository's Apache-2.0 license and notices apply to its own
material. No upstream implementation or game code was copied into this
independently written reader/writer. Engine/tool licensing does not confer
rights to game dialogue, art, fonts or audio. No such assets are distributed
with the portable fixtures or adapter.
