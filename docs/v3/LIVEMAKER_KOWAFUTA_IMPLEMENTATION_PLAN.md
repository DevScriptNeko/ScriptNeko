# LiveMaker 3 / Kowafuta FD trial — historical record

This summarizes the 17 October 2026 former implementation for kowafutaFD_TrialEdition_ver1.0.1, later archived/replaced. Current status/rules are [rewrite status](../development/game-plugin-rewrite/STATUS.md) and [New plugin standard](../development/NEW_GAME_PLUGIN_STANDARD.md). Complete original: maintainer documentation-history archive.

The complete original is preserved in `reference/documentation-history/2026-10-26/original-documentation.zip` under this document's original path.

## Exact container and inventory

The sole source was a 366 812 835-byte EXE, SHA-256 0ba5f83223bb8cbf7a2ef8e6932a0caf7c29c7c65090ea91b69bd89cf1aeb367, read only as an inert container. The 2 030 080-byte PE prefix preceded vf plus LE version 102 and 11136 entries—not a standalone vff-NUL signature/version. Container 102, LSB/LPB117, GAL105/106/200, PE 3.17.12.26, and trial 1.0.1 were separate versions.

After name/offset indexes, three tables held opaque uint32 metadata, stored-payload CRC32, and uint8 encryption flags. All encryption flags were zero; all 11136 CRCs passed across 363 707 461 stored bytes. The six-byte footer held overlay offset/lv. Compression was 8004 zlib/3132 raw; absent scrambled 2/3 variants were not admitted. Decompression required bounded output, clean EOF, no trailing streams, total budgets.

Inventory: 103 LSB; 7470 LCM (7469 LiveCinema113, one 108); 2568 GAL (2511 GaleX200,40 Gale106,17 Gale105); 419 PrevMenu200 LPM; one LPB117/one LMT113; 12 fonts, 557 OGG, and technical TXT/CUR/DAT. Developer absolute paths inside resources remained inert strings. Loose saves/preferences were never read.

## Typed text and image contracts

Full LSB reading consumed 7226 commands/174 TpWord105 blocks/19517 elements, including 14334 CP932 ushort glyphs—not UTF-16. Branches used command ordinals; original While=-1 remained intact. Confirmed writer scope was 880 fields in 22 files: 840 visible TpWord spans and 40 literal UI producers, validated through bounded dataflow/property 50 consumers. It retained 1019 command references, controls, and ownership counters. Structural Menu lists, object names, comparison keys stayed noneditable. LPB exposed title/two system messages, protecting percent-d placeholders, 15 variables, 218 folder/disk mappings.

All 2568 GAL/2579 frames had one layer in this edition; generic multilayer support was not claimed. Repeated GaleX Frame attributes were preserved lexically instead of removed to fit ordinary XML. Modes included 337 JPEG, 1860 block-reference, 313 plain-zlib GaleX, one two-frame GaleX, and classic 4/8-frame/raw/palette images. Alpha-size fields existed even when AlphaOn=0; indexed transparency compared palette indices, not RGB. All 419 LPM/545 buttons retained Name as script-return keys; 46 names were compared by LSB and visible labels were GAL images.

## Historical acceptance and failures

VFF decoded all 11136 members/408 347 075 bytes, max 12 704 831; three container edits preserved 11133 other payloads. Generated archive review included 180 valid vectors, 1440 mutations, snapshot/CRC/callback/concurrent-cache tests. LSB review compared all 103 files and 3000 mutations with controlled errors/consistent structures. Independent image checks compared 1 118 237 217 pixels, over six million prior-block references, 21 cross-frame references. Twenty real image classes/31 frames included all 2/4/8-frame/palette modes; unrepresentable palette colors failed without quantization.

The SDK integration exposed 23 documents/883 fields, 2568 assets/2579 frames, and 8545 passthrough resources. Full normal host uploaded 44 parts, verified every record, import/finalization replay, no-op EXE, three LSB/one LPB/one approved-frame edit, and single-file native ZIP with unchanged PE. CP932 errors atomically published nothing and preserved earlier ZIP. Source SHA/size/mtime stayed unchanged; no game/network/provider execution occurred.

At closeout, 243 family/SDK cases ran: 241 passed immediately; two test-preparation issues were corrected and only those repeated without production changes. Manifest/Ruff/two-fresh-process Numba checks passed. Historical managed rollout exposed 32 profiles/SDK 2.16/ready health without user-project changes. Private proofs: `.artifacts/livemaker-kowafuta-tests/`, especially host/host-real-proof.json and rollout/stage-proof/source-proof/live-proof.

GARbro LiveMaker references were pinned to b09ee4570ccb1daf6ac56710ee8934dc0b8baeb0 with MIT attribution. GPL pylivemaker was not installed/executed/adapted; application licensing was undecided at that historical checkpoint, not the current licensing declaration. Fonts, gameplay, layout, branching, saves, and new independent protection/legal gates remained separate acceptance.
