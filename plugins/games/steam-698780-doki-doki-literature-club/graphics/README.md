# DDLC: verified packed PNG/JPEG graphics subset

> Documentation review: 27 October 2026. The manifest and versioned local
> codec/profile definitions describe the installed contract. SDK versions
> named below are package minimums or the historical qualification baseline.
> Earlier local-file counts, timings and test results retain their original
> recorded scope; this review did not rerun games or native asset checks.
> File compatibility does not establish runtime behavior or redistribution rights.

This original data-only SDK 2.20 package has no Python entrypoint, original
image, game script, font, executable, key or foreign implementation. It remains
disabled by default. The separate optional `vn_renpy_container` engine provides
the pinned codecs; this recipe does not enable or install it.

The local Windows selection is folder 698781/build 2691100. Bundle metadata
labels DDLC 1.1.1; literal runtime metadata identifies Ren'Py 6.99.12.4.2187.
These local witnesses do not independently authenticate store distribution.
The catalog declares distribution `unknown`, and no VNDB ID is guessed.

The sole source `game/images.rpa` is 137,750,644 bytes, SHA-256
`6c3dccd4f35723ca1679b95710d4d09cec3d22439e24264bc6ff60d90640d393`.
The recipe pins `vn_renpy_container:rpa3-py2` 1.0.0, explicit variant
`rpa-3.0-python2-single-segment-v1`, and `vn_renpy_container:raster` 1.0.0
with explicit `png` or `jpeg` configuration. The source directory contains
455 admitted images: 442 PNG, nine lowercase JPG and four uppercase JPG.
Disjoint extension rules cover them exactly. Different source bytes fail the
edition fingerprint before archive inspection.

All 455 members passed strict public raster decoding, byte-identical empty
output and equal-pixel output. The archive passed exact no-op digest checking.
One owned PNG pixel change was encoded, appended through the native Python2
archive writer and reread; all 455 output members were verified, with the other
454 unchanged. Full source SHA-256, metadata and file identity remained intact.
No original or derived image was saved by that RAM-only qualification.

A separate real host proof selected one PNG and retained the other 454 members
as passthrough. Import, exact no-op, one owned pixel edit, native export and
all 455 rereads passed. A 72,949-byte binary delta reconstructed the changed
archive with the exact expected hash. Transient workspace/export files were
removed after checking their resolved private path. Full 455-image host import
and game runtime remain unverified. Both proofs were repeated after the RPA
snapshot hardening, with the same source and native output hashes.

Image replacements retain native dimensions. PNG supports lossless RGBA edits.
JPEG accepts only targets exactly representable by the codec's JPEG output;
arbitrary pixel edits can be refused. Successful no-op does not guarantee every
JPEG edit. Images inside scripts or other archives, six loose engine PNGs,
RPYC, source dialogue, CHR, text payloads, fonts, audio and runtime acceptance
are outside this profile. This is not complete game-localization support.

The original dense-memo reader refused these directories. The independently
qualified explicit Python2 variant preserves the bounded primitive-only
grammar while admitting unique bounded memo positions. Local index metadata
uses protocol2, memo numbering from one, no gaps and no memo GET references.
No serialization runtime, game Python, compiled AST or unknown transform is
executed. The newer source-RPY editor's separate dialect is not used here.

Source/license gate:
`docs/development/game-plugin-rewrite/GRY3_SOURCE_GATES.md` and the engine
README. Private metadata/RAM proof:
`.artifacts/game-plugin-rewrite-gry3-20261022/inventory-second/`, files
`ddlc-images-proof-hardened.json`, `ddlc-host-proof-hardened.json` and
`ddlc-profile-binding-proof.json`. The last proof reads only the guarded header
and index, and verifies all 455 case-sensitive host rule bindings with no
passthrough, ambiguous or unmatched member.
Synthetic tests use owned images and native containers. The recipe's MIT license
covers its own metadata and tests, not game images or permission to redistribute
game resources or modified output.
