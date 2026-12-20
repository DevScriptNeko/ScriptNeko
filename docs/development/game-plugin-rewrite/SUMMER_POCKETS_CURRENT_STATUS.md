# Summer Pockets: qualified support scope

> **Dated research checkpoint — reviewed 27 October 2026.** The investigations, plans, edition fingerprints and test totals below apply to their stated original checkpoint. A format fact or proposed gate is not a current full-game support or runtime acceptance claim. Current implemented scope is defined by the installed plugin code, versioned manifests and corresponding tests. No historical result was rerun by this documentation review.

Checkpoint: **22 October 2026**, local PE version 1.4.2.1. **Codecs/profiles read all recognized CZ images and SCRIPT bytecode; full native export of the whole game is incomplete.** These are separate gates.

| Scope | Confirmed result | Limit |
| --- | --- | --- |
| CZ in ten non-font archives |10,847/10,847 decoded images, 7,593,343,056 pixels | Not a full real workspace import of every PNG or runtime test. |
| Dialogue bytecode |421 scripts, 97,252 EN fields; JP/CN separately checked | Six other SCRIPT members remain opaque/passthrough, not classified as broken dialogue. |
| Text writing |96,751 simple EN fields at unchanged encoded byte length |501 fields contain unqualified controls; growth/shrink/emptying needs relocation. |
| Native MOVCG |308/308 read/exact no-op; three depth-specific edits and reread all 308 | Fixed dimensions; mask tag 248 retains palette and admits only representable colors. |
| Other image containers | Complete metadata/bounds/checksum reads | Explicitly readonly; unknown descriptors are never guessed. |

## Two profiles

`vn_luca` 1.2.0 and inert `profile_summer_pockets_rb` 1.1.0 are disabled by default and were not activated in user data:

1. profile_summer_pockets_rb:steam-dialogue-fixed-1-4-2-1, version 1.1.0: dialogue plus 308 images with limited native export, two fully fingerprinted archives, not other image containers.
2. `profile_summer_pockets_rb:cz-script-preview-1-4-2-1`, version 1.0.0: complete recognized preview without native export, with 11 sources, 10,847 images, 421 scripts and nine passthrough members (three PARTS, six SCRIPT). No ambiguous/unknown members become images or dialogues. Preflight explicitly returns `read=true`, `write=false`, `reason=read_only`.

No unexamined fonts, movies, PARAM or full menu localization is claimed. Catalog distribution remains unknown; Steam names the author-documented dialect, not a guessed store. VNDB was not inferred.

## Complete image denominator

The frozen decoder read 10,847 raw members: 10,656 decoded, 190 hit the old tag 248 limit and one hit the old pixel limit. Exact archive_ref/ordinal pairs were joined with separate public-codec proofs for 190/190 tag 248 images and the 47,185,920-pixel atlas. These disjoint sets close the denominator; header-only checks did not substitute for decoding. Zero recognized CZ images remain uncovered.

The 6144×7680 atlas produces 12 stable PNG views. Every view/pixel, exact no-op and one edit/full reread passed, with header/palette/source unchanged. The codec's 64-million-pixel bound fits the tested 128-million-pixel SDK aggregate; one view remains limited to 16 million pixels. Large images were not silently skipped.

Sources were read-only. No original images/fonts/dialogue were uploaded, published or bundled as fixtures. Private cz-combined-coverage.json, public-script-proof.json, movcg-public-proof.json, preview-public-binding-proof.json distinguish pixels, language fields, selected PAK writing and profile binding. Full real host import or modified-game execution was not marked PASS.

## Remaining full-export work

Resolve PAK descriptors 1/2 and 3/1, and bit `0x04` dependencies. Confirmed optional 12-byte geometry and the 11/8 checksum do not justify zeroing other fields. SCRIPT controls and local/inter-file address relocation need proof before variable-length edits. Full expanded host import/export and separate runtime acceptance remain; the preview's export block is intentional.

[Inner facts](SUMMER_POCKETS_INNER_SOURCE_FACTS.md), [metadata research](SUMMER_POCKETS_METADATA_RESEARCH.md), [complete-scope plan](SUMMER_POCKETS_COMPLETE_IMPORT_PLAN.md).

## Code qualification

Recorded 556 passes: 477 new component checks and 79 host checks, including 111 LUCA/eight profile cases. Ruff, 33 manifests/12 profile catalog passed; activation in the live UI was not tested. Descriptor cache still reads fresh headers/literal metadata per operation, never shares mutable public snapshots, and is limited to two entries/32 MiB. A 6,045-member index checked in ~20.5 ms versus 820 ms (~40×), not 40× image decoding/import speed.

Local `vn_luca-1.2.0.zip` and `profile_summer_pockets_rb-1.1.0.zip` passed static host inspection/exact source comparison (14 files, 150,632 bytes). Private package directory remains under game-plugin-rewrite-summer-inner-20261022. Nothing was published or written to the installed game.
