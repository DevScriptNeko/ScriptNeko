# AQUAPLUS: verified PatternFade graphics subsets

> Documentation review: 27 October 2026. The manifest and versioned local
> codec/profile definitions describe the installed contract. SDK versions
> named below are package minimums or the historical qualification baseline.
> Earlier local-file counts, timings and test results retain their original
> recorded scope; this review did not rerun games or native asset checks.
> File compatibility does not establish runtime behavior or redistribution rights.

This original data-only SDK 2.20 package contains two independent recipes,
disabled by default. It has no entrypoint, providers, game resources, scripts,
fonts, executables, keys or foreign implementation. The separate
`vn_aquaplus_container` engine supplies the pinned codecs; loading a recipe
does not enable or install that engine.

| Local resource build | Source | Exact source SHA-256 | Qualified images |
| --- | --- | --- | ---: |
| 1149551 / 6086398 | `Data/PatternFade.sdat` | `caafb4826047b6ad3daea53e5421ec886a1ecbcdadcbe814c94a8a873fcd4021` | 90 |
| 1151451 / 6150670 | `Data/PatternFade.sdat` | `3d5d3eebbe27edaeb1db1479a1609269359f2719f79fed55b9f6c567b78c705e` | 102 |

Both recipes pin `vn_aquaplus_container:sdat` 1.0.0 with
`steam-filename-pack-v1` and `vn_aquaplus_container:tex` 1.0.0 with
`steam-texture-rgba-fixed-tokens-v1`. A single case-sensitive `*.tex` image
rule covers exactly all 90/102 native members, with no extra or passthrough
member. Foreign source bytes fail the fingerprint. Local directories lack
game EXEs/title witnesses; neither numeric folder IDs nor the format's
historical Steam label prove a title or store. Catalog entries declare Windows
and distribution `unknown`; no VNDB ID is guessed.

All 192 selected native images passed full public decoding, empty/equal byte-
exact no-op and an owned constant-RGBA change followed by exact native reread.
The broader qualification checked 197 PatternFade/loose TEX: 195 read/no-op,
193 fixed-token changes, two different-format read refusals and two different-
tail change refusals. This package admits only the 192 PatternFade images.
Source full SHA/stat and the codec source SHA stayed unchanged. No original
or derived game image was saved by that RAM census.

Changed images retain dimensions, every LZSS flag and back-reference token,
native lengths, offsets, descriptor and the exact qualified Parts/Anime tail.
Every target must satisfy the original byte-copy equalities. A global byte
mapping or constant RGBA target can satisfy them; arbitrary edits, including
a single pixel, may be refused. A successful no-op is not proof that every
image is editable. The writer does not regenerate or relocate opaque metadata.

A separate real host proof on build 6086398 imported one image with 89 native
passthrough members. Full archive no-op SHA, one owned constant image change,
verification of all 90 members and a 9,805-byte exact-reconstructing delta
passed. Its temporary workspace/exports were removed. The full 90/102-image
host import and game runtime were not executed by that proof. Owned synthetic
host tests cover the public bindings for both recipe shapes.

Loose TEX, different descriptors/tails, Exi archives, embedded model textures,
dialogue, fonts, audio and runtime acceptance are excluded. Additional Exi TEX
have an unresolved compact format; this is not all graphics or game
localization support. No installation is modified and no game is executed.

Distributable source/license and format facts are in the engine's
`TEX_FORMAT_FACTS.md`. Repository detail:
`docs/development/game-plugin-rewrite/SIGLUS_AQUAPLUS_SOURCE_FACTS.md`.
Private aggregate witnesses under
`.artifacts/game-plugin-rewrite-gry3-extended-20261022/sources/`:
`tex-top-level-proof.json`, `tex-host-proof.json` and
`tex-profile-proposal.json`. They are not required or included at runtime.
The recipe MIT license covers its original metadata/documentation, not game
resources, referenced implementations or permission to redistribute outputs.
