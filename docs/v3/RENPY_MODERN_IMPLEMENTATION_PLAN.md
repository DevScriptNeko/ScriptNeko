# Ren’Py 7/8 Steam editions — historical implementation record

Approved 15 October 2026 for A Date with Death 8.2.1, Our Life: Beginnings and Always Demo 7.3.5, Our Life: Now and Forever Demo 8.3.7. This records former plugin work later archived/replaced, not current support. Consult [New plugin standard](../development/NEW_GAME_PLUGIN_STANDARD.md) and [rewrite status](../development/game-plugin-rewrite/STATUS.md). Complete original: maintainer documentation-history archive.

The complete original is preserved in `reference/documentation-history/2026-10-26/original-documentation.zip` under this document's original path.

## Safe format scope

RPA/RPC2/pickle/AST variants were explicit. Pickle protocols 4/5 were bounded inert graphs: no unpickler, reducers, constructors, game Python, Ren’Py, EXE, or DLL execution. Copy-on-write retained memo aliases/FRAME lengths; RPC2 preserved slot indexes, compressed bounds, footer/digests, and synchronized selected active-slot 2/backup-slot 1 counterparts. All 272 compiled files had two slots, 544 total. Ren’Py 8 TranslateSay was included alongside Say; omitting it would lose most dialogue.

Native loaders' compiled-over-source order was statically established, without decompilation/recompilation. Required source digests matched, including two loose common pairs. A preexisting incomplete interpolation marker was retained/diagnosed, never repaired into a new executable expression. Source/code/resource identity, branches, other languages, and untouched bytes remained protected. Editing default _() keys required English/default language; byte-preserving other languages did not certify later language switching.

The corpus included 29 PNG16 (13 RGB Date, 16 RGBA Beginnings). SDK 2.15 added verified noninterlaced RGB/RGBA16 with RGBA8 previews and untouched 16-bit sample preservation, not downgraded PNG8 output. Other 16-bit variants remained unverified. Reviews fixed memo-DAG expansion budgets, repeated shared-code parsing, dynamic-name argument handling, and raw encoding errors through generated tests.

## Historical host evidence

All 13536 graphics/13974 views passed no-op and representative PNG/JPEG/WebP/PNG16 edits. Full reads covered 228 active scenarios; table counts below distinguish source containers from nonempty editor documents.

| Edition | Physical sources | Compiled / visible documents | Units | Graphic views | Verified native members |
|---|---:|---:|---:|---:|---:|
| Beginnings and Always Demo |3|40 /21|7868|4432|5140|
| A Date with Death |1899|51 /40|17886|3788|8377|
| Now and Forever Demo |3|137 /86|23343|5754|6117|

Each complete fixture used actual create_app/database/filesystem and Flask test_client HTTP endpoints, ordinary document/image services, no separate TCP browser-clicked full flow. Full corpora used draft projects; separate generated tests verified active-project finalization/replay/all five published Ren’Py profile definitions. Component browser checks/live read-only HTTP were separate evidence, never game-runtime acceptance.

Beginnings' extra text-only replay retained all three fingerprints/rules, verified all 40 scenarios/7868 units/80 slots and five edited targets; 5135 of 5140 members remained identical without reprocessing completed image evidence.

Date's initial runs timed out/interrupted/hit Windows handles. Independent tests fixed status projection blocking progress writes and metadata-read races with atomic job.json replacement. Missing original stack evidence prevented attributing the first failure solely to one reader. Final resume reused accepted operation/sealed sources/workspace and normal /seal, without reupload. All 51 scenarios/17886 units, both slots, five edited targets, 1899 no-op files, complete native ZIP passed. Original failures remained recorded.

Now and Forever exceeded a private 2700-second wait amid execution pauses; no importer defect was established. Resume revalidated inputs and skipped 2786 published graphics. A 10800-second private wait/disk reservation changed no production limit. Final 137-scenario/23343-unit maps, five HTTP edits/two images, three-file 1 002 249 659-byte ZIP passed per-file size/hash/CRC/path/duplicate checks. Receipt resume time was not presented as fresh-import duration.

## Performance, fonts, and gates

Date had 1899 sources/2035 upload parts; repeated full profile serialization (~0.92 MB profile, 1.61 MB operation) remained a measured overhead. Fixes validated each distinct codec/config once per capability call, moved expensive status file checks outside progress locks while reauthorizing, closed metadata handles under the writer lock, and handled SSE lost-wakeup races. Future digest-based operation metadata required explicit migration/recovery tests, not an ad hoc cache.

Historical regression sets included 99 Ren’Py, 31 raster, 124 SDK/host/ZIP, 109 Node, plus overlapping targeted 87/21 sets, TypeScript/612-module architecture. Component fixtures validated all 1899 sources, 2035 parts, wizard draft (~210 KB), upload snapshot 485 KB, catalog 2.40 MB. Managed registration then exposed 19 recipes/five Ren’Py profiles/SDK 2.15/ready health; Island was read only.

Thirty-seven fonts were inspected. Date's main ReemKufi/Alata covered tested Polish letters; Beginnings DINBek/Archive lacked 16 and Now and Forever AveriaSerif/Halogen lacked 14. Friendly Font/OpenDyslexic did not cover every name/heading. Fonts/hinting/game layout/saves were not executed or certified. Steam source hashes/sizes/mtimes remained unchanged, no paid/network/game calls ran. Private evidence: `.artifacts/renpy-modern-tests/`. New variants still require independent source/license/protection and actual-runtime acceptance.
