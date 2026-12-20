# Rewrite+ — verified G00 graphics and one opaque source

> Documentation review: 27 October 2026. The manifest and versioned local
> codec/profile definitions describe the installed contract. SDK versions
> named below are package minimums or the historical qualification baseline.
> Earlier local-file counts, timings and test results retain their original
> recorded scope; this review did not rerun games or native asset checks.
> File compatibility does not establish runtime behavior or redistribution rights.

Original data-only package **1.0.0**, SDK **2.21.0**, disabled by default.
Select the installed game root for the exact local build `1680001/9931954`. The
separate `vn_reallive` **1.1.0** package supplies generic image codecs also
usable by this Siglus title; this recipe does not call the game RealLive.
Recipes neither install nor enable the engine automatically.

The recipe binds **4160 physical G00 sources** by exact SHA-256:
**4159 image documents**, **9893 SDK frame views** and
**1 opaque source**. A region/tile view is not a separate native
image. Numeric directory IDs do not prove a store; Windows is qualified and
distribution remains `unknown`. No VNDB ID is guessed.

| Explicit variant | Native images |
| --- | ---: |
| `g00-type0-v1` | 885 |
| `g00-type1-indexed-flush-v1` | 28 |
| `g00-type1-indexed-v1` | 185 |
| `g00-type2-linked-regions-v1` | 227 |
| `g00-type2-regions-flush-v1` | 10 |
| `g00-type2-regions-v1` | 154 |
| `g00-type2-single-region-v1` | 2667 |
| `g00-type2-sparse-regions-v1` | 3 |

Every source uses `vn_reallive:single-file` **1.0.0**. Image references pin
`vn_reallive:g00` **1.0.1** or `vn_reallive:g00-extended` **1.0.0**, with the
exact explicit variant per source. Foreign fingerprints fail before decoding.
The profile contains paths, hashes and bindings, never game payloads, scripts,
images, fonts, keys or executable code.

Type0 requires opaque alpha; type1 retains palette bytes and only permits
existing exact colors. Region geometry, origin, coverage, opaque metadata and
layer order stay intact. Painting native holes or requesting contradictory
pixels for linked storage is refused. No layer flattening or clipping occurs.
Changed output must fit the native size caps; budget qualification does not
mean every arbitrary pixel target is representable.

The one extent-mismatch source remains an explicit opaque passthrough. Its extra 12,400,010 bytes are preserved by a separately proved public transport no-op; they are not trimmed, interpreted, editable or characterized as protection/corruption.

Across the combined two-build qualification, native read and empty/equal no-op evidence is separated by loaded
implementation: 3,565 unchanged old-codec observations are bound through
unchanged decoder/helper witnesses plus independent snapshot/callback tests
and representative current exports. A fresh current-code delta covers all
656 extended candidates, with 655 accepted and the explicit opaque refusal.
Eleven current representative native exports and owned synthetic/host tests
exercise changed writes. This is not a claim that every native image was
edited, that the full real-game host workspace was imported or that a changed
game was executed. Original SHA and source stats stayed unchanged.

No dialogue, scenario masks/keys, font, animation, game code or runtime
certification is supplied. For explicit format facts and independently
reviewed provenance see the engine's `G00_EXTENDED_FORMAT_FACTS.md`.
Repository details are in
`docs/development/game-plugin-rewrite/GRY3_EXTENDED_STATUS.md`; private metadata
proofs under `.artifacts/game-plugin-rewrite-gry3-extended-20261022/g00/` are
neither runtime inputs nor distributable game fixtures. The MIT license covers
this original recipe and documentation, not game resources or output rights.
