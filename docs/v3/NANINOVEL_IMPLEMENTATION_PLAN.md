# Naninovel — historical Please Be Happy / TOUCHSTARVED record

This summarizes former Package API 2 work later archived/replaced. It does not certify all Unity/Naninovel editions or current distribution support. Current rules/status: [New plugin standard](../development/NEW_GAME_PLUGIN_STANDARD.md), [rewrite status](../development/game-plugin-rewrite/STATUS.md). The full journal remains in the maintainer documentation-history archive.

The complete original is preserved in `reference/documentation-history/2026-10-26/original-documentation.zip` under this document's original path.

## Edition contracts

TOUCHSTARVED used Naninovel 1.19/Unity 2020.3.32f1; Please Be Happy used Unity 2021.3.40f1/Addressables 1.19.19, with Naninovel's own version unconfirmed. Unity containers/type trees were inert data: no CLR, game DLL, constructor, or automatic dependency execution.

The package reader/writer preserved UnityFS node/object pathID/classID, references/type data, unchanged objects, external resS ranges, and mipmaps. Explicit hashed field schemas handled missing type trees. Typed script/character/default-managed-text/TMP-UI/Akemi roles protected commands/expressions/identifiers. English-root reachability left 72 non-English scripts/21 exclusively foreign-root textures passthrough while retaining shared resources. Runtime-generated empty font atlases were not localization images.

Image edits explicitly used RGBA32 while preserving geometry, mip counts, alpha, Sprite references; no-op retained native compression. Addressables CRC remained enabled and changed-bundle sizes/CRC/cache versions were updated, not disabled. Five TOUCHSTARVED/334 Please Be Happy physical sources were fingerprinted; independent bounded parsing covered 350 serialized-file catalogs.

## Complete corpus and host evidence

| Edition | Corpus | Ordinary-host result |
|---|---|---|
| TOUCHSTARVED |1492 image assets, 445 documents, 3621 fields, 1937 logical resources; all fields/nine texture categories edited; five-file no-op retained 3 169 115 761 bytes |Complete five-source import/replay, 1526 graphic views, exact no-op, one HTTP text/Alpha8→RGBA32 image edit, all resources re-read; no-op/changed ZIPs: 3 169 116 559 /3 170 581 279 bytes |
| Please Be Happy |2470 images, 790 documents, 3850 fields, 3260 resources; 334-source no-op: 1 872 555 277 bytes; 45 Addressables options updated correctly |Fresh final-code import, all 3850 fields/2470 views, no-op plus text/DXT5→RGBA32 image edit; ZIPs: 1 872 639 251 /1 872 779 688 bytes |

Independent preservation checks covered TOUCHSTARVED: 10,942 untouched objects, 61 145 281 old object bytes, 3 107 677 792 streamed-resource prefix bytes; Please Be Happy: 281 other UnityFS nodes, 24946 objects, 1 238 658 159 old object bytes, 640 209 760 prefix bytes. Every member's fresh-read state/hash and ZIP CRC/hash/streaming response were checked. Intentional NUL text atomically failed without partial outputs or altered earlier ZIPs.

Eighteen large TOUCHSTARVED textures (eight 4096×4096, ten 2048×4096) produced 52 views. All no-ops and 136 corner/tile-boundary pixel edits across 34 nonfirst views preserved full canvases, alpha, and first tiles with independent RGBA32 checks. Thus 1492 assets yielded 1526 views; Please Be Happy's 2470 assets each had one view, with its 1847×2048 maximum separately edited. These tile tests did not themselves publish complete native packages; corpus tests did.

## Fixes and proof boundaries

Lazy PluginManager registration caught validate_config returning a value instead of SDK-required None. A separate registration test covered the fix; corpus processes with earlier code were not relabeled. Fresh host tests used corrected code. Earlier aborted harness receipts for upload-part negotiation and resource/view-count assumptions remained failed history.

Resource review removed retained replacement copies and added shared StagingBudget across assets, changed objects, packages, UnityFS plain/packed streams: 16 GiB live ranges including sparse seek/truncate reservations, 256 MiB free-space reserve even when spools roll to disk. Partial writes/BaseException/close/budget sharing had synthetic tests. TOUCHSTARVED measured 3 170 401 244 peak bytes; Please Be Happy: 3 836 002, below its 75 444 613 bound; close released all reservations.

Per-member metadata validation had quadratic cost (~394 seconds for 3260 resources/334 sources). Immutable authenticated lookup maps with weak snapshot-identity references removed repeated key/name derivation without skipping source/context checks. Sixty-seven targeted tests covered tampering, old IDs, callbacks, immutability, memory release. A separate 176.4-second logical-lookup proof checked both complete resource sets (6 290 153 037 logical bytes) without claiming another image/export corpus. Manifest preflight later explicitly declared UnityPy 1.25.4/LZ4 4.4.5; missing/wrong versions failed before entrypoint import.

Combined `.artifacts/naninovel-tests/final-acceptance-proof.json` binds nine receipts with explicit version/delta scope: 339 native files, 5197 resources, 7471 fields, 3996 graphic views. Sources retained hashes/sizes/mtimes; fixtures closed normally without game/CLR/VM execution. Earlier failures were not converted to passes. Fonts, typography, game behavior, saves, library licensing, and fresh independent-implementation/protection review remain separate gates.
