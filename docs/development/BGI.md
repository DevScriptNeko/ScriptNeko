# BGI / Ethornell native plugin

> **Historical adapter documentation — reviewed 27 October 2026.** The implementation described below belongs to the engine packages retired from active discovery in the 22 October 2026 rewrite. Its plugin IDs, versions, profiles, registrations and test paths describe that earlier implementation; several cited files are absent from the active tree. They do not establish support in the currently installed rewritten plugins. Use the [current plugin standard](NEW_GAME_PLUGIN_STANDARD.md) and each installed plugin manifest for present capabilities. The retained format facts and recorded checks remain historical evidence.

## Supported edition and workflow

`bgi:oshirabu-steam-demo-en` version `1.0.0` targets the supplied Steam Windows
**OshiRabu: Waifus Over Husbandos Demo**. Static version resources identify BGI
`1.656.4`, compatibility `1.72`. This is unrelated to the Unity NekoNyan DAT
engine used by the supplied Aokana edition.

Install with `uv sync --extra game-assets`. The API 2 plugin requires public
SDK `2.14.0` and its pinned NumPy/Numba asset dependencies. For complete native
intake, select the ten fingerprinted `.arc` files listed in the recipe. It never
needs the game's executable. Originals remain read only; deliver exported
archives to a separate copy for an actual game acceptance test.

The active editable language slot is **English** (`en._bsi`). Choose English in
the game when using an exported translation. A project may target Polish or
another language without adding a new runtime language slot. Project source
and target locales are explicit at native intake; there is no implicit locale
guess from a filename or a model.

The recipe exposes:

| Native resources | Editable scope |
| --- | --- |
| `data07000.arc/en._bsi` | 485 messages in five available demo chapters; 26 names, 6 shared selections, 2 scene titles and 2 system labels: **521 records** |
| `data02000.arc` | **644** lossless CompressedBG v1 images; opening MPEG remains native |
| `sysgrp.arc` | **226** DSC-wrapped BGI bitmaps |
| Remaining archives/members | Native passthrough, including Japanese compiled scripts, three other BSI language slots, audio, fonts and system bytecode |

The English BSI contains story sections for chapters not shipped as compiled
scripts in this demo. Those sections are preserved but not presented as active
demo work. The profile's closed section allowlist avoids duplicate work on
Japanese scenario strings when the English table is authoritative.

The CompressedBG rule explicitly excludes `oshilove_op.mpg` through SDK 2.14's
`excludes` field. The opening MPEG remains native passthrough. SDK recipes
require a unique editable match; a passthrough rule is a fallback, not an
exclusion that overrides an editable wildcard. An excluded movie is classified
during index-only inspection before the editable-member byte limit or decoder.

## Wire contracts

`bgi:arc20` configuration is exactly
`{"variant":"arc20","variant_version":"1.0.0"}`. Its 16-byte header contains
`BURIKO ARC20` and a uint32 member count. Each 128-byte directory record holds
a terminated CP932 name, payload-relative uint32 offset/size and opaque bytes.
Names must also satisfy the SDK's portable path and collision rules. Member
reads/writes use at most 1 MiB stream operations. Native and expanded member
bounds, directory bounds, count and total SDK limits are checked.

DSC `FORMAT 1.00` is transparent to the host. The reader validates canonical
Huffman depths, token/output counts and every LZ distance/extent. Replacements
are encoded into real DSC using a complete literal-only Huffman tree, retaining
the seed and reserved native header fields. This can be larger than the original
compressed member. It is neither a renamed ZIP nor an uncompressed impostor.

ARC20 export copies the entire original payload unchanged, appends only changed
native members, then updates their original directory offset/size fields. Shared
extents, unknown metadata, original compressed bytes, gaps and tail data survive.
Replacements equal to their original logical bytes and an empty replacement map
produce byte-exact original archives. Native uint32 addressing and member limits
are preflighted. Export needs separate input, output and replacement streams.

`bgi:compiled` configuration is exactly
`{"variant":"compiled-v1","variant_version":"1.0.0","encoding":"cp932"}`.
The adapter parses `BurikoCompiledScriptVer1.00`, header reference/label tables,
561 verified typed operand layouts and message/choice calls. Branches must target
instruction boundaries; string references must target terminated pool boundaries,
outside code. Only visible message/choice operands become units. Unknown opcodes
fail explicitly. Export changes only the selected pointer and appends its own
terminated CP932 string. Existing code positions, other references, resources,
function names and opaque bytes stay intact. This generic adapter is registered
but the English-slot recipe deliberately leaves Japanese scripts unchanged.
CP932 cannot encode arbitrary Polish; unrepresentable compiled edits fail.

`bgi:bsi` configuration requires `variant="oshirabu-demo-en"`,
`variant_version="1.0.0"` and an explicit `groups` array. A BSI contains a counted
list of UTF-8 section names; each section has a counted list of identifier/text
pairs. Identifiers, counts, section order and unselected byte spans are immutable.
Only selected display values are rewritten. Duplicate sections/record keys,
invalid encoding, unknown trailing structure, missing selected sections, NUL
injection and oversized records are rejected. Source/choice/name/system labels
retain stable native keys. Native markup and format controls must be preserved.
Speaker context is factual native-call evidence for this exact demo; gender is
left unknown. Complete bounded parsing is repeated after every changed export.

`bgi:image` configuration selects `format="bitmap"` or
`format="compressedbg-v1"`, with `variant_version="1.0.0"`. It supports verified
8-bit grayscale, 24-bit BGR and 32-bit BGRA. Bitmap channel/serpentine delta
scrambling is reversible. CompressedBG-v1 validates encrypted weight checksums,
Huffman weights, bounded zero runs and the average-channel predictor. Its writer
uses a complete equal-weight Huffman tree and native raw runs, retaining original
dimensions, channels, version, opaque header bytes and trailing bytes. PNG edits
must retain dimensions and representable channels: grayscale cannot silently
become colored, and an image without alpha cannot acquire transparency. Unchanged
pixels yield byte-exact original native data. Changed pixels are independently
decoded and compared before being returned.

## Limits and acceptance

Images are bounded before allocation: 64 MiB native bytes, 8192 per dimension,
16 million pixels and 64 MiB intermediate stream. Documents are bounded to
64 MiB, 100000 units and one million characters per record. Archive members use
the SDK's 256 MiB bound. Code and strings are treated as data; no VM, eval,
game runtime or foreign module is executed.

The two bundled CJK OpenType fonts were statically checked and lack 14 Polish
letters. This does not establish which Windows font the English runtime selects.
Unicode BSI and native image roundtrip are verified file-level capabilities;
Polish glyph coverage, proportional layout, wrapping, branching and actual game
startup still require a separate game acceptance test. No fonts are downloaded,
redistributed, replaced or guessed, and no executable/system VM patch is applied.

Other ARC headers, BSE wrappers, CompressedBG v2/DCT, unverified system-VM text
operands and other Ethornell editions are outside this profile. Unsupported
variants fail instead of trying another game's parser.

## Tests and extension

Run the focused portable suite:

```powershell
uv run --extra game-assets python -m unittest discover -s tests -p "test_bgi*.py"
```

Generated fixtures exercise append-only native writing, transparent DSC, metadata
and no-op preservation, malformed bounds/encoding/control injection, compiled
pointer COW, Unicode BSI, image channel restrictions, and ordinary HTTP intake,
editor changes, approved localized images and native export/readback.

Private real-corpus evidence belongs in `.artifacts/bgi-tests/`; it is not a game
asset distribution. `native-corpus-report.json` records all 1370 members, 485
compiled messages, 521 selected BSI records, 870 decoded images and native image
mutations. Host proof reports record the normal disposable application workflow.
The complete real host proof passed: ten byte-exact no-op archives, 521 ordinary
editor entries, 870 source graphics, four Unicode changes (message, name, choice
and system label), two approved localized images, and all 1370 logical members
verified after native export. Exactly three native members changed. Every Steam
source hash remained unchanged, and the disposable application directory was
closed and removed after the proof. This does not constitute game execution.

To support another edition, add a versioned recipe with its own fingerprints,
known active language slot, validated text sections and exact image variants.
If the native grammar differs, introduce and validate a new explicit variant;
do not loosen opcode checks, globally translate the string pool, preserve aliases
for guessed formats, or import another plugin's private implementation. Use only
public `scriptneko.sdk` contracts. The former BGI source inventory is retained
in the maintainer reference archive, not distributed as an active plugin.
Before extending a port, identify its upstream sources and retain every required
notice; follow the [historical-implementation policy](../PLUGINS.md#native-assets-and-historical-implementations).
