# I Was a Teenage Exocolonist

**Windows · Steam 1148760 · English · Unity 2021.2.15f1**

Enable `vn_exoscript`, `vn_unity_container` 1.75.37 or later and `profile_exocolonist_en`. Select English and the folder containing `Exocolonist_Data`. The profile checks 91 source file hashes. Export into an empty folder and retain the original installation.

## Text and speaker links

The profile exposes 23,505 story clauses, 5,557 choices and 2,165 display cells from 15 data tables. Each of the 28 nonempty compiled stories stays paired with its raw story. Keep both files together. Preserve bracketed controls, name references, argument delimiters, line breaks and data placeholders. Check line lengths and font support before distribution.

There are 2,135 explicit speaker links from 37 story identifiers. Of these, 2,079 clauses have a matching character-table ID. Another 56 retain a source sprite or story role. Conditional and ambiguous roles remain unassigned.

The profile leaves 32 duplicated snippet fields synchronized with their originals. It preserves 57 compiler-generated buttons with no raw label, automatic continuations, control-only and punctuation-only clauses, and the empty compiled example. Tables containing credits, song metadata, runtime variables or debugging conditions stay unchanged. This profile does not edit strings inside executable code.

## Graphics

The image package includes 1,501 nonempty 2D textures and 12 faces from two cubemaps. Together they expose 8,222 views across tiles and mip levels. Keep the original format and dimensions.

- Alpha8 stores opacity with white RGB. RGB24 stays opaque. ARGB32 and RGBA32 store four channels.
- BC1 and BC3 edits must match the block palette. BC7 accepts only representable blocks.
- Check every mip level. Editing a base image leaves its smaller levels unchanged.
- Use the export as a unit so asset metadata and changed files stay together.

## Optional local text mod

On a release with built-in mod support, create a folder under `Documents/Exocolonist/Mods`. Place the exported `Stories` and `Data` folders directly inside your mod folder. Enable that mod in the game and restart it. For details see the [developer's Workshop guide](https://steamcommunity.com/sharedfiles/filedetails/?id=3727950488). The built-in text mod loader does not install graphics.

Tests check native data on disk. They do not confirm display, gameplay, cache selection or local mod loading inside the game. Keep game resources local and obtain permission before sharing a translation or modified assets.
