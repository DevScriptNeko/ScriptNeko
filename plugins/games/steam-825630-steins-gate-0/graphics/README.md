# STEINS;GATE 0: native PNG subset

> Documentation review: 27 October 2026. The manifest and versioned local
> codec/profile definitions describe the installed contract. SDK versions
> named below are package minimums or the historical qualification baseline.
> Earlier local-file counts, timings and test results retain their original
> recorded scope; this review did not rerun games or native asset checks.
> File compatibility does not establish runtime behavior or redistribution rights.

Data-only, API 2 / SDK 2.20.0, disabled by default. No entrypoint or Python.
Exact profile: `profile_steins_gate0_graphics:png-build-12814074`. 3 fingerprinted source archives, 1498
native PNG members; every selected image passed SDK decode and byte-identical
empty/equal-view no-op locally. No image, dialogue, key or game code is bundled.

Pins `vn_mages_container:mpk` 1.0.0 raw-aligned2048 and
`vn_mages_container:png` 1.0.0, explicit standard PNG. All non-PNG members
remain opaque passthrough. Same-canvas PNG edits use public SDK metadata and
pixel rules; unknown metadata changes can be refused. Container rebuild retains
original unselected data and appends changed payloads with exact directory
updates. Delta packaging belongs to the host and is separate from these recipes.

This is not a script or whole-game profile. SCX/MSB/character encodings, DDS,
WebP, LAY/MVL, fonts, game execution and runtime acceptance are not certified.
Windows follows local PE/layout evidence; distribution remains unknown.
VNDB v17102 was verified against the primary Kana API exact title; no remote assets were fetched.

Tests use owned synthetic data only. Private aggregate evidence is in
`mages-png-verification.json` under the excluded Gry2 artifact directory.
MIT covers only these authored recipe files; hashes do not grant game-asset
redistribution rights or a guarantee of legal publication.
