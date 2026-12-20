# PARANORMASIGHT: The Mermaid’s Curse — verified native editing

Disabled, data-only profile for the exact local Windows source fingerprints
associated with Steam app **2701440**. Requires `vn_unity_container` **1.13.0**,
SDK **2.25.0**, and the qualified **Windows x64 native Crunch helper**.
Other editions and platforms require independent qualification.

## Text and native character associations

| Source locale | Editable locale rows | Native speaker links |
| --- | ---: | ---: |
| English | 13,935 | 10,010 |
| Japanese | 13,936 | 10,010 |
| Simplified Chinese | 13,935 | 10,010 |
| Traditional Chinese | 13,935 | 10,010 |

The Hazy locale editor preserves native keys, protected conflicting duplicate
rows, ordered controls, line endings and unrelated localization objects.
Speaker labels come from explicit `adv.talker` assignments and localized native
names. Labels and branches clear the inferred speaker state; ambiguous paths
remain unassigned. There is no general game-script interpreter or external
name inference. The locale table can also contain non-dialogue prose.

## Complete positive Texture2D inventory

All **687 positive-size native Texture2D records** are editable through this
profile: 525 DXT5 Crunch, 43 BC7, 69 RGBA32, 34 BC3, six Alpha8 and ten R8.
Two zero-size placeholder objects are preserved and omitted from import.
Native Crunch is entropy-repacked from existing BC3 blocks without a lossy
quantization pass. Every original mip block passed exact native repacking.
BC3 and Crunch edits must use the original per-block color and alpha palettes.
R8 views are opaque grayscale representations of the native red channel.
Image geometry and unselected mip views remain fixed.

## Actual host verification

All 687 images and the English text table were imported together through the
normal workspace host. Empty export preserved all **32 physical files** byte
for byte. The mixed export changed every English editable text row together
with Crunch, BC7, BC3, raw and R8 images; fresh native reads confirmed text,
actor labels and edited pixels. Every locale table separately passed growing
edits and fresh native reads. Original source hashes remained unchanged.

Additional full-gallery native tests cover every Crunch-bearing archive and
the R8 source. They verify untouched native objects and resource bytes outside
selected pixel spans, including inline fonts and metadata alignment. Original
archive prefixes, native stream descriptors and scenario inputs are preserved.

## Limits

This establishes native data editing, not a tested playable translation.
The inspected Addressables 2.4.2 catalogue refers to seven separate CRC-bearing
bundles, none edited or included by this profile. Its original checksum checks
remain untouched. This does not qualify the game’s separate custom loader.

Game execution, font coverage, shader interpretation and final runtime loading
have not been tested. Missing speaker labels are not invented. Native asset
integrity checks remain enabled; no protection bypass is used.

The plugin distributes metadata only. No original game assets, source dialogue,
keys or game executable are included. Independent code/profile licensing is
GPL-3.0-only. The Crunch helper retains its separate source and third-party
notices; public binary release clearance is a separate audit.
