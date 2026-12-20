# Coffee Talk Episode 2 native contract

The separate scoped route uses the reviewed Unity 2020.3.40f1 file layout and
UnityFS8 flags 0x243. It does not widen the Somnium, Investigations, Letter or
generic Unity codec contracts.

The game-specific inventory contains 831 positive Texture2D records, including
one 4096×4096 DXT5Crunch emoji atlas. Forty stock engine skin/splash textures
and 28 empty game placeholders remain outside editing. The game's 25 native
localization CSV files provide text; native SAY keys retain character links.

## Payload preservation

Raw masks keep their original channel/alpha restrictions. Changed BC and
Crunch pixels use ordinary native RGBA32 without re-quantization. Geometry,
all mip levels, sampler/colour settings and opaque metadata stay unchanged.
New pixel data appends to the original resource; changed serialized objects
append through the bounded native writer. Original resource/bundle data and
unreferenced bytes remain intact. A no-op keeps the original bytes.

Two inline Alpha8 SDF textures have a positive inline array followed by a
16-byte suffix containing an unused offset and zero stream size/path length.
That offset is never followed or normalized. The exact suffix is retained;
nonzero stream size/path data is refused in this inline variant.

## Addressables 1.18.19

The reviewed native ResourceManager uses local LoadFromFile/LoadFromFileAsync
with the request option CRC. Local web requests are false. The one nonzero
graphics CRC remains enabled and is checked against the whole decompressed
UnityFS stream, including gaps. Updating a CRC-bearing file also updates its
request size; the original hash/name/provider fields remain unchanged.

The catalog writer preserves the entire original extra-data prefix. Modified
options append; exactly one reviewed location pointer may move. The original
root fields and unrelated entry bytes are fingerprinted. Nonzero CRC cannot
become zero, and unrelated options or providers cannot change.

Five read-only loader/settings dependencies are fingerprinted. Game assemblies
are inspected as inert CLI metadata; no CLR, game or initializer is executed.
Game rendering, fonts and custom shader behavior remain unverified.

Primary source cross-checks:

- [Addressables 1.18.19 bundle provider, pinned package mirror](https://github.com/needle-mirror/com.unity.addressables/blob/22996d6efff3e576ae13893ca517b0f01c2e8672/Runtime/ResourceManager/ResourceProviders/AssetBundleProvider.cs)
- [Addressables 1.18.19 catalog data, same pinned source](https://github.com/needle-mirror/com.unity.addressables/blob/22996d6efff3e576ae13893ca517b0f01c2e8672/Runtime/ResourceLocators/ContentCatalogData.cs)
- [Official 1.18.19 request CRC documentation](https://docs.unity.cn/Packages/com.unity.addressables%401.18/api/UnityEngine.ResourceManagement.ResourceProviders.AssetBundleRequestOptions.Crc.html)

The mirror source bytes were checked against Unity's official 1.18.19 package
and published package digest. Those sources use Unity Companion terms; no
implementation was copied, compiled or shipped from that package. Independent
codec logic uses the observed data format and owned/source-backed tests.
