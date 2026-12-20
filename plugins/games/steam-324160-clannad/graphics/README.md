# CLANNAD: verified G00 graphics subset

> Documentation review: 27 October 2026. The manifest and versioned local
> codec/profile definitions describe the installed contract. SDK versions
> named below are package minimums or the historical qualification baseline.
> Earlier local-file counts, timings and test results retain their original
> recorded scope; this review did not rerun games or native asset checks.
> File compatibility does not establish runtime behavior or redistribution rights.

This data-only SDK 2.20 package has no Python entrypoint, game image, script,
font, executable, key or upstream implementation. Enable `vn_reallive` to resolve
its pinned single-file transport and image codecs.

Package/profile 1.0.1 pins `vn_reallive:g00` 1.0.1 for canonical snapshot
validation and callback-safe input capture. Native decoding and format grammar
are unchanged. The full earlier native census belongs to the historical codec
version; current focused exports and owned regressions are recorded separately
in [the extended report](../../../../docs/development/game-plugin-rewrite/GRY3_EXTENDED_STATUS.md).
Existing projects are not migrated.

The recipe contains 3248 individually verified relative file names and
SHA-256 fingerprints from the local Windows selection `324161/6751983`:
1785 opaque BGR24 type0 images and
1463 supported single-region
BGRA32 type2 images. Every listed native file decoded to a bounded PNG in memory
and had byte-identical empty-replacement output. Equal pixels and a changed
pixel round trip were also checked locally for one image of each variant, in
addition to synthetic tests. No native or derived image is bundled or published;
the installation was not modified. Recipe size is below 16 MiB and source count
below 4096; listed native files are each at most 16 MiB.

Type0 accepts only opaque replacement pixels. Type2 preserves native rectangles,
origin coordinates, headers and alpha; pixels outside native rectangles must
remain transparent black. Replacements retain canvas dimensions. Changed
literal-only compressed output can grow. Unknown releases fail fingerprints.

This is a graphics subset: palette type1, multi-region type2, all refused images,
GAN/animation, text/scenario transforms, fonts, runtime acceptance and complete
game localization are excluded. Distribution is unverified. File identities
and fingerprints establish compatibility, not ownership
or permission to redistribute game contents. See `vn_reallive/README.md` for the
reviewed source provenance and limitations. The recipe itself is original MIT
metadata (LICENSE), separate from the rights in game and upstream material.

Local metadata-only evidence: `.artifacts/game-plugin-rewrite-20261022/g00-local-verification.json`.

Canonical `vndb_id: v4` was verified on 2026-10-22 using the official
[VNDB CLANNAD record](https://vndb.org/v4) through the read-only Kana API,
requesting only IDs and titles. This identifies the game, not an exact release
or broader codec coverage. It only prefills the optional VNDB step; metadata
download still requires the user's explicit action. No description or image
was requested for this identity check.

Version 1.1.0 adds all 325 previously excluded clear G00 files using existing indexed and region codecs. Every exact added file passed full decode and byte-identical no-op. Representative edits were freshly read for each native storage variant. Previous 1.0.1 workspaces retain their recipe.
