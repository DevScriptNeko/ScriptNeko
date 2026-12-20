# Coffee Talk Episode 2 — native English-to-Polish profile

Disabled data-only recipe for the reviewed local Windows edition associated
with Steam app ID **1663220**. Requires SDK 2.25.0,
`vn_coffee2_localization` and `vn_unity_container` 1.17.0.
Source files must match the recorded SHA-256 fingerprints. Other editions need
separate qualification; depot provenance and game runtime remain unverified.

## Text and character links

The recipe includes all 25 localization CSV documents in the reviewed directory:
24 story files with 12,461 editable fields, plus 1,165 UI fields. The original
SAY keys associate 12,438 story fields with native speaker names. Keys,
non-target language cells and control tokens remain protected.

Choose **English source and Polish target**. Translations use the game's native
Polish CSV columns. Every exposed UI target must be valid and nonblank before
the exporter enables Polish in the native language settings. The profile does
not execute the game or claim that its fonts support every target character.

## Game graphics

The complete reviewed game-specific scope contains **831 positive textures**
and 1,000 views: 28 native bundles and three loose serialized/resource groups.
Stock Unity engine skin/splash resources (40 positive textures) and 28 empty
game placeholders remain read-only and outside localization editing.

Raw native masks retain their semantics. Changed BC1, BC3 and the DXT5Crunch
emoji atlas use exact RGBA32 pixels, with every mip retained. Unchanged images
keep their original format and bytes. No lossy Crunch encoder is used.
Two inline SDF atlases retain an unused streaming offset with zero size and
empty path; their entire opaque suffix remains byte-identical.

Native resource bytes and unused ranges remain intact. Modified objects and
pixel payloads append; source names, dimensions, mip count and unrelated
descriptor fields remain unchanged.

## Loader and integrity

The graphics package requires 39 native inputs, including five exact read-only
loader/settings dependencies and the schema-controlled Addressables catalog.
The reviewed Addressables version is 1.18.19 and Unity is 2020.3.40f1.

One graphics bundle has an enabled CRC. Its complete decompressed-stream CRC
is checked and recomputed after changes; the check is never disabled.
New request options append to the original catalog metadata, and only the
reviewed CRC/size and its location pointer change. Other locations, hashes,
providers and original extra-data bytes remain unchanged.

The native Crunch helper is built from the pinned public Unity Crunch source
with its ZLIB notice. Platform qualification currently covers Windows x64.
Linux game-corpus or runtime qualification is not inferred from this result.

No original game graphics, scripts, executables, fonts or keys are included.
The recipe is GPL-3.0-only. No game or installer is launched by qualification.
