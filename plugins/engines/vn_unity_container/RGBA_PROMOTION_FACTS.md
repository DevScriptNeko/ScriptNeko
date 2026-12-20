# Scoped lossless RGBA32 promotion

This opt-in route is separate from the existing BC palette-preserving codecs.
It covers the reviewed local Windows files for **AI: THE SOMNIUM FILES — nirvanA
Initiative** (Steam app ID `1449200`, Unity `2020.3.30f1`). It does not change
another game's layout, writable format set, or public archive size limits.

## Native contract

- All mip levels of BC1, BC3 and BC7 textures decode to their exact RGBA8 pixels.
  Edited textures use native Unity format `RGBA32` (`4`). No BC re-quantization
  or palette restriction applies to this opt-in path.
- The mip count, dimensions, sampler settings, colour-space fields, native name,
  and opaque descriptor fields remain unchanged. Only the reviewed format,
  complete payload size, inline array size, and streamed offset/size change.
- Streamed objects stay streamed. New pixels append to the original named
  resource. Original resource bytes, unused ranges and gaps remain unchanged.
- Modified serialized objects append through the existing bounded native
  SerializedFile writer. Original object bodies remain intact.
- Bundle rebuilding retains the entire original packed-data stream and virtual
  data, including unreferenced bytes. Modified node bodies append; unchanged
  encoded blocks are reused where possible. Native block/node tables and file
  lengths are rebuilt and reparsed before output.
- A nonzero, unqualified UnityFS metadata digest blocks a changed rebuild. It is
  never silently cleared or carried into different data. Complete virtual-stream
  CRC calculation includes gaps, not just referenced nodes.
- Derived member names and image frame identities remain stable after promotion.
  An unchanged image retains its original compressed format and bytes.
- Alpha8 mask semantics and RGB24 alpha constraints remain unchanged. HDR
  formats are outside this route.

## Source and loader boundary

The public API 2 package owns all 549 graphics groups (552 physical files), plus
one read-only copy of `UnityPlayer.dll` and the Addressables catalog. The
`somnium2_rgba_scope.json` metadata lists the exact source names and the reviewed
loader/catalog SHA-256 values. Neither read-only file is editable or executed.
The game profile also fingerprints the original graphics files.

The reviewed graphics catalog uses local loading without CRC enforcement
(`m_Crc = 0`, `m_UseUWRForLocalBundles = false`). Its catalog stays unchanged.
Nonzero CRC routes from other games require their own qualified catalog writer.

Unity documents RGBA32 as a standard four-channel texture format. This exact
player's original assets already contain RGBA32 textures. These facts support
the scoped native format route; they do **not** establish game-specific runtime,
font or shader compatibility. No game was launched during qualification.

Primary references:

- [Unity 2020.3 texture streaming API](https://docs.unity3d.com/cn/2020.3/Manual/TextureStreaming-API.html)
- [Unity texture importer platform formats](https://docs.unity3d.com/es/2020.2/Manual/class-TextureImporterOverride.html)
- [AssetStudio's MIT-licensed texture reader, pinned source](https://github.com/Perfare/AssetStudio/blob/d158e864b556b5970709c2a52e47944d53aa98a2/AssetStudio/Classes/Texture2D.cs)
- [AssetStudio's MIT-licensed UnityFS reader, pinned source](https://github.com/Perfare/AssetStudio/blob/d158e864b556b5970709c2a52e47944d53aa98a2/AssetStudio/BundleFile.cs)

The public reader corroborates the reviewed field/flag widths, including the
64-bit streaming offset for Unity 2020. Its lack of hash validation does not
qualify a nonzero UnityFS digest for rewriting. No code was copied from these
sources; source-version checks alone do not replace corpus qualification.

## Bounds and qualification

The SDK still exposes individual image members of at most 128 MiB. Oversized
native resource/CAB nodes are private bounded streams, not oversized public
archive members. The scoped helper permits at most 8 GiB per private node and
16 GiB for the complete graphics group. Existing codec limits are unchanged.

Owned fixtures cover all three BC families, multiple mips, native inline and
streamed descriptors, shared sidecars, native opaque data, ordered batches,
read-only loader fingerprints, snapshots and aliases. Actual qualification
includes all 6,324 LDR source bindings, all 554 source fingerprints, and nine
arbitrary RGBA/alpha edits across five source bundles, including both large
native CAB/resource layouts. Fresh native parses preserve all mip pixels and
member identities. Original files remain unchanged.

All three loose native groups also pass nine selected native edits, covering
Alpha8, RGB24, RGBA32 and all three BC families. Fresh native parsing preserves
each selected mip and the original frame/member identities.

The registered SDK host imported nine representative images with the complete
554-file source closure, exported native files, and freshly reimported exact
pixels. The real installer builder produced a ZIP containing only its EXE and
README; five changed native bundle files carry delta payload. Neither unchanged
UnityPlayer nor the unchanged catalog has installer payload. No game or
installer was executed. The separate disabled profile provides the same four
qualified source-language text routes as the normal native-assets profile.

Platform qualification currently covers Windows x64 with Python 3.14.8.
Cross-platform runtime or Linux corpus qualification is not inferred from this
result. Game rendering, fonts and custom shader compatibility remain unverified.
