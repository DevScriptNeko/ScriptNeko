# Ponscripter independent rewrite

> Documentation review: 27 October 2026. The manifest and versioned local
> codec/profile definitions describe the installed contract. SDK versions
> named below are package minimums or the historical qualification baseline.
> Earlier local-file counts, timings and test results retain their original
> recorded scope; this review did not rerun games or native asset checks.
> File compatibility does not establish runtime behavior or redistribution rights.

Plugin version `1.6.0`; codecs use public SDK 2.20.0 / Game Asset API 1,
codec version `1.0.0`:
`archive.NSAArchiveCodec` (`plain-nsa-raw-v1`), `scenario.UminekoWHScenario`
(`umineko-wh-en-v1`), and the host SDK's `SingleFileArchiveCodec` as `:loose`.
The new `nbz_archive.NSANBZArchiveCodec` is separate as `:nsa-nbz` with explicit
`{"variant":"plain-nsa-nbz-bzip2-v1"}`; the original `:nsa` remains raw-only.
No compatibility alias, copied
engine implementation, external executable, game asset or key material.

Source gate checked **2026-10-22** against the engine authors' repository at
commit `4f887b86be6dc3e232a20a0527d6264924641bdb`:

- [SarReader.cpp](https://github.com/sekaiproject/ponscripter-fork/blob/4f887b86be6dc3e232a20a0527d6264924641bdb/src/SarReader.cpp): NSA directory fields, names, relative offsets and per-member compression.
- [DirectReader.cpp](https://github.com/sekaiproject/ponscripter-fork/blob/4f887b86be6dc3e232a20a0527d6264924641bdb/src/DirectReader.cpp): integer byte order and extension-selected codecs.
- [COPYING](https://github.com/sekaiproject/ponscripter-fork/blob/4f887b86be6dc3e232a20a0527d6264924641bdb/COPYING) and file notices: GPL v2 or later for those source files. Only field facts informed this independent Python implementation; no upstream code was adapted, translated or included.
- [Syntax documentation](https://github.com/sekaiproject/ponscripter-fork/blob/4f887b86be6dc3e232a20a0527d6264924641bdb/doc/ponscr-syntax.7.xml): native `0.utf` is plain UTF-8, native text marker is `^`, command arguments are context sensitive.
- [WH command registry](https://github.com/chronotrig/ponscripter-fork-wh/blob/1d50e84c8b863773cf65b1db1ee36f9a7b7d9d2f/src/PonscripterLabel.cpp), [language commands](https://github.com/chronotrig/ponscripter-fork-wh/blob/1d50e84c8b863773cf65b1db1ee36f9a7b7d9d2f/src/PonscripterLabel_command.cpp), [textgosub binding](https://github.com/chronotrig/ponscripter-fork-wh/blob/1d50e84c8b863773cf65b1db1ee36f9a7b7d9d2f/src/ScriptParser_command.cpp) and [lexer](https://github.com/chronotrig/ponscripter-fork-wh/blob/1d50e84c8b863773cf65b1db1ee36f9a7b7d9d2f/src/ScriptHandler.cpp): explicit bilingual Umineko commands select EN/JP; enabled textgosub changes caret continuation behavior. GPL v2-or-later file notices and COPYING checked before implementation. No source implementation was adapted.

The scenario dialect accepts LF and CRLF line endings, preserving their original
bytes. It requires one explicit `textgosub` label binding and English
source configuration. It selects only `langen^` physical lines, retaining carets,
wait/page/speed/color controls, format blocks, hash escapes and variable tokens.
All other lines and command arguments remain unchanged. Formatting blocks are
opaque; their runtime effects are not evaluated. Unsupported control syntax
fails with a line-only diagnostic. Replacements cannot add control codes or
physical newlines; larger, shorter, empty and Unicode prose replacements are
verified by reparsing. Empty replacement removes that prose slot; remaining
line/control keys stay stable. It does not infer speakers or arbitrary UI strings.

The separate explicit `umineko-wh-en-literal-hash-v1` configuration admits a
hash as prose when it is neither a six-digit color nor a reviewed hash escape.
The original strict variant stays available. Both preserve controls and reject
control injection. See [the primary format and license facts](WH_LITERAL_HASH_FORMAT_FACTS.md).

Rendering freezes typed source identity, configuration and bounded targets
before target-content validation. Caller mutation is rejected, no-op returns
private canonical bytes, and changed targets have an aggregate64MiB work bound
before scans. One exact lowercase textgosub declaration is required; extra or
dynamic/casefolded command forms are refused outside comments, quoted/marked
text, labels and variable references. See the linked WH facts for the closed
guard scope. The combined scenario module retains its MIT notice and applies
GPL-3.0-only terms to new contributions; complete terms are in GPL-3.0.md.

The original `:nsa` reader accepts plain CP932 metadata. It exposes directory metadata for
all member methods, reads and edits only method-zero members with equal stored
and original lengths, and rejects implicit SPB/NBZ codecs. Unedited compressed
or unknown members remain opaque bytes during rebuilding; they are not decoded.
It has no LZSS/SPB/NBZ decoder, key-table support, NS2/NS3 variant, or renamed
encrypted-archive support. No method is classified as DRM solely from its name.

For the separate plain NBZ gate, the WH fork at commit
`1d50e84c8b863773cf65b1db1ee36f9a7b7d9d2f` was reviewed before coding:
[BaseReader.h](https://github.com/chronotrig/ponscripter-fork-wh/blob/1d50e84c8b863773cf65b1db1ee36f9a7b7d9d2f/src/BaseReader.h)
defines method 4, [SarReader.cpp](https://github.com/chronotrig/ponscripter-fork-wh/blob/1d50e84c8b863773cf65b1db1ee36f9a7b7d9d2f/src/SarReader.cpp)
dispatches NBZ, and [DirectReader.cpp](https://github.com/chronotrig/ponscripter-fork-wh/blob/1d50e84c8b863773cf65b1db1ee36f9a7b7d9d2f/src/DirectReader.cpp)
reads a uint32 big-endian length followed directly by libbzip2. The three file
headers credit Ogapee 2001–2006 and GPL-2.0-or-later; no source implementation
was copied or translated. The optional engine key table is excluded entirely.
The source warns about NBZ with that table; its existence does not turn this
plain standard-compression variant into permission to implement protected ones.

The new codec reads/edits explicit method 4 using only host-supplied Python
[`bz2`](https://docs.python.org/3.14/library/bz2.html), not a bundled executable
or library. [libbzip2's author manual and license](https://sourceware.org/bzip2/manual/manual.html)
were checked separately. The scope is four prefix bytes plus **one** standard
bzip2 stream; the prefix must equal the NSA directory original-length field.
Upstream instead takes the prefix as authoritative and can ignore that cached
field; divergent variants are intentionally unsupported here. Built-in bzip2
CRC checks, exact output length, EOF and no trailing/concatenated streams are
required. No further decompressed structure is interpreted.

Stored and expanded members are independently capped at 256 MiB. The new
bzip2-specific ratio budget is 32768:1 (excluding the four prefix bytes), with
input/output at most 64 KiB per block and cancellation checks throughout.
Bzip2's run-length stage can legitimately exceed a generic 1000:1 budget;
the finite ratio, absolute byte ceiling and bounded output remain independent.
The writer preserves method 4, performs bounded two-pass compression with a
SHA-256/length check and appends only changed members. Excess-ratio edits fail
before output; it does not change a member's method or add unchecked padding to
evade the budget. Identical plaintext keeps the original compressed bytes.
Unselected records/payloads are byte-preserved, including unsupported methods
and implicit extension codecs, which cannot be read or edited through this variant.
A failed read/write can leave partial staged output that the caller must discard.

Local qualified-layer evidence (2026-10-22), installation `406551 / 2540606`:
all 1011 explicit method-4 entries across four NSA files passed prefix/index
length, CRC, exact decoded size and single-stream EOF/trailing checks. Every
bzip2 header was `BZh9`. The check consumed 354,623,611 NBZ stored bytes
(including prefixes) and sent 940,128,328 decoded bytes only into SHA-256/count
sinks. It read no raw-0/other-method payloads, saved or interpreted no decoded
asset and wrote no game file. All four source identities and directory hashes
stayed unchanged. Counts/hashes only are recorded in the excluded
`nsa-nbz-digest-summary.json` artifact. These checks establish the compression
layer, not the meaning, editability or runtime acceptance of any inner image,
audio, font or scenario format.

No-op output is byte exact. Edited content is appended; only its directory
offset and lengths change. Original member ordering, names, directory padding
and untouched payload bytes survive. Adds/removals/renames are unsupported.
All reads are bounded, offsets/overlaps/portable names are checked, replacement
streams are checked for changes, and cancellation is checked between blocks.
The host must provide separate staged output and stable source streams; metadata
binding detects changed size/directory, not concurrent same-length payload edits.

The separate data-only `profile_umineko_questions` package pins the checked
`0.utf` by SHA-256. Local structural verification found 67,347 text spans from
39,814 English lines and byte-exact no-op. These codecs do not certify a complete
game: image selection, fonts/runtime acceptance and edition-specific rights
remain separate gates. See
`docs/development/game-plugin-rewrite/LEGAL_AND_SOURCES.md` and
`ENGINE_SOURCE_GATES.md`. Published tests contain only owned synthetic bytes.

## Plain caret literals and standard rasters

`vn_ponscripter:plain-caret-literals` version `1.0.0` is a separate adapter,
not an alias for the Umineko WH grammar. Configuration selects exactly
`variant: "plain-ponscripter-textgosub-label-spans-v1"`, `encoding: "utf-8"`
and one to sixteen nonoverlapping `sections` with literal `start_label` and
`end_label` (null means EOF). One explicit textgosub and the reviewed empty
click-string binding are required. Only caret-start text lines inside those
intervals are selected. Menu/command arguments, other branches, commands and
formatting/control tokens stay opaque. Keys bind physical lines and control
positions. Larger, shorter, Unicode and empty text edits preserve all other
bytes and are reparsed before export. Limits are 16 MiB and 100,000 spans.
Unknown snapshots, control injection, missing/duplicate labels, ambiguous
binding changes and overlap fail explicitly.

`vn_ponscripter:raster` version `1.0.0` delegates to the public host
`RasterImageCodec`. Select exactly `{"format":"png"}`, `jpeg`, `bmp` or `webp`.
The native layout and canvas stay fixed; nonrepresentable JPEG/palette/mask
changes can be refused. Raster admission does not imply support for SPB,
arbitrary NSA methods or unknown engine image formats. Profiles select only
the individually qualified images.

`vn_ponscripter:bmp-counted-tail2` version `1.0.0` is a separate explicit
BI_RGB24 variant for two qualified Answer Arcs members. It preserves the
noncanonical image-size hint, complete original header, row padding and two
opaque tail bytes. The ordinary raster reader stays strict. See
[its format facts](COUNTED_TAIL_BMP_FORMAT_FACTS.md); the tail's meaning and
game-runtime behavior are not inferred. Public frame state is frozen primitive
metadata and encoding reconstructs a fresh private SDK snapshot.

The new separate `profile_narcissu_1_2` data package pins the observed plain
English source branches and standard rasters. Its README describes the actual
local checks and remaining runtime/font/menu limits. Source and function review
is recorded in [NARCISSU_FORMAT_FACTS](NARCISSU_FORMAT_FACTS.md).

Existing plugin files retain their MIT license in `LICENSE`. The new
`narcissu_scenario.py` and `NARCISSU_FORMAT_FACTS.md` are GPL-3.0-only, with full
terms in `GPL-3.0.md`. No external engine implementation or game fixture
has been included. These licenses do not grant rights to original game content.


## Narcissu voice identifiers (1.6.0)

The `plain-ponscripter-textgosub-label-voice-spans-v2` variant retains the
existing English prose spans and adds a speaker for qualified native voice
cues. It requires the channel to match the voice-folder slot and the literal
cue to precede its line in the same script section. Blank and comment lines
may intervene. Any executable command breaks the association. An overridden
native voice command requires a SHA-256 pin of its reviewed original wrapper.
Voice aliases come from the original resource reference and remain exact.

## Additive exact native variants (1.5.0)

The existing source modules, format/codec IDs and native variants retain their original bytes and semantics. New independent GPL-3.0-only modules are added; the package's existing MIT notice and GPL-3.0.md remain intact. No engine implementation or game resource is bundled. These four explicit variants are never an automatic fallback:

| New public ID | Explicit variant | Native boundary |
| --- | --- | --- |
| `vn_ponscripter:nsa-stored-ordinal` | `nsa-stored-ordinal-byte-names-v1` | Original name bytes/order remain opaque; bounded stable ordinal aliases expose only separately qualified stored data. CP932 NSA behavior is unchanged. |
| `vn_ponscripter:bmp-advisory-size` | `bmp-birgb-advisory-size-preserved-v1` | Only qualified BI_RGB8/24 advisory-size shapes; exact native header/palette/padding/tail preserved. Indexed edits require a native palette color. |
| `vn_ponscripter:wide-indexed-png` | `png-indexed8-wide-native-palette-v1` | Bounded noninterlaced indexed8 PNG, up to128million pixels/64stable cropped views. Edits use an existing exact RGBA palette entry; no quantization, new colors or RGBA promotion. |
| `vn_ponscripter:ciconia-wh-en-xor84` | `ciconia-wh-en-xor84-literal-hash-v1` | One fixed XOR0x84 native serialization followed by the unchanged explicit WH English literal-hash lexer. No key parameter, autodetection or new command execution. |

The engine author describes XOR0x84 as accidental-spoiler avoidance with no security, not a license/activation mechanism: https://sekaiproject.github.io/ponscripter-fork/doc/rn01re01.html . Standard field facts for the independent image variants are Microsoft BITMAPINFOHEADER and the W3C PNG specification. This establishes functional-format evidence, not blanket legal clearance, permission to redistribute game assets or acceptance of every EULA/use. Key tables, compression filters, license/activation paths, font art and executable game code are excluded.

The exact Ciconia local resource snapshot has a complete four-source filesystem host proof for4,881image members/4,982views and22,832selected literal runs. Nine entirely zero-filled declared BMP members are excluded from image display and preserved as opaque bytes;66other nonimage members remain opaque. All native sources passed byte-exact no-op export. A combined edited export changed every selected text unit and native pixels through all three qualified image codec families; fresh native parsing recovered targets and pixels, with original sources unchanged. This is full pipeline qualification, not game runtime/font/rendering certification. Speaker semantics remain unqualified; the parser does not infer actors from sprites or story prose.

Standard JPEG/BMP exact no-ops do not promise arbitrary lossless pixel edits; the native writer can return a typed nonrepresentable refusal. The wide image similarly requires native-palette colors. Native names and nontranslated commands/gaps/trailers remain preserved. The optional disabled data profile binds four exact source fingerprints; another game edition needs its own qualification. No assets were reread or executed for source/profile staging.

## Full-gallery import

NSA, NSA/NBZ and stored-ordinal archives implement the SDK 2.25 ordered batch
read contract. A batch validates the native directory before and after reading,
checks the complete source body's SHA-256 across consumers, verifies NBZ stream
length and CRC, and emits members in the requested order. Cancellation and
consumer callbacks cannot redirect native payload reads. This keeps source
integrity checks while avoiding repeated directory parsing for every image.
Individual read and native rebuild contracts retain their explicit variants.
