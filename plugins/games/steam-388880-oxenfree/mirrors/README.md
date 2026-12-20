# profile_oxenfree_mirrors

ScriptNeko optional English Windows profile for OXENFREE (Steam 388880). Requires vn_unity_container, vn_oxenfree_mirrors and profile_oxenfree_mirrors. Select English dialogue, optional sharedassets23 PNG and complete reflection groups. Choose the exact matching scene bundle, asset and sidecar together. Use the prepared DDS path scriptneko-oxenfree-hdr/sharedassetsN.dds for asset level N. Supply a 128 by 128 unsigned BC6H DX10 cubemap with six faces and eight mip levels. Do not combine independent patches sharing these files. Backups are required. No player or game assets are included. GPL-3.0-only.

## Licensing

The combined package is distributed under GPL-3.0-only. See GPL-3.0.md. The original MIT notice is retained in LICENSE for earlier ScriptNeko components. The UnityFS archive and LZ4 helpers retain their original MIT terms. New provider, profile and projection code is GPL-3.0-only.

## Reflection files

In the patch wizard, add a prepared DDS file and enter the exact relative path in the file list. Alternatively add a folder called `scriptneko-oxenfree-hdr` containing the prepared DDS files. Choose only the following captures. Each needs its scene under `OXENFREE_Data/StreamingAssets/AssetBundles` and the matching `.assets` and `.assets.resS` under `OXENFREE_Data`. The BC6H texture data is unsigned. Preserve the native face order and supply all eight mip levels. The paired installer rejects other extras and overlapping carrier edits.

| Scene | Owner | Prepared path |
| --- | --- | --- |
| adlerhouse | sharedassets17 | `scriptneko-oxenfree-hdr/sharedassets17.dds` |
| beachcliffs | sharedassets5 | `scriptneko-oxenfree-hdr/sharedassets5.dds` |
| beachcliffsday | sharedassets19 | `scriptneko-oxenfree-hdr/sharedassets19.dds` |
| cavea | sharedassets7 | `scriptneko-oxenfree-hdr/sharedassets7.dds` |
| commtowerseperate | sharedassets9 | `scriptneko-oxenfree-hdr/sharedassets9.dds` |
| milnera | sharedassets14 | `scriptneko-oxenfree-hdr/sharedassets14.dds` |
| milnerb | sharedassets15 | `scriptneko-oxenfree-hdr/sharedassets15.dds` |
| milnerc | sharedassets16 | `scriptneko-oxenfree-hdr/sharedassets16.dds` |
| underwater3 | sharedassets21 | `scriptneko-oxenfree-hdr/sharedassets21.dds` |
| woodsa | sharedassets10 | `scriptneko-oxenfree-hdr/sharedassets10.dds` |
| woodsb | sharedassets11 | `scriptneko-oxenfree-hdr/sharedassets11.dds` |
| woodsc | sharedassets12 | `scriptneko-oxenfree-hdr/sharedassets12.dds` |
