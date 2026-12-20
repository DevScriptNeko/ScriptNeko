# Raging Loop: verified loose PNG/JPEG subset

> Documentation review: 27 October 2026. The manifest and versioned local
> codec/profile definitions describe the installed contract. SDK versions
> named below are package minimums or the historical qualification baseline.
> Earlier local-file counts, timings and test results retain their original
> recorded scope; this review did not rerun games or native asset checks.
> File compatibility does not establish runtime behavior or redistribution rights.

This data-only SDK 2.20 recipe pins `vn_unity_container:loose` and
`vn_unity_container:raster` version 1.0.0. It has no entrypoint or game assets.
The wrapper delegates to the public SDK SingleFileArchiveCodec and
RasterImageCodec. No external Unity/image implementation is copied here.

The exact Windows selection `648101/4422698` contains 1650 individually verified
loose files under `ragingloop_Data/StreamingAssets/`: 1378 PNG and 272 JPEG.
All passed full bounded native decoding, byte-exact empty replacement and
equal-view replacement. The smallest file of each format also passed the
single-file transport read/no-op in RAM. Every native source was rehashed after
verification. The profile contains only relative names and exact SHA-256 values;
unknown releases fail these fingerprints. Distribution is unverified.

The optional game identity `vndb_id: v21289` was verified on 2026-10-22 through
the primary [VNDB Kana API](https://api.vndb.org/kana): a VN search for
`Raging Loop`, requesting only IDs and titles, returned one result,
`v21289 / Rei-Jin-G-Lu-P`. This identifies the game, not this exact release.
The VN-level external-link response supplied no Steam URL; no release linkage
is inferred from it. No description or image was requested. The ID only
prefills the optional VNDB step; metadata download still needs user action.

Changes retain the native canvas dimensions. PNG edits use the public SDK's
native PNG reconstruction and safe metadata-copy rules. JPEG edits require
opaque alpha and exact pixel representability: the SDK verifies its encoded
JPEG against every target sample and refuses nonrepresentable edits rather
than silently accepting lossy differences. Original empty/equal edits remain
byte exact. Owned synthetic fixtures verified PNG pixel/alpha reconstruction,
an exactly representable JPEG constant-color change, and refusal of a
nonrepresentable single-pixel JPEG edit. Those checks do not certify arbitrary
edits to every original image or acceptance by the game runtime.

Only loose native media is covered. Unity bundles, SerializedFile, bundle
textures, Novel/scenario scripts, fonts, animation, audio, runtime and complete
game localization are excluded. No original or changed image/text is published
or written to the installation. No executable is run. The private verification
report contains names, hashes, dimensions and booleans only:
`.artifacts/game-plugin-rewrite-gry2-20261022/raging-loop-loose-verification.json`.

The recipe is below 16 MiB and 4096 source files; qualification bounded each
native file to 16 MiB and 8 million canvas pixels. The maximum observed native
file was 1,614,717 bytes and maximum canvas 4,194,304 pixels. The recipe and its
owned tests use MIT (LICENSE), separate from rights in game contents and
dependencies. Fingerprints establish compatibility, not redistribution rights.
