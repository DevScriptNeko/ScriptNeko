# Fate/stay night trial — historical KiriKiri 2 / KAG record

Work began 16 October 2026 on the supplied TYPE-MOON/insani trial with data.xp3/patch.xp3. The former KiriKiri implementation was later archived/replaced; this journal is not a current support guarantee. See [rewrite status](../development/game-plugin-rewrite/STATUS.md) and [New plugin standard](../development/NEW_GAME_PLUGIN_STANDARD.md). Complete originals remain in the maintainer documentation-history archive.

The complete original is preserved in `reference/documentation-history/2026-10-26/original-documentation.zip` under this document's original path.

## Variant and editing boundaries

The explicit XP3 v1 variant required the data/patch pair, versioned KAG parsing, and typed TJS UI fields through public SDK, without host/frontend title exceptions. Analysis/import executed no game code, DLL, TPM, or TJS.

The confirmed trial filter transformed all bytes with XOR 0x52 plus two member-relative positions; Adler32 applied before decryption. Exact filter/checksum/segment/flag behavior was checked rather than guessed from initial XOR observations. This historical format finding is not current DRM/legal clearance.

Active patch/base resolution identified 46 overrides and excluded inactive CVS, without global basename matching. Editors saw active layers only. KAG writers preserved original spans, labels, commands, conditions, macros/scripts, physical lines, and encoding. Unsupported removal of printing macros failed explicitly instead of changing control flow. Audio, code, fonts, unknown resources remained native passthrough.

## Recorded acceptance

- All 908 exposed archive members and original marker were read; both archives were byte-identical without edits, and every member was checked after edits.
- 3440 KAG/192 UI units passed no-op/Unicode changes, including genuine empty entries preserving instructions/line structure.
- Of 682 images, 680 decoded/passed byte no-op. All 30 TLG matched an independent pixel decoder. Legal final-plane TLG5 padding survived edits. Two PNGs with truncated iCCP stayed explicit passthrough rather than weakening shared PNG validation. Nine PNG/TLG edits were re-read.
- Two synthetic host tests covered required source pairing, replay/finalization, Unicode edits, graphic approval, correct-layer export, unchanged base preservation.
- Full host: 127 306 081 bytes, 20 documents, 3632 editor units, 654 active graphics; native two-archive ZIP/replay passed. The final 147.3-second run tested Polish Unicode, an empty translation, UI, PNG, and padded TLG, checking all 908 members/ZIP with zero network connections.
- Regression: 163 KiriKiri plus 109 SDK/host tests; Ruff/independent review passed. 1500 mutated KS inputs produced valid no-op or explicit FormatError.

Source hashes/sizes/mtimes remained unchanged. Historical managed registration showed 20 profiles, Fate/Noratoto readable/writable, SDK 2.15.0/ready health; existing Island was read only. Private evidence under `.artifacts/fate-kag-tests/` includes native-archive-proof, static-filter-proof, kag-corpus-proof, tjs-ui-census, intake-and-layering, image-corpus-proof, invalid-source-images, host-proof, independent-review, integration-proof, and live-profile-proof.

Actual-game startup, fonts including history, layout, branching, and player-save compatibility remained separate criteria. Native reconstruction was not presented as proof of them. Current publication requires the independent-implementation/protection gates, not inherited historical transform code or provenance claims.
