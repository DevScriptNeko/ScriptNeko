# The Great Ace Attorney Chronicles — loose GMD UI/text subset

> Documentation review: 27 October 2026. The manifest and versioned local
> codec/profile definitions describe the installed contract. SDK versions
> named below are package minimums or the historical qualification baseline.
> Earlier local-file counts, timings and test results retain their original
> recorded scope; this review did not rerun games or native asset checks.
> File compatibility does not establish runtime behavior or redistribution rights.

This SDK 2.20 **data-only** package has no Python entrypoint, executable code,
network service, game text, assets or keys. Enable the separate `vn_mt_gmd`
codec package to resolve its pinned `1.0.0` references. The package is disabled
by default and registers one profile:
`profile_gaa_ui:loose-gmd-build-11420760`.

It lists exactly 121 loose `nativeDX11x64/**/*.gmd` files, with SHA-256
fingerprints from the selected Windows folder `1158851/11420760`. Folder names
describe that local selection; distribution is unknown. Relative filenames,
hashes and codec configurations are facts, not asset content. Unknown editions
fail fingerprint/preflight checks. `vndb_id` is intentionally omitted: the
official Windows [VNDB Chronicles release r79362](https://vndb.org/r79362)
links both [Adventures v15125](https://vndb.org/v15125) and
[Resolve v19987](https://vndb.org/v19987). This profile covers files from the
collection, so its single optional game ID cannot safely choose one of them.
Verified on 2026-10-22 through the read-only Kana API using only IDs, titles
and release links; no descriptions/images were requested.

This is a **partial UI, subtitle and text scope**, not the complete scenario.
The selected GMDv2 layout has 32-byte label records and 64-bit buckets; its
original section bytes passed the plain terminal-NUL, exact structure and UTF-8
checks without a key or transformation. Of 2832 sections, 2196 are editable:
1489 without controls and 707 with exact protected angle tokens. The remaining
636 blank/control-only sections are retained with informational diagnostics.
Stable keys use the original section index. Adding, deleting, modifying or
reordering raw control tokens is rejected. Unknown markup is not exposed as
editable dialogue.

All 121 files passed byte-identical same-value output checks in memory. Game
files were not overwritten. Full host export integration, edited game launch,
font glyph coverage and complete runtime behavior require separate checks.
ARC members, packed-size variants, other GMD layouts, graphics, fonts, XOR and
keys are not covered by this profile. The profile does not imply rights to
publish game assets or translated content.

Private local aggregate evidence is
`.artifacts/game-plugin-rewrite-20261022/gaa-gmd-plain-verification.json`.
Original or derived game assets are not part of this package or the public
synthetic tests. The codec's README records primary sources and limitations.
