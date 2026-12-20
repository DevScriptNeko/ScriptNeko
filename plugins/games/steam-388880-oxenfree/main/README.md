# OXENFREE

This disabled-by-default recipe pins the tested Windows edition associated with Steam App ID 388880. Enable the Unity container provider and choose English, French, Italian, German, Spanish, Simplified Chinese, or Russian as the source language. Version 1.5 requires SDK 2.26 or later. Select a SerializedFile and its resource sidecar together for loose texture edits.

The profile exposes 11,037 English DialogPackage units with native speaker labels, including alternate dialogue in three added bundles. Its 2,278 textures include 13 collectible note graphics and 490 loose textures. Exact BC edits must fit the original block palettes.

The English import yielded 3,945 editable UI values. The 1.4 roundtrip reimported every English dialogue and UI edit and all 13 modified note graphics. Version 1.5 combines UI and textures in one export for the shared resources group. Its loose-texture test verified all 58 input files with a byte-identical no-op and freshly reimported 85 image edits from 29 groups along with all 3,945 UI edits. English strings used as lookup keys are preserved.

Large scenes use one native LZMA data block. Rebuild preserves its compression parameters, node directory, texture layouts and all unedited decoded bytes. Streamed texture variants require complete nonoverlapping ownership of one resource node, with only small zero-filled padding between textures. Runtime behavior, motion media and unqualified textures remain outside the verified scope. The plugin includes only source fingerprints and configuration.
