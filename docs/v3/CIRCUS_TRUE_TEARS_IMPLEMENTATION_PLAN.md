# Circus / true tears trial — historical implementation record

The 16 October 2026 journal covered La’cryma true tears Trial Edition product 1.0.0.0, specifically its MES/CRXG variant, not all Circus/La’cryma games. Former packages were later archived/replaced. Current scope: [rewrite status](../development/game-plugin-rewrite/STATUS.md); rules: [New plugin standard](../development/NEW_GAME_PLUGIN_STANDARD.md). The maintainer archive preserves the complete original journal.

The complete original is preserved in `reference/documentation-history/2026-10-26/original-documentation.zip` under this document's original path.

## Sources and contracts

The 477-file baseline totaled 264 030 073 bytes, separating 38 MES, 353 CRXG, 77 XPCM, names.dat, four FNT, and other files. AdvData/SaveData contents were neither listed nor read. No EXE/DLL/VM/game script executed.

CRXG preserved its 20-byte header, geometry/origin, row order, and alpha semantics. All 353 images matched an independent reader: 71 BGR24, 282 ABGR32 with inverted alpha, compression 2/flags 1/mode 0, origin 0/0, filters 0–4, exact zlib endings. FNT was not exposed as editable raster art.

MES used complete typed instructions, conditions, special opcode 69 payloads, checkpoints, and relocations. Confirmed screen fields were speech 51, choices consumed by 44/52, modal 43. Empty opcode 52 fields/unknown symbols remained protected. Native bounds were 100000 code bytes, 112-byte NUL-terminated choices, 1022 processed speech bytes including name prefix plus two NULs, and 87 modal bytes. Writers preserved native symbols/resources, controls @/$, encoding, branch structure, and unedited spans; no transliteration was introduced.

The fingerprinted circus:true-tears-trial-en profile used public SingleFileArchiveCodec loose sources, circus:mes true-tears-trial-en-v1, and circus:crx true-tears-crxg-v1. Audio/fonts/noneditable resources passed through without title-specific host exceptions.

## Recorded results and limits

- 38 MES: 1538 units, 15317 records, 1549 checkpoints, 397 conditional targets. Seventy-six no-op checks and 114 full expected edited files passed; 44 active empty choices were rejected while 738 LF/ten waits remained.
- CRXG: complete corpus, two no-op forms, four edits/six generated fixtures, 363 independent comparisons. Independent review covered 32 expected images/bytes and 420 mutations. MES review covered opcode 50/51, IP writes, glyph ranges, 600 mutations, and snapshot/buffer refusal.
- A fresh-process test found persistent Numba cache dependence on old plugin-module names. The final codec used cache=False; 15 targeted tests/two-process verification passed. Earlier corpus hashes/results were retained, not relabeled as rerun.
- Portable/HTTP tests: 38 passes. Full host: 473 sources/263 554 721 bytes, 32 visible documents/1538 units, 353 graphics, complete no-op, three text/two image edits, and every source/ZIP checked. Failed empty-choice export published no output/ZIP and preserved the earlier valid ZIP.

All 477 source hashes/sizes/mtimes remained intact; player saves/provider calls/user projects were untouched. Historical registration showed 28 profiles/SDK 2.15.0/ready health while preserving previous profiles. Private evidence: `.artifacts/circus-true-tears-tests/integration-proof.json` and associated image/scenario reports.

There were 278 symbolic references to 12 scripts absent from the trial. They were preserved and reported; no scenes were fabricated or active story paths inferred from names. File/ZIP acceptance did not certify gameplay, fonts, branching, layout, or saves. Protection/legal/source review must be redone under the current standard.
