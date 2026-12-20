# RealLive planetarian / Polyphonica trials — historical record

This summarizes the 16 October 2026 former-codec acceptance. Packages were later archived/replaced; current support follows [rewrite status](../development/game-plugin-rewrite/STATUS.md) and [New plugin standard](../development/NEW_GAME_PLUGIN_STANDARD.md). Complete original: maintainer documentation-history archive.

The complete original is preserved in `reference/documentation-history/2026-10-26/original-documentation.zip` under this document's original path.

## Distinct editions

planetarian runtime 1.2.6.4 used direct KINETICDATA; nested Polyphonica runtime 1.3.2.0 had separate lower-level data. They had independent fingerprinted profiles and were never recursively merged. All 26 scenes (11+15) used 0x1D0 headers/compiler 10002 with confirmed fixed XOR/bounded LZ, not the newer second XOR. Three planetarian scenes retained opaque trailing 8490/2/1 bytes. No loose SeenNNNN.TXT overrides were found.

Polyphonica's RLdev metadata declared Western 2/CP1252; planetarian had no encoding metadata. rlBabel/U: prefixes did not prove arbitrary Unicode or Polish capability. Fonts/encoding remained separate gates, without silent UTF-8 conversion.

## Implemented file contracts

Seen archives retained 10000-slot indexes, empty slots, bounds, headers/tails, repairing sizes/offsets. Typed bytecode parsing distinguished nested expressions, textout/rendering/names/choices/rlBabel rather than selecting all strings. Relocation covered 5594 pointer slots plus 100 header entrypoints per scene, distinguishing addresses from scene IDs/kidoku/line numbers.

Typed Gameexe.ini editing preserved spans/comments/duplicates/placeholders/prefixes, exposing 84 planetarian/89 Polyphonica UI fields while protecting fonts/paths/numbers. Graphics required a separate old RealLive G00 type 0/2/PDT10 implementation: the Siglus codec decoded only 227/258 G00. The remaining 31 needed signed aliases, empty regions/chipless blocks; six PDT10 used separate color/mask streams. Alias topology/cuts/geometry/metadata stayed native. GAN/HIK/TCC/audio passed through.

## Recorded acceptance

Sixty-four generated plugin tests, 41 related host tests, and Ruff passed. All 26 scenes/3485 units passed no-op/length/empty/charset/relocation checks. All 264 graphic files/676 views passed no-op, independent pixels, native edits, optional PDT masks. Reviews fixed findings and added 260 mutation checks.

Complete normal-host tests passed for both profiles: planetarian: 191 source/ZIP files, six editor documents, 1571 units including INI, 512 graphic views, 201 verified members; Polyphonica: 124 files, nine documents, 2087 units, 164 views, 138 members. Each tested changed prose, empty text, window title, G00/PDT edits, replay/finalization, all native members/HTTP ZIP. All 338 baseline files retained SHA-256/size/mtime; fixtures closed without network/provider calls/user-data writes. Historical managed registration showed 23 profiles/SDK 2.15.0/ready health.

Polyphonica supplied 623 speaker contexts; ten prefix-only records/header dramatis_personae were not artificial translation units. Names/dynamic expressions stayed protected. Private evidence: `.artifacts/reallive-tests/`. Pinned RLVM/RLdev sources supplied structure/metadata facts; interpreters/game code were not copied, and separate historical MIT notices were retained. Current rewrites must recheck all source/protection/license gates.

Game execution, fonts, layout, branching, save compatibility, and Polish runtime rendering were not certified. File round-trip was not presented as that proof.
