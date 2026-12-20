# BUSTAFELLOWS

Exact Windows sources associated with Steam app 1494470. Enable this optional recipe and the UniScript and Unity providers. The recipe reads the native English UTXT table and resolves character labels from native scenario message and name commands. It reads the glyph map from the installed assembly as data and preserves that assembly during export.

The profile exposes 23,946 dialogue units and 19,735 authored speaker assignments. The game glyph map excludes most Polish diacritics. Export refuses unavailable glyphs and preserves line breaks and native escapes.

The profile includes 2,199 images. The Unity 2022 root bundle exposes 66 streamed raw images. The Unity 2018 background, expression and cut bundles expose 203 BC7 images. The body and CG bundles add 969 raw RGBA32 and 961 BC7 images. Editing body or CG changes only the affected LZ4HC data blocks and retains native stream descriptors. BC7 edits require reusable or exactly representable blocks.

The ordinary workspace and native export tests covered dialogue, speakers, raw RGBA and BC7. Other assets and game runtime remain outside the recipe. The package contains no original game assets.

Version 1.2 adds 23 indexed news display lines. Enable Loose raster resources
for the byte-preserving single-file transport. The previous recipe remains available.
