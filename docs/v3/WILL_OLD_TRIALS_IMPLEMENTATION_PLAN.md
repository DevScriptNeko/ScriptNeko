# Older Will trials — historical Yume Miru Kusuri / Anonono record

This summarizes former-codec acceptance on 16 October 2026, not all WSC/SCR or current distributed support. Existing IMHHW WS2/ARCv2 support did not prove these older formats. Legacy packages were later archived/replaced; current authority is [New plugin standard](../development/NEW_GAME_PLUGIN_STANDARD.md) and [rewrite status](../development/game-plugin-rewrite/STATUS.md). The complete original remains in the maintainer documentation-history archive.

The complete original is preserved in `reference/documentation-history/2026-10-26/original-documentation.zip` under this document's original path.

## Format scope

Separate versioned old-Will grammars covered 17 YMK WSC and 14 Anonono SCR scenes. Old ARC used extension groups, nine-byte names, 17-byte records, absolute offsets, and confirmed ROR2/inverse transforms. Writers preserved aliases, gaps/tails, resource IDs, controls, strict encoding, and all proved relocations. WIPF 24/8-bit, masks, confirmed MOS, palettes, positions, and compression were handled without heuristic WIP/MSK pairing or frame flattening.

The corpus totaled 31 scenes/3259 units, ten ARC archives/1645 members, 445 WIPF documents/1043 frames. Static dispatch corrected external opcode-table assumptions: opcode 82 lengths, actual choice branches, FF termination. Fourteen malformed YMK text fields in three scenes were exact-location/length/hash-pinned read-only diagnostics. Another 1101 trailing bytes after FF in seven scenes remained intact. These fields were not advertised as translatable.

Literal names supplied 1734 protected speaker contexts. Editing them required the separately proposed [speaker localization contract](SPEAKER_LOCALIZATION_SDK_PLAN.md), not removing identity guards/context. English trials were not universally Unicode: native locale selected SHIFTJIS_CHARSET versus ANSI_CHARSET, while wire encoding stayed strict CP932. Polish font/locale/rendering remained unproved.

## Recorded evidence

All archives passed read/no-op/logical replacement/length edits; final tuple-shape hardening had separate targeted tests. All scene edits preserved 157 typed pointers, operands, names, and tails. Full WIPF no-op, nine edits, independent pixels, plus later optimized frame comparisons passed. Independent reviews covered 600 scenario mutations/32 expected-byte cases and 500 image mutations; findings were fixed within stated scope.

Five HTTP tests and 109 family/catalog tests passed separately; Ruff passed. Complete host tests imported YMK into 12 visible documents/1691 units/504 views (779 verified members), Anonono into four documents/1568 units/539 views (866 members). Each used all five source archives, replay/finalization, no-op, three texts including empty fields, WIP24/MSK8 edits, complete ZIP/CRC/member checks, and atomic refusals. All 21 source hashes/sizes/mtimes stayed unchanged; no network, provider, or game execution occurred. Historical managed registration showed 25 profiles/SDK 2.15.0/ready health while retaining earlier/protected profiles.

A later fresh-process test reproduced Numba cache imports of a previous random plugin-module name. Three WIPF kernels changed only to cache=False; 14 targeted/two-process tests passed. Full completed corpora/host were not rerun or relabeled. Separate delta: `.artifacts/native-plugin-cache-2026-10-16/will-delta-proof.json`; original evidence: `.artifacts/will-old-trials-tests/`.

Game fonts, Polish glyphs, layout, branching, saves, and current protection/license review remain separate gates. User games/projects, especially ISLAND/IMHHW, were not modified.
