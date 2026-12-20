# Developing NScripter / Ponscripter native support

> **Historical adapter documentation — reviewed 27 October 2026.** The implementation described below belongs to the engine packages retired from active discovery in the 22 October 2026 rewrite. Its plugin IDs, versions, profiles, registrations and test paths describe that earlier implementation; several cited files are absent from the active tree. They do not establish support in the currently installed rewritten plugins. Use the [current plugin standard](NEW_GAME_PLUGIN_STANDARD.md) and each installed plugin manifest for present capabilities. The retained format facts and recorded checks remain historical evidence.

The `nscripter` plugin is an implementation of public Plugin API 2, native
Game Asset API 1; plugin 1.1.0 requires SDK 2.14.0. It contains no application-internal imports.
Game-specific assumptions belong to versioned plugin strategies and
fingerprinted JSON profiles; a filename extension alone never selects a
script dialect or a font policy.

## Registered contracts

| ID | Version | Exact configuration |
| --- | --- | --- |
| `nscripter:nsa` | 1.0.0 | `{"variant":"nsa-v1","variant_version":"1.0.0"}` |
| `nscripter:loose` | 1.0.0 | `{"member_name":"0.utf"}` (the actual native filename) |
| `nscripter:ponscript` | 1.0.0 | `{"variant":"narcissu-steam-2015","variant_version":"1.0.0","branch":"agilis","font_policy":"strict-preserve"}` |
| `nscripter:subtitles` | 1.0.0 | `{"variant":"narcissu-steam-2015","variant_version":"1.0.0","schema":"agilis","language":"en","font_policy":"strict-preserve"}` |
| `nscripter:onscript` | 1.0.0 | `{"variant":"binary-pot-trial-en","variant_version":"1.0.0"}` |
| `nscripter:image` | 1.0.0 | `{"format":"png"}`, `{"format":"jpeg"}` or `{"format":"bmp"}` |

Ponscript branch values are `agilis`, `gp32`, `japanese` and `all`; shared UI
is included in each. `all` preserves every existing branch as separately
identified text; it does not merge routes or change the game's language
selection. The public shipped recipes intentionally select English Agilis.

Subtitle schemas are `agilis` and `haeleth`, with `language: en`, `ja` or
`all`. Agilis layer 0 contains Japanese lyrics; its other layers contain
English. Haeleth's verified cues are English. These are explicit immutable
layout facts, not text-language guesses.

Both text adapters support `font_policy: existing-unicode-fonts` as a
separately selected typography change. Unknown keys, wrong types and missing
variant versions are configuration errors. JSON profiles cannot introduce
new Python parsing strategies or bypass validation.

The loose-file codec is the public `SingleFileArchiveCodec`, registered
under the plugin's namespaced ID. It wraps one native file in the common
source contract and writes that file's original format directly. It does
not create a fake archive or ZIP.

## Native NSA and NBZ

The verified directory is big endian: a 16-bit entry count and 32-bit
absolute payload base, then a CP932 NUL-terminated member path, one compression
byte, and three 32-bit fields (relative offset, packed length, expanded
length) per member. Native backslashes are retained in the private snapshot;
public member names are slash-normalized and validated for safe paths,
Unicode normalization and case collisions.

Method 0 is a raw payload. Method 4 is a four-byte big-endian expanded length
followed by exactly one BZip2 stream. Decoding checks the length header,
bounded expansion, BZip2 CRC/end marker and absence of trailing/concatenated
streams. Other method bytes fail explicitly. It is unsafe to reinterpret
SPB, LZSS or encryption as a raw member just because extraction returned
some bytes.

The writer retains the original directory and full original payload region.
For each actual changed member it appends a new payload and updates only
that entry's three integer fields. Native names, compression flags, aliases,
order, original payload bytes, opaque padding and tails remain intact.
Replacement streams are measured and hashed during preflight, then checked
again while writing to detect mutation. An unchanged replacement does not
grow the archive. The host additionally reads back every rebuilt member
before publishing a delivery.

Current native limits are 2 GiB minus one byte per NSA container, 16 MiB of
directory data, 256 MiB per expanded member, and 1 MiB I/O blocks. The
container limit reflects the observed reader's signed 32-bit seeks. Public
host aggregate/source/member limits still apply; the plugin never relaxes
them for a game.

## Typed text editing

`PonscripterFormat` decodes strict UTF-8 while retaining original BOM and
physical CRLF/CR/LF endings. Its lexer treats comments, caret/double-quoted
arguments, variables, bracketed arrays, expressions and conditional commands
as data. It does not execute commands or evaluate conditions.

Editable fields are verified text lines, typed text-bearing commands,
chapter/month labels, rendered-text sprites, multiline `csel` choices and
the matching measurement text. Text-bearing arguments are selected by
command semantics, never by globally finding every quoted string. Media
paths, labels, branch destinations, button instructions and unknown command
arguments are opaque. Existing irregular EOL-terminated arguments are
retained and diagnosed rather than repaired.

Each unit has a stable label/kind/occurrence identity and an immutable native
byte span. Ordered interpolation, formatting, speed, page and ligature tokens
are protected. Structural leading/trailing styles and page controls remain
outside the editable text so an empty target can retain the game's native
page boundary. Unmarked legacy Unicode lines receive the native caret marker
when their translated contents would otherwise be interpreted as ASCII code.

Export validates the original snapshot, raw digest, units, options, keys,
control tokens, font coverage and delimiter representability. It builds
ordered byte patches, then reparses the complete result and compares every
unit identity, source, speaker and gender with the expected changes. A
translation cannot introduce a new physical command, interpolation or route.
No-op retains exact original bytes.

The subtitle adapter applies the same immutable span discipline to native
time/layer/render-prefix records. Its keys derive from unchanged cue times,
layer and occurrence. Movie bytes remain opaque.

Limits are 64 MiB per script, 8 MiB per physical line, one million physical
lines, one million characters per unit, 100,000 units and 100,000 lexical
tokens per command line, with bounded expression/array nesting. Aggregate
replacement size is admitted before output allocation. Native UTF-8 offsets are computed in file order;
repeated encoding of every line prefix is avoided.

## Font policy and rendering acceptance

The supplied edition declares exactly eight `h_mapfont` slots. The parser
checks every declaration against the verified original set; the Unicode
policy also accepts its complete approved remap when reading an export.
It rejects partial/unknown mappings rather than guessing character coverage.
Profile source fingerprints ensure that the referenced font bytes match
`data/narcissu-font-coverage.json`.

`strict-preserve` checks changed literal text against the native slot active
after preserved styles. `existing-unicode-fonts` remaps slots 0→4, 1→5,
2→6 and 3→7 for a changed `0.utf`; slots 4–7 remain unchanged. No-op leaves
the mappings untouched. The UI names/descriptions explicitly disclose the
typography change.

For a changed subtitle, the Unicode policy instead selects the corresponding
existing slot locally with a native `~cN~` prefix when required. It checks
actual subsequent style resets against the original slot coverage. This is
self-contained when importing/exporting `arc1.nsa` alone and does not assume
that a separate `0.utf` was remapped. A style reset to a font missing the
requested character is an explicit error.

The checked fonts cover the 18 Polish letters under the Unicode policy;
this is not unrestricted Unicode support. Character names do not imply
gender. Runtime variable values, final line wrapping, kerning, sprite layout,
caption timing, save compatibility and interaction with another mod require
in-game acceptance in a separate installation copy. Tests do not launch the
game or claim to replace that check.

## Other games and parser patches

Binary Pot uses a distinct `OnscripterFormat`, not a retry of the UTF-8
Ponscripter grammar. Its native envelope is XOR 0x84, then strict CP932; edits
return the same envelope. Only verified backtick prose, name suffixes and three
UI command fields are editable. The six-byte name asset prefix stays immutable,
and changed names must fit ten native bytes. Empty text retains physical line
identity and controls. All other command operands remain opaque.

The supplied font coverage facts contain only a SHA-256 identifier and Unicode
intervals, not the font binary. Both encoding and glyph checks apply to changed
text. No-op retains exact original bytes. CP932 and the actual font prevent
Polish delivery in this profile; neither a Unicode font nor a modern engine
manual proves UTF-8 support in the installed 2007 runtime. The
[Binary Pot plan](../v3/BINARY_POT_IMPLEMENTATION_PLAN.md) separates file/host
acceptance from a future explicit runtime/encoding/font migration.

For another game or modified release, first identify its actual runtime,
encoding, archive methods, precedence, script grammar, text commands,
branch/language mechanism, fonts and image layouts. Add a reviewed explicit
variant/version in the relevant adapter before referencing it from a new
fingerprinted profile. A game-specific patch can share the NSA/image codecs
but must not globally loosen the existing text variant's validation.

Keep native/source/archive names stable. Verify loose-file precedence and
cross-archive overrides, hiding shadowed data through explicit passthrough
rules where necessary. Do not silently duplicate effective dialogue, remap
audio channels to gender, auto-convert an unknown encoding, run a decompiler
on the user's behalf, or import executable game code to discover strings.
When a format cannot represent a requested edit, return a clear public SDK
error before publication.

## Targeted validation

Run from the repository root with `PYTHONPATH=src;.;tests`:

```powershell
.venv/Scripts/python.exe -m unittest discover -s tests -p 'test_nscripter*.py'
```

Portable tests generate inert native directory/stream fixtures, malformed
and adversarial records, branches, choices, protected tokens, snapshots,
font declarations, timed captions and BMP padding/tails. Application tests
use normal HTTP intake, editor saves, image approval and native delivery,
including explicit failure without partial publication.

Private Narcissu acceptance under `.artifacts/nscripter-tests/` covers all 3,334
installed NSA members, 664 PNG/JPEG/BMP images, both subtitle schemas, all
four branch configurations, exact no-op, changed-length Polish/empty/choice
text, native image mutation and preserved non-edited members/payload bytes.
Generated reports separate direct codec proof from the normal disposable
application workflow. Private assets/research are excluded from releases.
The former plugin source inventory is retained in the maintainer reference
archive. Before porting its implementation, independently identify sources and
retain their required notices under the [historical-implementation policy](../PLUGINS.md#native-assets-and-historical-implementations).
This document describes the historical format/acceptance scope, not an installed
plugin or current public source package.
