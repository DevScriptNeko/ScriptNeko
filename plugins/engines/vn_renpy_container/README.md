# Independent RPA-3.0, standard raster and bounded RPY/RPYC literals

Package **1.36.0**, minimum public SDK 2.25.1, disabled by default. The original
container and source-only RPY contracts remain unchanged. The raster codec also accepts explicit WebP; changed images are lossless and retain their native canvas geometry. The separate
compiled-literal format below is an inert data editor, with no Ren'Py imports,
compiler, decompiler, Python deserialization runtime or game code execution.
It does not establish complete game or runtime support.

The additional `vn_renpy_container:ico-dib32` image codec is opt-in via the
explicit `ico-dib32-alpha-zero-mask-v1` variant. It supports bounded ICO
containers with distinct, uncompressed 32-bit bottom-up DIB frames, usable
alpha and zero visible AND-mask bits; nonzero mask padding is preserved. Each
size is a separate fixed-geometry PNG view. Unchanged output is byte-exact;
edits replace only the corresponding pixel bytes and preserve directories,
headers, masks, other frames, gaps and trailer. PNG-compressed ICO frames,
other DIB depths, meaningful AND masks and all-zero alpha are refused.
The independently implemented framing follows Microsoft's public notes on
[icon directories](https://devblogs.microsoft.com/oldnewthing/20120720-00/?p=7083)
and [image resources](https://devblogs.microsoft.com/oldnewthing/20231025-00/?p=108925).
Tests also compare decoded RGBA against the separately licensed
[Pillow ICO reader](https://pillow.readthedocs.io/en/stable/handbook/image-file-formats.html#ico).

The `vn_renpy_container:ico-png` codec selects one 32-bit PNG entry using
`ico-single-rgba-png-v1`. It delegates pixel editing to the SDK raster codec.
The ICO directory keeps its original size fields and offset except for the
updated length of the embedded PNG. [Microsoft's PNG ICO format notes](https://devblogs.microsoft.com/oldnewthing/20101022-00/?p=12473).

The explicit Zodiac 7.4.1.1270 `menu-start-say-v2` dialect recognises its
qualified Menu and Say statement-start references. Use the matching
`rpyc-7.4.1.1270-source-pair-menu-start-say-v2` package variant to retain the
exact original source RPY dependency.

The Kindred Spirits `rpyc-7.1.3.1092-unlocked-python-percent-speakers-v3`
dialect preserves Unicode identifiers in native Say speaker fields. Its
editable text and ordered inline-control rules match the preceding percent
variant.

The Sona-Nyl `vn_renpy_container:sona-krkr-dialogue` codec exposes explicit
text statements and adjacent name markers from the qualified scenario. Its
`sona-krkr-7.5.3.22090809-py2-caret-v2` variant adds caret-delimited lines
with fixed token boundaries. Each edit rewrites both copies of the original
quoted text and preserves the name marker, compiled inactive slot and
provenance trailer.

The `vn_renpy_container:analogue-message-pages` format v1.0.0 exposes titles
and individual pages from exact legacy Ren'Py 6.13.11.1715 message statements.
The Analogue profile selects its English dialect `analogue-message-en-v1`.
Message authors, dates, IDs, page order, and opaque controls stay intact. The
adapter reads bounded symbolic records and writes only the corresponding native
Unicode instruction. [Ren'Py 6.13 release archives](https://www.renpy.org/release/6.13).

The explicit `vn_renpy_container:analogue-legacy-ui` format v1.0.0 selects
direct text arguments in two fingerprinted legacy screen files. It preserves
native text controls, dynamic expressions, unselected instructions and source
trailer bytes. Non-ASCII labels use the native Unicode slot value. Rendering
and font coverage remain untested.

The explicit `rpyc-7.5.3.22090809-py2-unlocked-literals-menu-start-say-v3`
variant admits only the qualified `Say` self-edge and `Menu` to known `Say`
`statement_start` reference; other opaque paths remain protected.

For the separately qualified Fatal Twelve dialect,
`rpyc-7.3.5.606-unlocked-literals-menu-start-say-percent-s-v5` additionally
preserves exact `%s` tokens as ordered opaque controls; it does not evaluate
substitutions or admit other unsupported percent conversions.

The opt-in `rpyc-7.1.1.929-unlocked-english-percent-v2` variant additionally
preserves the exact observed `%s`, `%r`, `%d`, `%m`, `%Y`, `%H` and `%M`
tokens, including their count and order. It never evaluates them. Unknown
conversion syntax, empty braces and ambiguous standalone percent signs stay
read-only. Python's public [format operations](https://docs.python.org/2/library/stdtypes.html#string-formatting-operations)
and [date formatting reference](https://docs.python.org/2/library/datetime.html#strftime-and-strptime-behavior)
document these token families; the editor treats them as opaque bytes.

The exact DDLC word-list and plain-note adapters expose the observed text fields
while preserving scoring, empty lines and original delimiters. They are selected
only by explicit versioned profile rules. See [DDLC_POEMWORDS_FACTS](DDLC_POEMWORDS_FACTS.md)
for controls, encoding, original-based host checks and runtime/font limitations.

The explicit Python 3 Ren'Py 8.0.3 compiled-literal selection is documented in
`RPYC_803_FORMAT_FACTS.md`; it does not authorize unknown 8.x variants.

## Editable-only managed import

`vn_renpy_container:rpyc-editable` contract **1.0.0** accepts the same explicit
dialect configs as the full `rpyc` adapter. It imports only units whose parent
span is proven editable, preserving their keys/order, original native bytes and
diagnostics. Read-only literals remain opaque native instructions outside
ordinary managed entries and AI candidate selection. The full parent remains
available separately for inspection and canonical paired-source verification.
The facade freshly validates its snapshot and delegates only admitted targets
to the unchanged full writer; hidden instructions remain byte-exact. See
`EDITABLE_RPYC_FORMAT_FACTS.md` for the import-policy and proof boundaries.

The original components retain their MIT license in `LICENSE`. The combined `archive.py`, `compiled.py` and `compiled_graph.py` modules
and their new contributions, including `ico_dib32.py`, use GPL-3.0-only,
with the original MIT notice retained; complete GPL terms are in `COPYING.md`.
The package does not include upstream Ren'Py code or game resources.

## Bounded directory reuse for large graphics profiles

Repeated member reads reuse at most two validated directories within a shared
32 MiB cache budget per codec instance. Each operation first rereads the source
size, literal header and complete compressed directory. Exact encoded metadata
and parser configuration select a cache entry; a stream identity, timestamp or
hash alone never admits reuse. Retained facts are builtin immutable values,
separate from returned public/private snapshot objects.

All caller snapshot fields, each member, its private extent and lookup binding
are still checked against canonical facts before and after member transport.
Changed headers are rejected before dependent directory reads. Oversized
directories work without retention. Disabling cancellation or skipping source,
replacement and output validation is not part of this optimization. Archive
and format versions, wire layouts and accepted parser dialects remain explicit.

## Additional exact compiled dialects

The same `vn_renpy_container:rpyc` version **1.0.0** now also accepts these
explicit configs. Existing configs and their strict
symbolic-container refusals remain unchanged:

- `rpyc-6.13.11.1715-unlocked-literals-v1`
- `rpyc-6.99.14.3.3347-unlocked-literals-v1`
- `rpyc-7.1.0.882-unlocked-literals-v1`
- `rpyc-7.1.1.929-unlocked-literals-v1`
- `rpyc-7.1.3.1092-unlocked-literals-v1`
- `rpyc-7.3.2.320-unlocked-literals-v1`
- `rpyc-7.3.5.606-unlocked-literals-v1`
- `rpyc-7.3.5.606-unlocked-literals-menu-start-say-v4`
- `rpyc-7.4.1.1270-unlocked-literals-v1`
- `rpyc-7.4.4.1439-unlocked-literals-v1`
- `rpyc-7.4.5.1648-unlocked-literals-menu-selfref-v2`
- `rpyc-7.4.11.2266-unlocked-literals-menu-selfref-v2`
- `rpyc-7.5.3.22090809-py2-unlocked-literals-v1`
- `rpyc-8.1.3.23091805-py3-unlocked-literals-menu-selfref-v2`
- `rpyc-8.3.0.24082114-py3-unlocked-literals-v1`

The explicitly listed 7.4.1, 7.4.4, 7.4.5 and 7.4.11 routes additionally record bounded canonical ASCII INT
scalar instructions. No pickle runtime or symbol resolution is used. See
`ASCII_INT_FORMAT_FACTS.md` for strict line/numeric bounds and primary facts.
The required7.4.1 RPY counterpart is an opaque digest dependency in the separate
complete physical-pair package route, never an evaluated localization input.

Each config contains exactly `{"variant":"the-exact-name-above"}`. A matching
runtime/loader witness is required for a profile; RPC2 or script-version
5003000 alone does not select a dialect. There is no unknown-version or 8.x
fallback. Archived RPY remains an ineffective source route under these loaders.

For the added configs only, unresolved symbolic object item operations are
retained as separate opaque edges. Even an empty mutation makes its target and
all constructor/state/item descendants read-only. Classes and methods are never
resolved, imported or invoked. Direct known Unicode Say/Menu/TranslateString
fields remain eligible only when they have no opaque alias. Original instruction
bytes outside edited literals, inactive slot and source-digest provenance remain
exact. Existing hard limits, lock refusals and cancellation apply unchanged.
New speaker context is limited to simple identifiers at most256characters.

The pinned author commits, per-file MIT notices, loading/AST facts and owned
safety tests are documented in [ADDED_RPYC_FORMAT_FACTS](ADDED_RPYC_FORMAT_FACTS.md).
Native per-title corpus/host proof is separate from format support and complete
dialogue, runtime or font acceptance. No game resource or external implementation
is distributed.

## Compiled literals for two qualified Ren'Py 6.x dialects

`vn_renpy_container:rpyc` version `1.0.0` requires exactly one explicit config:
`{"variant":"rpyc-6.16.5.525-unlocked-literals-v1"}` or
`{"variant":"rpyc-6.99.12.4.2187-unlocked-literals-v1"}`. The first uses zlib
and the existing source-digest trailer; the second uses the active RPC2 slot 2,
preserving inactive slot 1 and source provenance. Only the ordinary `unlocked`
metadata marker is accepted. No lock is removed, replaced or recovered.

The independent bounded symbolic instruction grammar retains objects, memo
aliases, opaque states and opcodes as data. Only direct Unicode instructions
used exclusively by qualified Say/Menu/TranslateString fields can change.
Unknown class/container uses, shared opaque aliases and unsupported controls
remain readable but cannot be edited. Control tokens stay verbatim and ordered;
growing and empty text are supported only within the documented syntax. Every
render reparses the original and verifies the complete canonical snapshot.
An empty or equal replacement is byte-exact; a changed export reparses its own
output and preserves all other instructions. Literal edits do not translate
Python expressions, generated text, labels, code, media, fonts or game logic.

Sources and per-file license findings were recorded before implementation in
[RPYC_FORMAT_FACTS](RPYC_FORMAT_FACTS.md).
No upstream implementation, game object, script, fixture or resource is bundled.
Parsing is bounded to 64 MiB, 510000 graph nodes, 500000 memo entries, 2 million edges,
4 million instructions and 100000 projected literals. `vn_renpy_container:loose`
version `1.0.0` separately wraps the public `SingleFileArchiveCodec` with an
exact `member_name`, for qualified loose files. Existing RPA variants remain
separate and pinned.

## Original opaque RPA transport

Explicit variant: `{"variant":"rpa-3.0-single-segment-data-v1"}`;
codec `vn_renpy_container:rpa3` version 1.0.1. This is opaque archive transport, without
RPY/RPYC interpretation, game execution, bytecode, image/font interpretation or
a game profile. The separate source format below does not change that contract.

The source gate was checked before implementation: Ren'Py author Tom Rothamel,
commit `f5c62227489ba60939432f0a33dd7eceb6d83b54`,
[loader.py](https://github.com/renpy/renpy/blob/f5c62227489ba60939432f0a33dd7eceb6d83b54/renpy/loader.py)
and [archiver.rpy](https://github.com/renpy/renpy/blob/f5c62227489ba60939432f0a33dd7eceb6d83b54/launcher/game/archiver.rpy),
each with its own MIT header. No upstream implementation was copied/adapted.
The [official archive documentation](https://www.renpy.org/doc/html/build.html#archives)
describes discouraging casual copying. The standard metadata XOR value is
public in the header: this codec applies that public numeric representation,
without recovering secrets or accessing EXE keys/accounts/licensing services.
That technical fact does not by itself decide whether a particular measure
is effective protection in law. Engine/tool licensing gives no rights to
game content and is no guarantee of legality. Custom formats and filters are
excluded; no original game data or external implementation is bundled.

Own data-only VM facts also follow [Python's protocol documentation](https://docs.python.org/3/library/pickle.html),
[PEP3154 framing](https://peps.python.org/pep-3154/) and the documented opcode
descriptions in CPython 3.14 `Lib/pickletools.py`. No serialization runtime is
used to load an index. Only explicitly listed primitive integer/string/bytes,
dictionary/list/tuple, mark, memo and frame operations are implemented.
Code/object construction/import/call/buffer opcodes are refused. Container
memo references, cycles, aliases, duplicate keys and unknown operations fail.
Supported pickle protocol headers are 2/3/4/5; unsupported representations
fail rather than invoke a compatibility helper. Text/binary string operands
are bounded and strictly decoded; frame boundaries and STOP/trailing are exact.

The accepted root is a dictionary of portable names to exactly one segment:
`[(offset,length)]` or `[(offset,length,empty_prefix)]`. Nonempty prefixes,
extra fields, multiple segments, negative/oversized numbers, aliased offsets
and overlapping payload extents are refused. The codec reads only the 34-byte
header and the compressed index during inspection; member bodies stay opaque.
Budgets: archive 16 GiB; member 256 MiB; compressed/expanded index 32 MiB each;
index expansion ratio 1000; members 100000; VM operations 2 million, values 500000,
memo 500000, stack 8192, nesting 64, string operands 4096 bytes. Reads/writes 64 KiB.
Standard zlib framing/Adler32, exact EOF and trailing checks apply to the index.

No-op and equal replacements copy the original verbatim. Changed members are
appended after the complete old archive, then an own protocol4 data-only index
is written; the public header index offset changes. Existing orphan/padding
bytes, original member order/names and unedited body bytes remain intact.
Empty appended members reserve one opaque padding byte to keep unique offsets.
Replacement streams are hashed and rechecked. A canonical metadata reinspection
binds every derived entry, not just the raw index digest. Host-owned source
snapshots must remain immutable: this codec detects metadata/length changes,
not every same-size mutation of an unselected member body.

Synthetic fixtures and adversarial tests are original owned data. Passing them
does not certify a game's runtime acceptance or authorize redistributing assets.
Local index-only findings, if available, are recorded separately; they do not
establish that a game's archive contains editable RPY.

Local metadata evidence (2026-10-22, Slay the Princess build 1989271/20449401):
the guarded header/index reader accepted 8211 members, protocol 5, one segment
and an empty prefix per record. Compressed index 124603 B, expanded 626365 B.
Extension counts: 1002 RPY, 1003 RPYC, 5644 PNG, 440 JPG, 1 JPEG, 62 OGG, 4 WAV, 55 WEBM.
In that initial index-only probe, only 124671 B were read including repeated header bytes; all requested reads
were constrained to the header or final index. No member contents, game RPY,
RPYC, media or fonts were read. Source size/mtime/file identity stayed equal.
This establishes the index layout, not RPY grammar or runtime acceptance.
In particular, the official [script loader](https://github.com/renpy/renpy/blob/f5c62227489ba60939432f0a33dd7eceb6d83b54/renpy/script.py)
selects compiled scripts when loading from archives; an RPY entry inside RPA
is not evidence that editing it changes a game's executed dialogue. At that initial index-only checkpoint, RPYC editing was excluded. The
current package separately registers the two bounded unlocked RPYC dialects
described above; this does not qualify a Slay the Princess compiled dialect.
Decompilation and executable/runtime modifications remain excluded.

A separate read-only transport proof (`rpa3-stream-smoke.json`) streamed three
small members to digest sinks as opaque bytes, without interpreting images.
The full 7,537,682,380-byte archive then passed a byte-identical no-op into a
SHA-256 sink; a repeated full source hash was unchanged. No archive copy,
translated source or media output was persisted. This qualifies actual raw
transport/no-op separately from the source-editing and runtime gates below.

## Separate source-only RPY format

`vn_renpy_container:rpy` version `1.0.0` is an independent literal editor for
already plain UTF-8 RPY sources, not a compiler or runtime integration. Its
explicit config is
`{"variant":"rpy-8.0.3-source-literals-v1","characters":["owned_character"]}`.
Use an empty character list for narration/menu/translation-string literals
only. Character identifiers must be explicitly qualified by the caller;
unknown identifiers are never inferred to be speakers.

The reviewed historical dialect is Ren'Py `8.0.3.22090809`, commit
[`23e313d5e0376c9a1b13ae6beb7861368f8acc5b`](https://github.com/renpy/renpy/tree/23e313d5e0376c9a1b13ae6beb7861368f8acc5b).
Its [parser.py](https://github.com/renpy/renpy/blob/23e313d5e0376c9a1b13ae6beb7861368f8acc5b/renpy/parser.py)
and [script.py](https://github.com/renpy/renpy/blob/23e313d5e0376c9a1b13ae6beb7861368f8acc5b/renpy/script.py)
each carry Tom Rothamel's own MIT header. The versioned source facts and local
runtime witness are in [RPY_SOURCE_EDITING_FACTS.md](../../../docs/development/game-plugin-rewrite/RPY_SOURCE_EDITING_FACTS.md).
No upstream implementation is incorporated.

Eligible contexts are simple top-level labels, dialogue translation blocks,
their ordinary if/elif/else/while blocks, exact `menu:` captions/choices, and
unambiguous same-indent `old`/`new` pairs in `translate language strings:`.
Only the `new` value is editable in a pair; the original `old` anchor stays
byte-for-byte intact. Existing nonblank `new` text is the unit's source;
this is not a bilingual template filler. A say must be one ordinary single or
double quoted literal, optionally preceded by a configured simple character.
Say attributes, arguments, tails, conditional/argument menu choices, raw and
triple strings, Python, screen, ATL and unknown blocks remain opaque.
This is deliberately not a complete Ren'Py grammar or syntax validator.

Physical-line keys remain stable through growth and explicit empty targets.
Only the interior of a selected quoted literal can change; BOM, physical
line endings, indentation, quote delimiters, comments, identifiers and other
bytes remain intact. The writer escapes quotes, backslashes, newlines and
whitespace according to the selected dialect. It reparses the original bytes
and the result, using fresh spans rather than caller-replaced private state.
Raw brace tags, simple bracket interpolation and escaped `{{`, `[[`, `%%`
tokens must remain identical and ordered; complex/unknown interpolation,
percent substitution and malformed controls are omitted. Explicit empty
targets retain all protected tokens and remove the unit from extraction.

Budgets: 16 MiB source/output, 1 MiB decoded UTF-8 per editable source literal,
1 MiB per encoded replacement, 100000 units,
500000 physical lines, 128 expression/indentation levels and 256 configured
character identifiers. Strict UTF-8, optional UTF-8 BOM and LF/CRLF only;
tab indentation and binary controls are refused. No eval, AST, marshal,
RPYC access, compilation, game execution or automatic network is involved.

The local source-only probe selects native `scripts/` and Polish `tl/polish/`
RPY only; it does not establish runtime translation support. In particular,
the checked local loader follows the same archive branch as the versioned
primary source: packed RPY is not selected for execution. No Slay the Princess
game profile, loose overlay, compiled-file removal or runtime-effect claim is
provided by this source component.

The private guarded source-only qualification covered all 149 selected files
(11304956 B): empty/equal no-op remained byte-identical. With `characters:[]`,
it exposed 178 native units in 33 files and 2236 Polish units in 67 files;
unsupported/blank literal diagnostics were 211 and 458 respectively. In each
of those 100 files an owned replacement and an empty target passed in RAM,
retaining later keys and all bytes outside the selected literal interior.
No modified game source or archive was written. These are source-format
results, not completeness or runtime translation certification.

## Separate Python2-compatible RPA3 transport

`vn_renpy_container:rpa3-py2` version **1.0.0** requires exactly:

```json
{"variant":"rpa-3.0-python2-single-segment-v1"}
```

It admits **protocol2 source indices only**, with the same standard 34-byte
RPA3 header, single-segment/empty-prefix restrictions and all native bounds
above. The independent index writer emits protocol2 opcodes, UTF-8
`BINUNICODE` names and a legacy empty `SHORT_BINSTRING` prefix. It does not
emit protocol3 `SHORT_BINBYTES`, protocol4 frames or modern memo opcodes.
The original `rpa3` variant still emits its existing protocol4 representation;
the two explicit contracts must not be substituted automatically.

Historical Ren'Py Python2 `cPickle` output can begin memo positions at 1.
Only the new codec selects a bounded sparse memo dictionary in the own
data-only VM: unique positions below 500000 and at most 500000 entries.
Overwrites, undefined references, container aliases/cycles, constructors,
imports, object calls and unsupported opcodes remain refused. The original
codec retains its strict dense memo policy. These source differences are
representation rules, not evidence of protection or corruption.

Primary facts reviewed before implementation:

- Ren'Py **6.99.12.4.2187**, commit
  [`e60f170f7f5c152b4f656b5fe94ccc7ed4b2c3d2`](https://github.com/renpy/renpy/tree/e60f170f7f5c152b4f656b5fe94ccc7ed4b2c3d2),
  `renpy/loader.py` and `launcher/game/archiver.rpy`; per-file MIT notices,
  Tom Rothamel 2004–2017. Standard framing, public header key, zlib and tuple
  fields are format facts only; no upstream implementation is incorporated.
- Ren'Py **6.16.5.525**, commit
  [`4967862763b6e78e4fd76f529fa609a4bc8d7041`](https://github.com/renpy/renpy/tree/4967862763b6e78e4fd76f529fa609a4bc8d7041),
  `renpy/loader.py` with an explicit MIT notice. Historical archiver refers
  to a missing `LICENSE.txt`; `sphinx/source/license.rst` separately states
  the overall MIT terms with dependency exceptions. No archiver code is used;
  this per-file provenance limitation is not concealed.
- CPython **2.7.18**, commit
  [`8d21aa21f2cbc6d50aab3f420bb23be1d081dac4`](https://github.com/python/cpython/tree/8d21aa21f2cbc6d50aab3f420bb23be1d081dac4),
  `Lib/pickle.py`: highest protocol2, `BINPUT`/`LONG_BINPUT` numeric memo
  semantics, `BINUNICODE`, `SHORT_BINSTRING`, integer and tuple opcodes.
  Facts only; no serialization runtime is used for untrusted indices.

The writer preserves original bytes for no-op/equal replacements and appends
changes under the same conservative transport rules. Format compatibility
with a historical loader is not a game runtime test. A separate profile and
full source fingerprint must establish the edition and inner image formats.

Both RPA transports validate the exact API and scalar types, caller-derived
records and hidden key lookup against a fresh canonical parse. Native copying
uses separate private records and captures offsets before caller output
callbacks can run; rebuilding likewise uses only private canonical records.
The final source header/index is bound to the operation's original metadata.
The original codec's patch version 1.0.1 tightens forged-snapshot refusals
without changing accepted ordinary archive bytes or its wire representation.
Both transports also support the optional synchronous batch-read protocol:
requested bodies are hashed before output, checked while copied and checked
again after callbacks. Outputs remain provisional until metadata and index
closure succeeds. Single-member reads and native archive layouts are unchanged.


The explicit `ico-dib32-alpha-zero-mask-xor-size-v2` variant additionally
accepts `biSizeImage` equal to the exact 32-bit XOR bitmap size; version v1
remains unchanged. Both variants still require the same bounded DIB, alpha
channel, zero visible AND mask, fixed frame geometry and preservation checks.
The BITMAPINFOHEADER image-size field is described in [Microsoft's reference](https://learn.microsoft.com/en-us/windows/win32/api/wingdi/ns-wingdi-bitmapinfoheader).


The explicit `rpyc-7.1.3.1092-unlocked-python-percent-v2` variant retains the
previous 7.1.3 grammar and protects the observed `%s`, `%r`, `%d`, `%b`, `%H`
and `%M` tokens as ordered opaque controls. It does not evaluate formatting.
Unknown percent forms and empty brace placeholders remain read-only; previous
variants remain unchanged.


The explicit `vn_renpy_container:aseprite-layers` codec variant
`aseprite-rgba-one-frame-normal-layers-v1` accepts only a bounded, single-frame,
32-bit RGBA Aseprite file with ungrouped normal layers and one zlib-compressed
cel per layer. Each cel is exposed as a separate fixed-size image named by
layer index; positions, visibility, other chunks and color metadata remain
unchanged. Unsupported chunk types, grouping, transforms, animation and linked
cels are refused. See the [Aseprite file specification](https://github.com/aseprite/aseprite/blob/main/docs/ase-file-specs.md).


## Isolated large RPYC format (partial, resource intensive)

The opt-in `vn_renpy_container:rpyc-large-isolated` format accepts the
`rpyc-7.4.4.1439-large-isolated-v1` and
`rpyc-7.4.4.1439-large-isolated-menu-selfref-v2` variants. The second treats
only a Menu node's direct `statement_start` self-reference as a known edge;
other opaque paths remain protected. Parsing and editing run in a
separate, memory- and CPU-limited local process; only one such worker may run
at a time. Unsupported process controls fail closed. The worker does not run
game code or Python pickle payloads. Its wall-time limit is 300 seconds per
operation and its process/job memory limit is 3 GiB; large files can take
minutes. Windows and Linux x86-64 have been tested; other environments require
separate qualification. Cancelling native workspace creation or export stops
the worker, but publication is a separate non-cancellable durability boundary.
Opaque aliases, unsupported syntax and resources outside the profile stay
unchanged; this format is not evidence of in-game behavior.

## Standard PNG/JPEG/WebP image capability

`vn_renpy_container:raster` version **1.0.0** delegates to the existing public
SDK `RasterImageCodec`. Its config selects exactly `{"format":"png"}`,
`{"format":"jpeg"}` or `{"format":"webp"}`; mismatched signatures and
other formats fail.
It does not load Ren'Py code or interpret scripts, proprietary image data,
fonts, movies or audio. The host supplies the standard raster implementation;
no additional binary dependency or upstream code is bundled here.

Empty/equal views preserve the original byte sequence. Same-canvas edits
retain the SDK's native metadata and exact pixel-representability rules;
unsupported edits are refused. In particular, arbitrary JPEG pixel edits
must not be advertised as lossless or always writable. Profile qualification
records whole-image decode/no-op separately from selected edited round trips
and runtime behavior. No game assets are included in this package or tests.
Changed WebP output uses the SDK's lossless encoding and exact RGBA checks;
whether a particular game accepts that encoding must be qualified separately.

## Locally observed fault 6.99.13 literals

The explicit config `rpyc-fault-6.99.13-observed-unlocked-literals-v1` supports the same bounded, unlocked RPC2 literal grammar as the existing 6.99.12 route. Unknown symbolic shapes are refused. Game profiles must separately qualify and fingerprint their inputs; this format does not establish runtime acceptance, font coverage, or complete dialogue support.

The locally observed fault runtime contains 6.99.13 version strings. Comparison with the [official Ren'Py 6.99.13 SDK](https://www.renpy.org/release/6.99.13) is consistent with the same release family but does not prove an exact build or runtime identity; the SDK's build number is not attributed to the game. Ren'Py's [official license documentation](https://www.renpy.org/doc/html/license.html) identifies most of Ren'Py as MIT-licensed and notes LGPL-derived portions and other component licenses. The 6.99.13 SDK is a separate reference distribution; no SDK source, game code, game assets or external implementation is distributed here. Only the separately fingerprinted local scenario inputs were qualified.


### Locally observed Ren'Py 7.4.4.1439

`rpyc-7.4.4.1439-unlocked-literals-v1` is a separately selected RPYC variant, using the same bounded ASCII `INT` handling as the explicit 7.4.1 variant. Parsing remains inert: no pickle execution, game-code execution, decompilation, lock modification or key recovery. Unrecognized instructions and alias/control cases remain opaque; size, node and operation budgets still apply. The variant is opt-in and does not automatically establish a game's engine version.

The supplied Sekimeiya archive was locally associated with 7.4.4.1439 using runtime version markers and [Ren'Py's official 7.4.4 release](https://www.renpy.org/release/7.4.4). Official 7.4.4 loader behavior for archived versus loose scripts was consulted from the versioned source distribution; no upstream source code was copied. Runtime files are not pinned by the tips profile, so this association and loader behavior do not guarantee every installation with the same archive behaves identically. The qualified profile covers one `tips.rpyc`, not the main story, which exceeded the graph budget. Native no-op, a bounded literal edit and archive/delta reimport on a private copy do not establish in-game runtime compatibility or rights to redistribute game assets.

## Exact menu self-reference variants

`rpyc-7.3.5.606-unlocked-literals-menu-selfref-v2` and
`rpyc-8.3.0.24082114-py3-unlocked-literals-menu-selfref-v2` admit an
explicit `Menu.statement_start` only when it points to the same Menu node.
That self-edge introduces no additional externally reachable object; all
independent opaque paths, shared parents, unrelated fields, non-self cycles,
controls and existing bounds remain protected. Previously named configurations
retain their original behavior. These variants do not establish full game,
font or runtime support.

The independently witnessed `rpyc-7.3.4.596-unlocked-literals-menu-selfref-v2` config admits the same exact self-reference only. Other 7.3.4 configurations are not inferred. The Caffeine source corpus and real-game runtime remain separately qualified.

## Native optimized Say records in the qualified 8.3.0 corpus

Provider 1.30 adds the explicit
`rpyc-8.3.0.24082114-py3-unlocked-translatesay-v3` dialect. It includes direct
Unicode `TranslateSay.what` fields and native actor identifiers under the same
exclusive-use, alias, control and metadata protection as ordinary Say fields.
The optimized class is opaque under earlier variants. Translation identifiers,
locale metadata, code and expressions remain unchanged and are never executed.
The complete Amrilato base census found 9,652 editable fields across 53 native
scripts (34 contain editable fields); every editable field passed a grown-text
native round trip. Separate locale branches and generated text are outside
that profile. Native host checks do not establish in-game acceptance.

The independently observed class and declaration shapes were checked against
the official, MIT-licensed [RenPy 8.3.0.24082114 AST definitions](https://github.com/renpy/renpy/blob/8.3.0.24082114/renpy/ast.py).
No upstream implementation was copied or executed. The parser remains an
independent, bounded reader of inert records.

## Character names from fingerprinted native declarations

Provider 1.31 also registers `vn_renpy_container:rpyc-character-names`.
Its configuration contains the admitted native `variant`, a bounded `names`
mapping from native actor identifier to literal display name, and `definitions`
mapping native declaration-member paths to SHA-256 digests. Recipe authors
must independently verify those literal declarations inside the exact pinned
source container. The provenance mapping is audited metadata, not a replacement
for the recipe's container fingerprints or permission to evaluate game code.

This format changes UI speaker metadata only. Unresolved roles retain their
original identifiers. Equal literal labels on different aliases are displayed
with the native alias in brackets, preserving separate role identities.
Matching names alone never establishes that two roles are the same person.
Audited labels may use original string literals inside the documented native
`_()` or `__()` translation markers. Translation calls and runtime locale
selection are not executed. Dynamic names, unknown inherited dynamic settings,
arbitrary functions and interpolated values remain unresolved.
Native output retains the original RPYC format and
actor identifiers; names, expressions and other AST fields are never rewritten.
Changed document snapshots, mappings and declaration provenance are rejected
on export. Never infer dynamic names or external character identities.

## Lossless artwork edits with the qualified SDL_image loader

Provider 1.32 adds the separate opt-in image codec
`vn_renpy_container:jpeg-png-lossless` 1.0.0, selected only by
`renpy-7.3.5-pygame-sdl2-2.1.0-sdl-image-2.0.1-jpeg-png-v1`.
An unchanged JPEG remains byte-identical. An edited opaque image is encoded
as lossless RGB PNG while retaining the original archive member name,
including its `.jpg` suffix. Subsequent edits read the PNG signature directly.
Dimensions and every resulting RGBA pixel are checked; alpha edits are refused.
The ordinary raster/JPEG codec retains its existing exact-JPEG behavior.

This contract requires the qualified loader, not merely a RenPy version string.
The [official RenPy 7.3.5 SDK](https://www.renpy.org/dl/7.3.5/), its exact
[pygame_sdl2 source distribution](https://www.renpy.org/dl/7.3.5/pygame_sdl2-2.1.0-for-renpy-7.3.5.tar.gz),
and the SDL_image 2.0.1 [typed dispatcher](https://github.com/libsdl-org/SDL_image/blob/release-2.0.1/IMG.c)
and [PNG detector/decoder](https://github.com/libsdl-org/SDL_image/blob/release-2.0.1/IMG_png.c)
establish that PNG magic selects the PNG decoder even with a JPEG filename hint.
The Windows PNG decoder does not apply gamma, ICC or EXIF orientation transforms.
The source was inspected; no upstream implementation was copied.

Promotion recipes pin the separately audited Windows i686 `SDL2_image.dll`,
pygame_sdl2 `image.pyd` and `version.pyo`, and `renpy/display/pgrender.py`
as read-only passthrough inputs. Their hashes match the official SDK exactly;
static import tables confirm the generic SDL_image loading route. Provide the
installed game folder including those files. A different loader is refused
by its source fingerprint. The API 2 package codec
`vn_renpy_container:rpa3-qualified-image-loader` requires the RPA and all four
loader files together; subset selection cannot omit these dependencies.
These files are never edited or given patch payloads.
Other Windows builds, Linux and macOS loaders need separate qualification.
No game or original native binary was executed during this qualification.

Original JPEG APP/COM segments and allowed zero padding are preserved exactly
in a bounded private PNG ancillary chunk. ICC, EXIF, density and comments also
use standard PNG metadata where applicable. Nontrivial EXIF orientation,
unqualified color modes, invalid metadata and unknown trailing data are refused
for edits; byte-identical no-op remains available. This avoids lossy JPEG
recompression without silently discarding original metadata.

### Explicit RenPy 6.99.12.4 rendered literals

The optional exact `legacy_render_literals` configuration activates
exclusive literal edit paths for native Show statements with explicit tags,
static direct ATL child Text, and the literal store.config/name definition.
The show expression name mirror is replaced together with the expression.
Older display profiles retain their pinned projection when the option is
absent. Inert static parse and fresh export readback are independent of game
execution.

The Fatal Twelve English two-RPA package reads authored speaker labels from the exact installed system declarations. It preserves the original stable labels while the English display lexicon remains independently editable. The projected declarations stay in local workspaces and never enter a native export.

The exact fault Japanese profile combines authored character labels with direct native screen text. It preserves shared local translation lookup keys and renders edited expressions as Python 2 Unicode literals.

Fault milestone two derives exact Japanese actor labels locally. Nameless and conflicting aliases retain the original authored aliases.

Sound of Drop reads authored base Character names from the exact local source while retaining the editable English display lexicon. Continuations retain the native `extend` alias.
