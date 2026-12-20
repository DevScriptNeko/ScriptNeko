# Christmas Tina native sources

The Windows edition associated with Steam app **1049100** uses Unity
**2017.4.25f1**. Profiles pin full source SHA-256 values. No game code or assets
are distributed with these adapters. Games are not launched during qualification.

## Story

The `script` UnityFS bundle contains 37 native AdvImportBook objects. Exactly 33
contain scenario grids, with **9,246 nonempty Text-column rows** whose Command
column is empty. Row indexes, grid identities, command fields, other cells,
serialized object metadata and voice paths remain unchanged.

The additive complete-book variant preserves the exact number of literal `\n`
packets in every target. It admits ordinary percent punctuation. Unknown escape
packets and markup remain rejected. Edited cell sizes and native UTF-16 grid
length totals are recomputed, then independently parsed again.

**3,775 rows** have an explicit native Voice path prefix among `kanna`, `jin`,
`emi`, `sakura`, `kou` and `mob`. These are source group labels. In particular,
`mob` is a generic group and is not an inferred character identity.

## Raster images

An exhaustive metadata census covers 21 containers: root SerializedFiles,
extensionless levels, all six StreamingAssets Windows bundles and both engine
Resources files. It finds **2,763 positive-size game
Texture2Ds**: 765 RGBA32, 38 RGB24, 677 BC1 and 1,283 BC3. Seven additional native
Texture2Ds are zero-size placeholders. Every positive-size texture decodes and
has a byte-identical image no-op.

The stock `unity default resources` file uses Unity **2017.4.3f1**, with 39
positive-size engine textures and one zero-size placeholder. These engine
resources are separately counted, retained unchanged and not exposed as game
translation assets. `unity_builtin_extra` contains shaders and no Texture2Ds.

The large `image` bundle has one CAB node and one resS node. Its private bound is
1,152 MiB; global archive limits are unchanged. The fixed-span writer preserves
node geometry, unchanged compressed blocks and opaque objects. BC1/BC3 target
pixels must be representable by the original block palettes; arbitrary lossy
recompression is not offered.

The distinct lossless route promotes edited BC1/BC3 mip chains to native RGBA32.
It supports arbitrary target colors and alpha, retains decoded unedited mips,
and preserves original compressed bytes on an empty/equal edit. The reviewed
Unity2017 header fields are complete-image size, TextureFormat and inline-array
count; streamed descriptors retain uint32 offset/count and the original path.
Changed resources append while opaque data remains unchanged. Logical member
names do not depend on the promoted format.

The lossless route preserves a strict **uint32 resource-offset bound**. A single
resource cannot reach 4 GiB. All main-bundle mip chains promoted together would
require 4,743 MiB before preserving original data, so that oversized operation
is rejected rather than overflowing the native fields. The profile does not
claim automatic splitting into additional resource nodes.

## Loader qualification

Static metadata and IL inspection does not load CLR assemblies. The observed
Neko loader calls `AssetBundle.LoadFromFileAsync(string)` with one argument.
Unity documents CRC as an optional parameter whose default is zero:
[Unity 2017.4 API](https://docs.unity3d.com/2017.4/Documentation/ScriptReference/AssetBundle.LoadFromFileAsync.html).
The shipped native manifests and unrelated updater configuration are retained.
An observed callsite alone does not certify every loader path or gameplay.

The implementation extends existing independently implemented Unity transport
and raster adapters. Their pinned upstream format references and licenses remain
documented in the corresponding modules. No closed Utage or game implementation
was copied into these adapters.

## Contextual UI

The native ResourceManager container in `globalgamemanagers` resolves seven
TextAssets beneath `winter720/localize/text/en/`. File reference 1 resolves to
`resources.assets`. Selection follows those explicit native paths, including
objects whose internal names still end in `SC`.

The independently parsed aligned-string/PPtr container facts are documented by
[AssetStudio ResourceManager.cs](https://github.com/Perfare/AssetStudio/blob/d158e864b556b5970709c2a52e47944d53aa98a2/AssetStudio/Classes/ResourceManager.cs)
at commit `d158e864b556b5970709c2a52e47944d53aa98a2` (MIT). No implementation
was copied. The unknown ResourceManager object suffix remains read-only.

**374 values** are qualified: 35 chapter labels, 36 sound titles, 15 system
values, 12 multiline sound descriptions, 104 notebook titles, 72 notebook labels
and 100 notebook bodies. Native `msgctxt` identities and comments remain exact;
quoted continuations are joined and native newline-packet counts are preserved.
The native text fields remain UTF-8, with original names and BOMs retained.

Four notebook records have unterminated quoted lines. Their exact record chunks
are immutable SHA-256 witnesses. The separate notes variant edits the other 100
records while checking every opaque chunk on each parse and native reimport.
It does not repair the malformed records or guess their intended text.

UI and images share one native `resources.assets`/resS owner. The writer applies
canonical UI replacements after native raster promotion, preserving every other
object body and the original resource prefix. Owned tests reject ignored-context
metadata edits both at the SDK export boundary and in the native package.

## Remaining boundaries

The four opaque notebook records, movies, audio, font rendering, translated
line layout and gameplay are separate scopes. Full-game runtime certification
and public binary dependency approval are not implied by native host proofs.
