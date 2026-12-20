# PARANORMASIGHT — The Seven Mysteries of Honjo

Enable vn_unity_container, vn_paranormasight_stream and profile_paranormasight_stream.
Use the Windows x64 Crunch helper shipped with vn_unity_container. Select the Honjo
profile matching the source language and ending in “+ all textures” (v1.2.0).
Import 33 files from the exact Steam depot 2106841, build 20284335.

Under PARANORMASIGHT_Data include resources.assets and sharedassets0.assets,
each with its own .resS. Include these files from StreamingAssets as well.

- a000 through a019
- a021, a022, a023, a024
- a034, a035, a036, a037, a038

Each language uses the corresponding Hazy_Script table. Preserve all bracketed
controls. Speaker names are read from the same language table via adv.tk and
ui.oat within a straight block of the scenario. Unknown or conflicting names
stay blank. Speaker dictionaries, other UI tables and credits are outside the
selection. Version 1.1.0 remains available for the four-file subset with 19
images, as does the older graphics-only profile.

The full image set includes 609 positive-size Texture2D objects outside Unity's
built-in defaults. Ten zero-dimensional placeholders are skipped. Preserve
geometry, edit Alpha8 via alpha only, and use grayscale for R8. BC3 and Crunch
edits must be representable by the original block palettes. BC7 edits also
require exact encoding. Keep all exported files together. Runtime, fonts and
installation of patches were not tested. No game files are included.
