# QLIE / Happy Live, Show Up! trial — historical record

The 18 October 2026 acceptance covered the Japanese 1.0 trial, qlie:happylive-trial1.0.0 through SDK 2.16, not arbitrary QLIE games. Former packages were later archived/replaced. Current authority: [New plugin standard](../development/NEW_GAME_PLUGIN_STANDARD.md), [rewrite status](../development/game-plugin-rewrite/STATUS.md). Complete original: maintainer documentation-history archive.

The complete original is preserved in `reference/documentation-history/2026-10-26/original-documentation.zip` under this document's original path.

## Native container and lookup facts

Nine FilePackVer3.1 PACK sources totaled 1 787 785 977 bytes/3811 index records with UTF-16LE names. Each first .key used method 1; others method 2 except one unprotected OGV. Trailing 1791–27661-byte structures were not assumed padding. The HashVer1.4 envelope had a 68-byte header, declared payload, 36 additional bytes, and 1024-byte prefooter block, with 256 buckets.

Static analysis established that its 8-byte positions addressed ordinal tables as 4×ordinal, not PACK payload offsets. The 4-byte field was a UTF-16-unit filename hash masked 0x3fffffff; all 3811 bucket lookups matched. Therefore unchanged names/ordinals/order allowed byte-preserving validated hash tables after payload resizing. Checksums applied to stored protected bytes. Bounded 1PC decompression rejected cycles/bombs; no 3.0 fallback or external EXE/key discovery was allowed. These historical transformation findings do not establish current protection/legal clearance.

Native dataN lookup searched slots 31→0, with loose files first and optional explicit slots. Confirmed consumers used general slot-1. Five duplicate names resolved to data8 audio/data14 UI; older data7 UI stayed passthrough. No package-specific host exceptions were needed.

## Text and graphic scope

Typed happylive-imoscripter-v1 exposed 4309 fields: 4210 dialogues, four choices, 95 messages, plus ten derived autosave previews across 17 physical/15 nonempty documents. UTF-16LE BOM, line endings, names, voice, commands, labels, paths remained. Native subp evaluated Calculation, so changed literals were quoted and bounded below 1024 UTF-16 units including delimiters. This variant rejected ASCII double quotes because escaping was not established; it neither substituted characters nor guessed expressions. Ruby structure/styles/replacement tokens and full percent directives %s, %d, %%%n were protected.

Extensions were insufficient: PNG-named resources included 998 DPNG1/446 PNG; 128 abmp12 envelopes and five JPEG needed separate parsing. Complete census: 1577 assets/1778 views, including 115 raster ABMP and 13 procedural/nonraster envelopes with no fabricated PNGs. Active profile exposed 1563 image assets/1774 views; four shadowed older views remained native. DPNG accepted proved noninterlaced RGB/RGBA8 with IHDR/IDAT/IEND/CRCs; unknown metadata variants failed instead of being discarded. Per-raster limits were 8 million pixels/8192 per axis; geometry, expanded bytes, and collection budgets reserved before decode. ABMP output accounted for combined growth/shrinkage.

## Recorded acceptance

All 3811 payloads/1 788 781 830 logical bytes matched an independent model. Nine no-ops and three complete container edits matched independent serializers; all hash tables/other payloads remained. Twenty-seven archive tests included 350 mutations, 140 concurrent reads, snapshot/callback checks. All text fields and 122 changed graphic envelopes were independently serialized/decoded; 14 scenario/18 image tests passed.

Normal HTTP host imported nine sources, 15 documents/4309 fields, 1774 graphic views, 2233 passthrough assets. Replay/finalization, no-op, four text/two image edits, nine-file native ZIP, and atomic invalid-text refusal passed while preserving prior ZIP. Full host took 938.819 seconds; family closeout recorded 216 passes, Ruff, 31 manifests without errors, two fresh processes. Historical managed registration showed 33 profiles/ready health/read-only Island.

Sources retained SHA/mtime; network/AI/game execution were blocked and user data unchanged. Private proofs: `.artifacts/qlie-happylive-tests/`, including archive/native-corpus-proof, semantics/native-scenario-proof, images/native-image-proof, host/normal-host-proof, rollout/stage-proof/live-proof. GARbro ArcQLIE/Encryption references were pinned to b09ee4570ccb1daf6ac56710ee8934dc0b8baeb0 with provenance/notices, not treated as ready-made writers. Fonts, layout, gameplay, save compatibility, and new independent source/protection review remained separate gates.
