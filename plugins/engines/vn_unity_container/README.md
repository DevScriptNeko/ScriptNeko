# Plain Unity native assets

**Licensing:** this combined package includes GPL-3.0-only components and
earlier MIT-licensed components. Distribute the combined package under
GPL-3.0-only while retaining the MIT copyright and permission notice. See
the license notice, GPL-3.0.md and LICENSE in this directory.

This optional disabled engine package provides bounded independently written
public SDK codecs. Exact local editions and selections belong to separate data
profiles. Container recognition does not establish full localization or runtime
support. No game executable, Mono/IL2CPP code, model or service is loaded.

## Public contracts

The package uses pluginAPI2, SDK 2.23 minimum (optional batch archive reads). Archive, image and format
providers use API 1; the multi-file package uses Package API 2. Each provider
below has version `1.0.0`, except `csv-column` at `1.1.0`; each requires its explicit configuration.

| Provider suffix after `vn_unity_container:` | Exact variant/configuration |
| --- | --- |
| `unityfs` | `{"variant":"unityfs-6-7-raw-lz4-v1"}` |
| `unityfs-plain` | `{"variant":"unityfs-6-7-8-raw-lz4-lzma-v1"}` |
| `serialized` | `{"variant":"serialized-v17-v21-v22-windows-little-v1","unity_version":"EXACT"}` |
| `inline-raw-textures` | `{"variant":"serialized-inline-raw-textures-v1","unity_version":"EXACT"}` |
| `bundle-raw-textures` | `{"variant":"unityfs-native-raw-texture-objects-v1"}` |
| `serialized-textures` | `{"variant":"serialized-raw-textures-ress-inline-v1","unity_version":"EXACT","asset_file":"relative.assets","resource_files":["relative.assets.resS"]}` |
| `texture2d-raw` | `{"variant":"texture2d-raw-player-inline-v1","unity_version":"EXACT"}` |
| `csv-column` | `{"variant":"csv-selected-column-utf8-v1","headers":["Key","English"],"key_column":"Key","column":"English"}` |
| `somnium2-rgba-reviewed-graphics` | Package API 2: `{"variant":"somnium2-2020-rgba-reviewed-local-loader-optin-v1"}`; exact 554-file graphics/player/catalog closure |
| `somnium2-lossless-rgba32` | `{"variant":"somnium2-unity2020-lossless-bc-rgba32-optin-v1","unity_version":"2020.3.30f1"}` |
| `coffee2-native-game-graphics` | Package API 2: `{"variant":"coffee2-native-game-graphics-local-crc-v1"}`; exact 39-file graphics/loader/catalog closure |
| `coffee2-lossless-rgba32` | `{"variant":"coffee2-unity2020-lossless-native-rgba-optin-v1","unity_version":"2020.3.40f1"}` |
| `coffee1-reviewed-native-graphics` | Package API 2: `{"variant":"coffee1-unity2018-reviewed-native-graphics-v1"}`; exact 20-file graphics/player closure |
| `coffee1-lossless-rgba32` | `{"variant":"coffee1-unity2018-lossless-bc-rgba32-v1","unity_version":"2018.4.9f1"}` |
| `opus-complete-native-localization` | Package API 2: `{"variant":"opus-reviewed-complete-native-localization-v1"}`; exact 264-file graphics/text/actor/loader closure |
| `opus-lossless-rgba32` | `{"variant":"opus-unity2020-lossless-native-rgba-optin-v1","unity_version":"2020.3.35f1"}` |
| `opus-localization-english-literals` | Format API 1: `{"variant":"opus-reviewed-localization-english-literals-v1","table":"EXACT_REVIEWED_TABLE"}` |
| `corpse-factory-complete-native-localization` | Package API 2: `{"variant":"corpse-factory-reviewed-complete-native-localization-v1"}`; exact 10-file text/graphics/read-only runtime closure |
| `corpse-factory-lossless-rgba32` | `{"variant":"corpse-factory-unity2020-lossless-bc-rgba32-v1","unity_version":"2020.3.22f1"}` |
| `corpse-factory-literal-runs` | Format API 1: `{"variant":"corpse-factory-naninovel-registry1-literal-runs-v1"}` |
| `corpse-factory-default-ui-literals` | Format API 1: `{"variant":"corpse-factory-managed-text-provider-default-ui-v1"}` |
| `corpse-factory-ui-initial-text-literals` | Format API 1: `{"variant":"corpse-factory-unity2020-ugui-tmp-initial-text-v1"}` |
| `loose` | Public SDK SingleFileArchiveCodec, `{"member_name":"relative/name.png"}` |
| `raster` | Public SDK RasterImageCodec, `{"format":"png"}` or `{"format":"jpeg"}` |

The separate disabled `profile_somnium2_rgba_optin` recipes allow exact new
colours in the reviewed Somnium2 BC1/BC3/BC7 textures by appending native RGBA32
mip chains. They retain the normal profile's text/speaker routes, mask semantics
and opaque data. [Scoped field, loader and evidence contract](RGBA_PROMOTION_FACTS.md).

The Corpse Factory recipe includes the complete native print/choice fields,
explicit `AuthorId` values, managed default UI and initial uGUI/TMP labels.
Literal runs preserve rich-text tokens, dynamic expression references and
unrelated fields. The original 8-file mixed SDK test and final 10-file native
closure/fresh SDK test cover all text targets and image views; the two added
UI assemblies are read-only dependencies. Fonts, GPU rendering and gameplay
were not executed. [Exact field and qualification contract](CORPSE_FACTORY_NATIVE_FACTS.md).
Game runtime/font compatibility remains unverified; no global format or public
member-size limit changes.

The disabled `profile_coffee_talk2_localization` recipe covers all 831 positive
game-specific textures in its reviewed Coffee Talk Episode 2 edition, alongside
all 25 English-to-Polish CSV documents and native SAY speaker links. It retains
the enabled local graphics CRC by recomputing it and appending catalog options;
it never disables the check. Stock Unity resources remain outside editing.
[Scoped field, loader and evidence contract](COFFEE2_NATIVE_FACTS.md).
Native byte/pixel qualification covers Windows x64; game runtime and fonts have
not been tested by launching the game.

The disabled `profile_coffee_talk_localization` recipe combines all 558 game
textures and twelve standalone flags with the native English-to-Polish dialogue
and UI CSV contract. Its separate Unity2018 writer retains uint32 resource
descriptors and appends exact changed pixels. [Coffee Talk native scope](COFFEE1_NATIVE_FACTS.md).

The disabled `profile_opus_starsong_graphics` recipe now combines 3,586 game
textures and ten English localization tables in one native physical graph,
including shared-file simultaneous text/image writes and authored actor links.
It retains all original local loader/catalog checks and opaque control templates.
[OPUS scope, native fields and qualification contract](OPUS_NATIVE_FACTS.md).

The native package optionally accepts `resource_aliases`: exact embedded names
mapped only to explicitly supplied resource names. Embedded strings never grant
filesystem access. `unity_version` pins the complete player label. Serialized
metadata admits only little-endian Windows formats 17/21/22. Type trees and
unselected object bodies remain opaque. Raw textures admit explicit 2017.3
through 2022.3 layouts. Editor/big-endian/unknown variants are refused.

## Images and native preservation

The original raw route selects single-image2D Alpha8, RGB24, RGBA32, ARGB32 and BGRA32. The
complete mip chain must match dimensions and declared byte size. Stripped mips,
preprocessing, platform blobs, streaming-mipmap variants, nonempty mipmap-limit
groups and GPU-compressed textures remain opaque in the raw route. The separate exact-version DXT5 route is described below. Limits: 8192 pixels per axis,
128 MiB native object, 64 MiB aggregate PNG views and 512 views. Mips use tiles
of at most 2048 square without filtering or resizing. Native bottom-left rows
map to top-left editing views. Alpha8 retains white RGB view channels; RGB24
cannot introduce alpha.

Streamed pixels are projected into Unity's native positive-length inline image
array, without StreamingInfo. A changed object is appended to its SerializedFile;
only documented size/offset and total file size change. Every original body byte,
gap, trailer and resource sidecar remains byte-identical. Bundle edits append the
changed serialized node while preserving all original encoded storage blocks.
Unselected nodes/objects remain opaque. Native geometry/layout cannot change.
JPEG edits must also pass the public SDK's exact representability check.

## Literals

CSV requires the complete exact header, key and selected column. Empty keys or
selected values remain opaque. Changes replace selected cell spans while keeping
other columns, keys, quoting choices, BOM and line endings. Ordered placeholders,
markup/control delimiters and escapes must match. Unknown keys and invalid
Unicode are refused. A source-default column is described as source-default;
column order does not identify a language. The original routes infer no TextAsset or general game-script grammar,
shader, sprite-atlas geometry, animation, audio or font semantics. The separate
exact v15 marked-literal subset below requires explicit configuration.

## Snapshots, streams and bounds

Caller mappings/configurations are captured into private typed values before
callbacks. Every public/opaque snapshot field is checked against fresh native
metadata, including derived lookup tables. Read extents are captured before
writing to caller sinks. Outputs/replacements cannot alias originals or each
other, including inherited descriptors. Replacement bytes are read twice and
frozen. Virtual native output is validated before separate empty outputs are
written. Empty/equal replacements preserve complete original bytes.

Host inputs must be immutable. Profiles bind complete files with SHA-256; codec
metadata snapshots do not replace full payload fingerprints. Resource witnesses
include length and bounded first/last-byte hashes. Nested decompression caches
are operation-local, retain immutable encoded/decoded bytes, at most four blocks
and 64 MiB, and require fresh encoded bytes for hits.

Limits include 16 GiB physical/virtual files, 256 MiB nodes, 32 MiB metadata,
100,000 blocks/nodes and 64 KiB I/O. LZ4 expanded blocks are at most 4 MiB; LZMA
expanded blocks 32 MiB, stored blocks 8 MiB and dictionaries 64 MiB. LZMA uses
Python's bounded public API. Unsupported sizes/flags remain refused. No UnityCN,
encryption, key discovery, signature/integrity/fuse bypass, executable patching,
UnityWeb/UnityRaw or LZHAM exists.

UnityFS's 16-byte data hash is opaque. A nonzero value permits reads/exact no-op
but refuses changes. External loader CRCs/manifests or game-specific integrity
contracts are not invented or rewritten; profiles must exclude unestablished
loader variants. Structural preservation does not establish runtime acceptance
or redistribution rights.

## Typed bundle proof cache

The raw Texture2D bundle projection validates a closed typed copy of every
public and opaque nested snapshot field. Each use freshly binds the complete
physical source with SHA-256 and length, the exact configuration and native
context. Hits retain only immutable proof bytes, never a caller snapshot,
stream, decompressed game payload or mtime authority. At most two proof entries
share a 32 MiB retained-heap budget, including keys and diagnostic counters.
Oversized proof work uses the unchanged uncached full validator; format limits
and public codec IDs/versions remain unchanged. Cancellation and source changes
remain checked before a cold result is committed.

## Source facts and licenses

Code and synthetic fixtures were independently written after reviewing these
primary sources and licenses. No external implementation, key table, game asset
or specification text is incorporated or redistributed.

- [AssetStudio fixed commit](https://github.com/Perfare/AssetStudio/tree/d158e864b556b5970709c2a52e47944d53aa98a2),
  [MIT](https://github.com/Perfare/AssetStudio/blob/d158e864b556b5970709c2a52e47944d53aa98a2/LICENSE)
  (Radu, Perfare): BundleFile, SerializedFile/header/type/object records and
  Texture2D/Texture/TextAsset field facts.
- [Maintained Texture2D field definitions](https://github.com/aelurum/AssetStudio/blob/6b66ec74674f61d7b331d0766fc38511e9c885f3/AssetStudio/Classes/Texture2D.cs),
  [MIT](https://github.com/aelurum/AssetStudio/blob/6b66ec74674f61d7b331d0766fc38511e9c885f3/LICENSE)
  (Radu, Perfare, aelurum): explicit 2022.2 mipmap-limit flag/alignment/group
  fields. Tuanjie layouts are excluded.
- [UnityPy fixed compression facts](https://github.com/K0lb3/UnityPy/blob/417d59522a998fdee9a9c2b29fe35f3063222457/UnityPy/helpers/CompressionHelper.py),
  [MIT](https://github.com/K0lb3/UnityPy/blob/417d59522a998fdee9a9c2b29fe35f3063222457/LICENSE)
  (K0lb3): versioned flags/alignment and five LZMA property bytes followed by
  compressed data whose output size is declared by UnityFS. No decryptor is used.
- [AssetsTools.NET node fields](https://github.com/nesrak1/AssetsTools.NET/blob/2d66992b60d583d6d82dd6e278d3946cf5827286/AssetTools.NET/Standard/AssetsBundleFileFormat/AssetBundleDirectoryInfo.cs),
  fixed commit, root MIT (nesrak1): ordinary flag 0 and serialized flag 4 facts.
- [Yann Collet's LZ4 block specification](https://github.com/lz4/lz4/blob/fe68cd55b6aeeccee18f8f90f75a2809e088f2d9/doc/lz4_Block_format.md):
  literal/back-reference grammar facts. Repository licensing separates BSD-2-Clause
  library code and GPL-2.0-or-later other files; neither is redistributed.
- [Unity raw mip API](https://docs.unity3d.com/2018.4/Documentation/ScriptReference/Texture2D.LoadRawTextureData.html):
  format, channel and mip ordering facts; no Unity implementation is reused.
- [RFC 4180](https://www.rfc-editor.org/rfc/rfc4180): CSV quote/record facts only.

The existing `LICENSE` retains MIT coverage for original container/LZ4/raster
files. New SerializedFile, extended bundle, native image/package, CSV, projection,
snapshot, mapping capture and inline/bundle projection modules and new fixtures
are GPL-3.0-only; full text is in `GPL-3.0.md`. Combined distribution must satisfy
GPL-3.0-only and retain the original MIT notice.

## Verification

`python -m unittest discover -s tests -p "test_rewrite_unity*.py" -v` uses generated
native structures, not games. It checks channels/orientation, versioned layouts,
malformed bounds/compression, snapshot forgery, aliases, adversarial mappings and
output callbacks, no-op, opaque-body preservation, native edits and host flows.


## Separate2017.4.36f1 DXT5 original-palette route

Three additional providers, all1.0.0, require explicit configurations:

| Suffix | Configuration |
| --- | --- |
| `texture2d-bc3-palette` | `{"variant":"texture2d-dxt5-player-inline-palette-v1","unity_version":"2017.4.36f1"}` |
| `serialized-bc3-textures` | `{"variant":"serialized-dxt5-textures-ress-inline-palette-v1","unity_version":"2017.4.36f1","asset_file":"relative.assets","resource_files":["pixels.resS"]}` |
| `bundle-bc3-textures` | `{"variant":"unityfs-native-dxt5-texture-objects-palette-v1"}` |

This separate predicate accepts only native enum12/DXT5, exact2017.4.36f1 Windows
single2D layout and exact complete block/mip lengths. The forced fallback field
does not choose the native format. Each original mip is independently exposed
with2048pixel tiles; native bottom-left rows map to top-left editor views. Keep
native dimensions, mip identities and every unchanged view. Changing base alone
does not regenerate the other mips. No other compressed GPU format is admitted.

The SDK2.22 shared BC3 utility performs bounded standard decode and exact edits
within each original block palette. Changed colors/alpha outside those palettes
refuse; no lossy or arbitrary translated-image encoding is claimed. Empty/equal
native requests retain exact bytes. Snapshots are captured before callbacks,
checked against fresh native data and rechecked before all successful returns.

Streamed images bind only explicitly supplied resource streams, with optional
exact archive-name aliases. Changed objects append into the SerializedFile;
the original resS and old native bodies remain exact. This initial route caps
whole packages/bundles at64MiB and freshly hashes their complete sources around
graph/operation checks, with no new proof cache. All original raw route code,
IDs/configs and limits remain unchanged.

AssetStudio fixed MIT metadata declarationd158e864b556b5970709c2a52e47944d53aa98a2
identifies enum12 as DXT5. Standard BC3 facts and the bundled Pillow12.3 explicit
BCN entrypoint are documented in the shared SDK/MAGES facts. New wrappers are
GPL-3.0-only; existing MIT and GPL texts remain retained verbatim. No engine,
upstream implementation, game asset, glyph table or key is redistributed.

Owned native/image/host tests establish the codec only. External bundle manifests,
CRCs/dependency/catalog enforcement remain separate title-specific gates; no
Buried Stars changed-game profile or runtime certification follows automatically.


## Exact2021 streamed raw bundle route

Two additive providers, both1.0.0, preserve the original streamed storage form.
Existing routes and profile identities are unchanged.

| Provider suffix | Configuration |
| --- | --- |
| `bundle-2021-raw-stream64` | `{"variant":"unityfs-2021-raw-one-group-stream64-append-v1","unity_version":"2021.3.15f1","asset_file":"sharedassets0.assets","resource_file":"sharedassets0.assets.resS"}` |
| `texture2d-2021-raw-stream-envelope` | `{"variant":"texture2d-2021-raw-private-inline-envelope-v1","unity_version":"2021.3.15f1"}` |

The archive composes the existing ordinary plainUnityFS6/7/8 reader with one
explicit SerializedFile/resource-node group. The exact player label applies to
the inner Windows little-endian SerializedFile22 and raw Texture2D layout;
it is not an independent assertion about an outer packaging-tool label. Only
complete original streamed descriptors, with a uint64 offset, uint32 count,
aligned resource name, zero inline count and no unexplained object tail, are
exposed. Other objects/nodes remain opaque. Native resource names select only
the two explicitly configured supplied nodes, never filesystem paths.

The image provider receives a private inline envelope for editing. It is not
copied as game wire. Changed complete mip payloads append to the same original
resource node, with16-byte zero alignment and all original resource bytes intact.
The original same-size native descriptor changes only its uint64 resource
offset; count, path, flags and zero inline count survive. The selected object
appends to its SerializedFile, preserving all old object body bytes, unrelated
metadata, native object identities and sizes. The complete old encoded UnityFS
storage and opaque nodes are checked before output. Empty/equal requests remain
byte-identical. Nonzero opaque bundle hashes retain the existing changed-write
refusal. Structural preservation does not establish game-runtime acceptance or
permission to distribute game resources.

Independent bounds apply:16MiB each for physical input, expanded bundle storage,
and readable output;4096 exposed images;16MiB aggregate projected image-envelope
bytes;16MiB replacement batch. The aggregate bound applies even when many native
objects alias one original pixel range. Source bytes are privately captured in
two bounded complete passes. Full typed public graph/configuration capture and
source closure surround callback sequences; caller graphs are never native
operational authority. These explicit small-source bounds do not claim support
for resources with offsets above4GiB or arbitrary larger Unity bundles.

The exact existing raw channel and per-mip representability rules apply. Editing
one mip does not regenerate others. The portable owned test module
`test_rewrite_unity_streamed_2021.py` covers all five raw channel forms, shared
pixel aliases, multiple appends, count/aggregate bombs, callback-free typed
capture, cancellation, aliases, opaque preservation and complete FileIO
workspace/no-op/edit/fresh/shared-delta flow. Native qualification of a selected
local source does not automatically add a title profile or certify its content
usefulness, external loader manifests, every game asset, dialogue or runtime.


## CSV contract1.1.0: conservative percent controls

The `csv-column` provider has contract version `1.1.0`. All archive, image and
package providers remain at `1.0.0`; the engine package has version `1.8.0`.
Data profiles pin the CSV contract explicitly. A profile requiring CSV1.1.0
fails the host capability check with an older CSV provider; no unsupported
manifest dependency field is used.

Each maximal contiguous percent-prefixed word or format-looking fragment is
one opaque ordered token, including apostrophe flags. No additional formatting
dialect is interpreted. Removing or injecting a conversion suffix refuses.
A bare percent with a following character, or any percent token immediately
followed by `(`, `[`, `{` or `<`, omits the source row with an
`opaque_percent_template` diagnostic instead of offering it to translation.
The same guard rejects unqualified target suffixes. Separated ordinary text is
not claimed to belong to a template; a terminal bare percent remains allowed.
This conservative policy can reduce selected rows and requires profile-specific
requalification. It is not universal recognition of unknown format grammars.

Opaque rows, other columns, physical-row keys, native quoting, line endings and
BOM remain exact. Budgets include100000 editable units and opaque diagnostics
independently,100000 data rows plus one header (including a final row without a
newline),64MiB aggregate encoded target bytes before output joining, and the
existing native input/output limits. The independently written CSV grammar and
native archive/image routes are unchanged.


## Exact 5.3.4f1 v15 marked-literal subset

Two separate providers, both 1.0.0, require explicit recipe data. CSV stays at
contract 1.1.0; all previous image/archive/package IDs and layouts stay unchanged.

| Provider suffix | Configuration |
| --- | --- |
| `serialized-v15-534f1` | `{"variant":"serialized-v15-534f1-windows-target5-v1","unity_version":"5.3.4f1"}` |
| `marked-textasset` | `{"variant":"textasset-v15-aligned-path-marker-semicolon-utf8-v1","unity_version":"5.3.4f1","marker_prefixes":["explicit_family"]}` |

The new archive requires little-endian Windows target 5, SerializedFile 15, exact
player 5.3.4f1 and absent type trees. Signed class keys and native object records
are independently implemented; unknown/negative script-bound bodies stay opaque.
Appends preserve every old body byte and all unselected metadata. Limits include
64 MiB input/output and aggregate replacements, 70 KiB metadata and 4,096 objects.

Only aligned name/script/pathname fields, strict UTF-8 script with optional BOM,
empty pathname and no unexplained tail are admitted by the format provider.
Explicit `{family:opaque};literal` physical-line suffixes get stable keys. The
recipe selects marker families; no language, character, gender or route meaning
is inferred. This is neither general KAG interpretation nor complete dialogue
detection. Names, marker headers, line endings and unselected bytes remain exact.

Ordered controls, variables, escapes and bounded recognized percent forms must
survive. Unknown/ambiguous controls stay opaque; empty/whitespace replacements,
newlines and control injection refuse. Budgets include 1 MiB native script and
aggregate targets, 10,000 units, 100,000 lines, 65,536 characters per suffix and 100,000
controls. One private frozen source and captured typed graph remain operational
authority. Optional SDK 2.23 batch results are provisional until complete return;
mandatory final closure rejects late changes. Lean single reads retain initial
and uncancelled final native validation around a complete hashed private copy.

Portable generated-byte tests cover the parser, native preservation, callbacks,
aliases, cancellation and ordinary host/no-op/edit/fresh/shared-delta behavior.
A title profile requires separately closed native qualification. No title profile,
complete-game, graphics, font, loader or runtime claim follows from this engine
contract alone.

Exact release field order was corroborated against
[TypeTreeDumps commit 20ba06e](https://github.com/AssetRipper/TypeTreeDumps/tree/20ba06e00e0625de0e49a502c6868d6cc86d0f0b)
and the MIT AssetStudio field/alignment facts cited above. The dump repository
has no declared license: only interface facts informed original code; no dump,
generated schema, external implementation or game data is shipped. New modules
and generated fixtures are GPL-3.0-only; existing license texts remain exact.
This provenance record does not guarantee legal status.

### Unity 2020 Yarn string tables

The optional `vn_unity_container:yarn-textasset` format is pinned to
`unity2020-yarn-csv-plain-lines-v1` and Unity `2020.3.49f1`. It accepts only a
bounded, aligned UTF-8 TextAsset containing the exact CSV header
`id,text,file,node,lineNumber`. Only rows with an unambiguous `line:` ID and
plain text are editable; unrecognized IDs and potential controls remain
untouched. CSV quoting, line endings, every ID and other columns are preserved.
This format does not interpret Yarn commands, resolve runtime references,
infer source language or prove a game's complete coverage. It requires an
explicit, separately verified source profile and native export test.

The separate optional `serialized-yarn-bundle` package gates the source
language to English and verifies that every selected native table has an
`en-US` label. Its single virtual document groups repeated line IDs only when
text and source context agree. One edit is written to all matching copies;
conflicting or unqualified IDs remain protected. Other native objects and the
edition-marker file are preserved. This does not infer a game's locale mapping
or qualify unrelated tables or images.

Format facts are informed by the public [Yarn Spinner documentation](https://docs.yarnspinner.dev/2.3/guides/custom-dialogue-runner)
and [Unity serialization documentation](https://docs.unity.cn/2020.3/Documentation/Manual/script-Serialization.html).
No game text, asset or third-party implementation is distributed here.

The v17/v21/v22 SerializedFile archive also implements optional SDK batch
reads. A batch checks the native metadata before and after the operation and
hashes each requested body before, during and after callbacks. Outputs remain
provisional until batch completion. Single-member compatibility is unchanged.

### Higurashi Rei BC1 neutral subset

`texture2d-higurashi-bc1-neutral` accepts the qualified Unity 2019.4.36f1 BC1 subset only. It requires opaque PNGs, preserves original block palettes, and rejects new ambiguous selectors. It does not establish the game runtime interpretation. Other BC1 codecs are unchanged.

### WILL contextual English text and native role links

`will-story-native-roles` requires the exact original English localization,
`data` and retail level bundles. It derives stable speaker-role codes from
native `PARAM2` and letter `LNAMECODE`/`RNAMECODE` ownership, retaining both
actor-table bundles verbatim. `will-contextual-po` edits only qualified prose
values in the game's observed PO dialect; font/configuration values and an
unterminated original record remain opaque. Unknown contexts and changed
inline controls are rejected.

`will-offset-objects` retains original leading bytes around ordinary UnityFS
bundles. The exact 2017.4.5f1 image routes expose raw and palette/block-exact
BC1/BC3/BC7 projections with unchanged dimensions. There is no encrypted-bundle
route or game-runtime claim. The separate `will-offset-crunch-objects` archive
and `will-crunch-physical-objects` package also expose original CRN payloads.
They preserve native format 28/29 and append exact-block Crunch replacements,
updating only complete-image size and native streaming offset/size fields.
The ordinary WILL route remains independent of the Windows-only native helper.

The separate optional [WILL profile](../../games/steam-588040-will-a-wonderful-world/localization/README.md)
pins source hashes and documents its precise tested scope and remaining gaps.
