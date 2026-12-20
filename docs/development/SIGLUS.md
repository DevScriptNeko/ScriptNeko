# SiglusEngine native assets

> **Historical adapter documentation — reviewed 27 October 2026.** The implementation described below belongs to the engine packages retired from active discovery in the 22 October 2026 rewrite. Its plugin IDs, versions, profiles, registrations and test paths describe that earlier implementation; several cited files are absent from the active tree. They do not establish support in the currently installed rewritten plugins. Use the [current plugin standard](NEW_GAME_PLUGIN_STANDARD.md) and each installed plugin manifest for present capabilities. The retained format facts and recorded checks remain historical evidence.

Plugin `siglus` 1.0.0 uses public Plugin API 2 / Game Asset API 1, SDK 2.13.0.
All edition-specific keys, command names, display selectors and hashes belong
to versioned profiles. The host contains no Anemoi or Siglus branches.

## Supported edition and proven boundaries

`siglus:anemoi-trial-1-1-ja` 1.0.0 targets Anemoi trial distribution 1.1 with
engine **1.1.141.2** (32-bit PE). Distribution and executable versions are
different concepts; the legacy internal `GAMEVERSION` string is not used to
infer compatibility. There are 989 pinned input files / 1,846,233,121 bytes:

| Input | Treatment |
| --- | --- |
| `StartData/GameData/Scene.pck` | 104 compressed compiled scenes; 20 text documents, other members opaque |
| `StartData/GameData/Gameexe.dat` | One explicit display-field document |
| `StartData/GameData/g00/*.g00` | 984 images, 4,880 independent occupied cut views |
| Engine PE and two OTF files | Opaque fingerprint anchors, never executed |

The 10,407 scene units include direct dialogue/names, choices, titles, ruby,
reviewed UI literals and linked backlog occurrences. Gameexe adds 60 reviewed
display fields. Units describe **occurrences**, so repeated speaker names
remain separately addressable. The Japanese text slot is edited; the plugin
does not create a new runtime locale or rewrite language selection code.

This is not a generic “translate every string” implementation. Resource paths,
user function names, identifiers, font names, script expressions, debug text,
inactive English labels and unknown command arguments remain untouched. The
typed scanner completes all 104 supplied scenes without executing a command.
Unknown command semantics are not treated as evidence that their strings are
display text.

## Codec contracts

`siglus:file` uses public `SingleFileArchiveCodec`; config contains exactly
`member_name`. It supplies a normal archive contract for an individual native
file. All paths are host-owned relative POSIX identities.

`siglus:pck` config:

```json
{"variant":"siglus-pck-v1","variant_version":"1.0.0","key":"000102030405060708090a0b0c0d0e0f"}
```

The example is a synthetic key, not an edition key. The reader checks the
92-byte / 23-word header, UTF-16 name and scene index bounds, matching counts,
portable distinct names, native encryption mode and bounded declared sizes.
Scene data uses the documented easy cyclic XOR and, when requested by the
native header, the explicit 16-byte edition key. No executable is searched for
keys during normal import.

The snapshot binds original bytes, key, directory and members. A member read
checks source size, header, selected directory/name records and stored
payload. Rebuild checks the entire SHA-256 snapshot once. Changed encrypted
scene payloads are appended and only their original index offset/length pairs
are patched. Other native bytes, source extras and opaque trailers survive.
Empty and source-identical replacement maps return the original PCK exactly.
Input, output and replacement streams must be distinct.

`siglus:scene` config requires variant `siglus-1.1.141.2`, version `1.0.0` and
accepts these optional bounded mappings:

| Field | Meaning |
| --- | --- |
| `visible_calls` | Resolved command name → `{kind,slots}`; kind is ui/choice/title/ruby, slots is reviewed integer positions or `all` |
| `visible_strings` | Canonical decimal native string ID → ui/name/choice/title; only explicitly reviewed pool slots |
| `command_names` | Canonical decimal global user command ID → native declared name |
| `speaker_names` | Canonical decimal NAME instruction offset → original speaker identity; independent of the translated display name |
| `backlog_calls` | Native command name → `{speaker,text}` argument positions |
| `backlog_bindings` | Native backlog occurrence key → its own or linked display-unit key; fixed by the original typed data and never re-inferred after edits |

Direct `CD_TEXT` / `CD_NAME` opcodes select typed string operands. A bounded
static scanner validates instruction widths, native argument forms, branch
IDs and target instruction boundaries. Stack provenance selects literal push
occurrences; it never evaluates arithmetic, invokes a command or guesses a
runtime resource value. Variable-arity choice commands are versioned selectors.

String-table entries use UTF-16LE with per-index XOR multiplier `0x7087`.
Changing a typed display occurrence clones its pool string and patches only
the four-byte string-ID immediate at that same instruction offset. This keeps
code lengths, labels, offsets and unrelated references to the old string
unchanged. Reviewed direct pool slots are changed explicitly. New string
tables/pools are appended, their four header fields are updated, and other
native bytes survive. Stable unit keys use instruction identity rather than
physical string storage offsets.

Recipes pin original speaker identities by native NAME instruction offset.
Translating the separately editable displayed name therefore does not change
the dialogue unit's speaker identity, character association or host lineage.
An attempt to rename a speaker without the corresponding pinned context fails
native verification rather than silently changing document identity.

Verified `$$add_msgback` speaker/text literals corresponding to the current
display occurrence share its unit key, so an edit updates display and backlog
together. A genuinely separate backlog literal stays separately editable.
The writer reparses and compares every selected unit before returning bytes.
Empty strings and Unicode supplementary characters are supported; NUL and
unpaired surrogates fail explicitly.

`siglus:gameexe` config requires variant `siglus-gameexe-v1`, version `1.0.0`,
the explicit key, and a distinct `fields` allowlist. Only reviewed scalar
quoted display literals are exposed. The Anemoi recipe selects `GAMENAME` and
reviewed `_STR` / `.STR` display fields. Unknown keys, native numeric tuples,
font configuration and executable/resource references stay unchanged. The
reader never evaluates configuration text. The writer replaces only literal
spans, escapes quotes/backslashes, retains line endings/comments and verifies
all selected values after native compression and encryption.

## Modern G00 images

`siglus:g00` config is exactly:

```json
{"variant":"siglus-g00-bgra32-v1","variant_version":"1.0.0"}
```

Type0 uses modern **BGRA32** expanded pixels, RGB literal tokens and implicit
alpha 255. The encoder retains the native type and canvas; nonopaque replacement
pixels are nonrepresentable and fail without native delivery. A classic BGR24
reader must be a separate reviewed variant, not an automatic fallback.

Type2 retains the outer region directory, native cut-slot IDs, original
geometry/centers, cut headers and chip metadata. Each view is the occupied
union rectangle of that cut's chips. The immutable frame state describes
`x`, `y`, `canvas_width`, `canvas_height`. Native absent cut slots remain absent.
Views do not flatten separate animation states or facial-expression layers.

A changed view must preserve its displayed width/height. The writer appends
one exact RGBA override chip at the original occupied coordinates within that
same cut, appends the changed cut data and updates only its cut index. Existing
chips, reserved bytes and other cuts remain intact, including shared native
payload aliases. This follows native ordered chip replacement semantics;
transparent RGB is preserved exactly. Full-canvas padding is not exported as
thousands of unnecessary pixels.

All unmodified native images return byte-for-byte original bytes, including
source-identical PNG replacements. Image edits remain G00, never PNG renamed
as G00. Standard PNG framing uses public SDK helpers; no private cross-plugin
imports are used.

## Budgets and untrusted inputs

| Data | Bound |
| --- | --- |
| PCK native size | 256 MiB |
| Scenes per PCK / one expanded scene | 4,096 / 32 MiB |
| Aggregate declared expanded scenes | 1 GiB |
| Scene string count / aggregate Unicode bytes | 100,000 / 32 MiB |
| Static instructions / stack provenance | 2,000,000 / 8,192 |
| Gameexe native and expanded text | 2 MiB |
| G00 native / expanded storage | 64 MiB / 256 MiB |
| G00 native cut slots | 4,096 |
| One cut view | 8,192 per dimension and 16 million pixels |
| Image document aggregate | 64 million pixels |
| Native G00 total exported PNG bytes | 256 MiB |

The public SDK independently enforces its own frame/byte budgets. LZSS loops
validate every input read, backreference and output length. The JIT kernels
use bounds checking and no cache files. Source snapshots, config versions,
unknown members/frames, overlapping storage, malformed UTF-16 and unsupported
native representations fail explicitly. There is no permissive fallback or
execution of an upstream extractor, game executable, DLL or compiled command.

## Extending another game

1. Pin its original native paths, SHA-256 values, engine/dialect version and
   source text slot in a new profile; never weaken an existing fingerprint.
2. Verify encryption mode/key as data. Do not add key extraction side effects
   or arbitrary file access to a codec.
3. Verify all instruction widths, forms, read-flag variants and branch targets
   against primary sources and the complete bounded scene corpus. Unknown
   opcodes require a new versioned implementation.
4. Select display commands and UI slots by typed semantic evidence; preserve
   code, identifiers, paths and inactive language branches.
5. Add generated portable tests and full read-only no-op corpus evidence, then
   changed text/image native readback plus ordinary host import/edit/export.
6. Separately verify fonts and actual runtime layout. This plugin has not run
   the game and does not claim those runtime checks.

**Anemoi font limitation:** static cmap inspection found missing Polish letters
in both shipped fonts. Compiled scenes explicitly select the FOT font as well
as the configured Noto font, so changing only `Gameexe` font.name is insufficient.
The current recipe deliberately preserves those fonts and selections. A font
solution requires compatible licensing, explicit native selection handling and
rendering tests; UTF-16 roundtrip alone is not a playable-translation guarantee.

## Verification

`tests/test_siglus_*.py` uses generated PCK, compiled instructions, Gameexe and
G00 data without proprietary assets. It covers exact no-op, typed copy-on-write,
Unicode/empty values, directory and metadata preservation, independent scalar
LZSS/pixel readback, bounds, snapshots, stream aliasing and atomic host failures.

Private read-only evidence is under `.artifacts/siglus-tests/`: the full image
census verifies 984 native files and 4,880 views; `native-writer-report.json`
records all 104 scenes / 10,407 selected units, all 60 Gameexe fields, rebuilt
PCK reinspection and independently decoded representative G00 modifications.
The independent instruction census found 6,172 native TEXT and 4,093 NAME
instructions, all represented by typed literal units; no dynamic display
operands were omitted in this edition.

`real-host-report.json` records the completed full normal-application acceptance:
HTTP upload/seal of all 989 sources, 21 ordinary documents, 10,467 initialized
editor rows and 4,880 graphics (1,577,244,156 source PNG bytes). The first native
export preserved all 989 input files byte for byte. Seven ordinary editor
changes covered dialogue, displayed name, empty choice, title, ruby, UI and
Gameexe; one normal localized G00 version was uploaded and approved. The second
export verified all 989 outputs and reparsed all 10,467 selected text values.
Only `Scene.pck`, `Gameexe.dat` and the selected G00 changed; the other 986
native files remained exact. Independent G00 pixel readback verified the edit.
All original installation hashes stayed unchanged. The disposable application
closed and its temporary runtime was removed normally. This full acceptance
run took approximately 24.7 minutes, including normal image validation,
thumbnail generation, database publication and repeated native hash checks.

Compact reports do not redistribute game payloads. The former source/license
inventory remains in the maintainer reference archive. Before porting, identify
upstream sources and retain all required notices under the
[historical-implementation policy](../PLUGINS.md#native-assets-and-historical-implementations).
