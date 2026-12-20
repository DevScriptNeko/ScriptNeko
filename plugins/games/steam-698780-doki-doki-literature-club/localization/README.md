# DDLC: compiled dialogue and standard graphics

> Documentation review: 27 October 2026. The manifest and versioned local
> codec/profile definitions describe the installed contract. SDK versions
> named below are package minimums or the historical qualification baseline.
> Earlier local-file counts, timings and test results retain their original
> recorded scope; this review did not rerun games or native asset checks.
> File compatibility does not establish runtime behavior or redistribution rights.

Own data-only recipe, package 1.1.0, SDK 2.20, disabled by default. Select the game root. Requires `vn_renpy_container` 1.10.0 with RPA Python2, RPYC, poem-word and raster registrations.

The exact build 2691100 fingerprints bind scripts.rpa and images.rpa. Twenty-two RPYC members expose 10,855 editable literal fields; the previously read-only literal containing the documented `%%` percent escape is now editable while preserving that token. The poem minigame's 228 labels are exposed as a separate document; scores, comments and line endings remain unchanged. Labels must be plain UTF-8 words without Ren'Py controls or CSV separators; font coverage is unverified. Two external story-note files expose 16 nonempty UTF-8 text lines, preserving blank lines and line endings. Thirteen zero-projection RPYC files and all CHR payloads remain verbatim. The image source exposes 455 rasters (442 PNG, 13 JPEG). JPEG changes may be refused when not exactly representable.

All source provenance, keys, inactive RPC2 slot, opaque instructions, expressions, labels, control tokens, media and fonts stay unchanged. No engine/compiler/decompiler, lock manipulation, EXE secrets or game resources are distributed. No modified-game runtime was tested. Distribution is unverified; the folder identifier is not evidence of a store.

See [word-list facts](../../../engines/vn_renpy_container/DDLC_POEMWORDS_FACTS.md), [RPYC facts](../../../../docs/development/game-plugin-rewrite/RPYC_SOURCE_FACTS.md) and [batch results](../../../../docs/development/game-plugin-rewrite/GRY3_EXTENDED_STATUS.md). Other language or engine builds require independently qualified profiles.
