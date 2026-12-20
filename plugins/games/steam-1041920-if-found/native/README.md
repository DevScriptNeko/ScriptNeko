# If Found…

Use this exact Windows recipe with the supported Steam installation of app **1041920**. Enable the Unity provider (`vn_unity_container`), then select the If Found recipe when importing the game. ScriptNeko checks the 77 captured source files against the recipe's fingerprints.

## Editable content

- Select one of 14 native language slots. Available sources are English, German, Latin American Spanish, Spanish, French, Irish, Italian, Japanese, Korean, Polish, Brazilian Portuguese, Russian, Simplified Chinese and Traditional Chinese. The export changes the selected slot and preserves the others.
- Dialogue speaker names come from the game's Fungus `LocalisationText → Say → Character` pointers. Entries without a source-backed identity stay unassigned. English also exposes source-backed fallback dialogue and the initial text of supported interface elements.
- Edit 1,602 standard `Texture2D` assets and the six opaque 256 × 256 RGB24 faces of the reviewed environment map. Alpha8 exposes the original alpha channel. BC1 and BC3 preserve their original block palettes.

## Optional HDR reflection files for a patch

Use a ScriptNeko host with If Found prepared HDR support. Prepare **both** reflection images with an HDR editor that can export one unsigned BC6H `2048 × 256` DDS image without extra mip levels. Keep the relative paths when adding the folder in **Create patch**.

```text
scriptneko-if-found-hdr/reflection-104.dds
scriptneko-if-found-hdr/reflection-144.dds
```

The patch combines the prepared images with the project's native export of `resources.assets` and `resources.assets.resS`. The installer reconstructs the changed files from the captured original build and can restore the originals from its backups. Edit and distribute game-derived image content only when you have the appropriate rights.

The two reflection files are distinct from the 15 native scene cubemaps and the two inline RGBAHalf environment maps. Those resources have separate external-format tests. Font rendering, font fallback and visibility in the running game remain unverified. Test translated layout and restoration on a disposable copy before distribution.

The profile ZIP contains recipe metadata and requires the Unity provider. Its optional prepared HDR workflow uses the corresponding host release.

## Optional HDR cubemaps

An installation with all 15 dedicated skybox sidecars selects the If Found 1.4 recipe and captures 92 files. The 77-file 1.3 recipe remains available for existing projects and for installs without that complete sidecar set. Both recipes use the same dialogue, speaker and standard graphic data.

On 1.4, add prepared DDS files when creating a patch. Use `scriptneko-if-found-cubes/<level>.dds` for the 15 generated skybox reflection sidecars. Each file contains one unsigned BC6H 128 × 128 Cubemap with six faces and the original eight mip levels. Keep face and mip order. The supported scene names are `level0`, `level1`, `level3`, `level4`, `level5`, `level7`, `level8`, `level9`, `level13`, `level14`, `level16`, `level17`, `level18`, `level21` and `level22`.

The inline maps use `scriptneko-if-found-cubes/inline-430.dds` and `scriptneko-if-found-cubes/inline-432.dds`. Each file contains one R16G16B16A16_FLOAT 128 × 128 Cubemap with six faces and one mip level. The two existing reflection inputs keep the `scriptneko-if-found-hdr` paths above. Omit any cubemap file you are leaving unchanged.

ScriptNeko verifies the captured skybox sidecars and their native scene owners before building deltas. The installer preserves the scene references and can restore the captured originals. Test rendering in the game on a private copy before distributing any patch.
