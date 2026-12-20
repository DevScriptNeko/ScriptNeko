# Siglus, Artemis, BGI, LUCA — historical second wave

The wave began 15 October 2026. Its four former implementations were later archived/replaced; this is a historical format/host acceptance summary, not current support. Current rules/status: [New plugin standard](../development/NEW_GAME_PLUGIN_STANDARD.md), [rewrite status](../development/game-plugin-rewrite/STATUS.md). Full journal: maintainer documentation-history archive.

The complete original is preserved in `reference/documentation-history/2026-10-26/original-documentation.zip` under this document's original path.

## Editions and completed boundaries

All families used separate plugins, Plugin API 2/SDK 2.14, explicit codec variants/exact-edition profiles, inert inputs, synthetic portable tests, read-only corpus trials, no host title-specific parsers, exact no-op, and native reparse before publication.

| Family | Confirmed corpus | Ordinary-host scope |
|---|---|---|
| Siglus / Anemoi trial 1.1 |104 scenes, 10407 SCN fields+60 Gameexe; 984 G00/4880 views; type 0 four-byte pixels/type 2 regions, labels/bytecode preserved |989 sources, 21 documents, 10467 units, 4880 graphics; 989 exact no-op files; seven text edits/approved G00; all fields/files re-read |
| Artemis / Tanetsumi Demo |Two PFS containers/6726 members; inert AST2 active-language records; 33 documents/10159 units; 2180 rasters/2240 views; TOC edits re-keyed payloads |Complete actual import/native export, Unicode/approved PNG |
| BGI / OshiRabu Demo |Ten ARC20/DSC archives/1370 members; multilingual BSI selected-language records, 521 active EN records; 870 graphics including CompressedBG |Ten exact no-op archives, four text-role edits/two PNGs, all 1370 members checked |
| LUCA / Summer Pockets RB Steam |13 PAK exact no-op; 421 streams/97488 units/9462 references; 10847 CZ/11068 views across CZ0/1/3/4 |Complete SCRIPT+PARAM plus whole small SYSCG2: 97488 units/118 graphics, six-role Unicode/approved PNG, native export |

LUCA's complete graphic corpus totaled 7 589 656 096 PNG bytes and was fully verified by streaming. Its host test deliberately used a complete small graphics PAK beside the complete script document instead of making tens of gigabytes of working copies. That was not a claim of full-host import of every graphic.

## Shared fixes and evidence

PNG validation accepted up to 16384 chunks because valid atlases split IDAT into 8 KiB pieces; a 5000-IDAT fixture/new-limit rejection retained all byte/pixel/frame/metadata/transport budgets. SDK 2.14 added GameAssetRule.excludes across inspection/import/persisted manifests/export/project ZIP. It corrected 59 ineffective Aokana exclusions, kept BGI MPEG passthrough, and rejected conflicting literal passthrough/min_sdk below 2.14 before I/O.

LUCA SCRIPT.PAK was one document so all 9462 interscene references shared canonical atomic editing. Logical alias memory/text/context budgets were enforced; 42 English-prefix-only speaker relationships remained explicit. No game-specific host branch was introduced.

Integration recorded 118 family/raster tests, 92 SDK/workspace/import/export/portable-native tests, three NekoNyan tests; final fixes added 17 LUCA/seven registration tests. These partially overlap. Forty JS tests, TypeScript, 609-module architecture, Ruff passed. Historical distribution included 50 public plugin files/six required notices, not private corpora. Managed restart then exposed 16 profiles/SDK 2.14/ready health and preserved Island without user test-project creation.

Private proofs: `.artifacts/{siglus,artemis,bgi,luca}-tests/`, plus `.artifacts/engine-second-wave/live-acceptance.json`. No game execution occurred. Anemoi Polish glyphs, BGI fonts, running-game layout/branching/saves, other editions, and current protection/legal review remained separate gates.
