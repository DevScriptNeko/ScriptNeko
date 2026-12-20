# Historical Silky / Azurite implementation and acceptance

This record summarizes the 17 October 2026 work on the **Shinsou Noise trial**, supplied in `Downloads/dema/digination_0001t`. The former engine plugins were subsequently archived and replaced. These results describe that implementation and edition, not current support or authorization to access another protected release. See the [current plugin standard](../development/NEW_GAME_PLUGIN_STANDARD.md) and [rewrite status](../development/game-plugin-rewrite/STATUS.md).

The full original journal is preserved in `reference/documentation-history/2026-10-26/original-documentation.zip`, under this document's original path. Private test artifacts and game resources are excluded from distribution.

## Proven format and scope

The supplied installation contained seven ARC files with **4,711 members**: 129 data resources, 105 effects, 428 AKB layers, seven movie resources, 30 music resources, 56 script resources (55 MES and `LIBLARY.LIB`), and 3,956 voices. Product version `1.0.0.0` and the `GSIWin` identifier did not define a universal MES grammar.

The index used a little-endian length, transformed variable-length names, and big-endian packed size, unpacked size and absolute offset. It was not the classic fixed-name AI6WIN layout. Compression was an explicit archive property: `lzss4096-zero-fee` for data/scripts and `none` for the other five archives. Equal packed/unpacked sizes did not mean an entry was uncompressed. Original name bytes were retained.

The strict LZSS implementation used a zero-filled 4,096-byte history and `FEE` initialization. All 185 compressed payloads, totaling 52,137,459 unpacked bytes, were checked. Optimized kernels matched the independent Python model on 240 valid streams and 2,400 malformed streams; they retained bounds checks and disabled persistent Numba caching.

## Scenario and image rules

The complete MES/LIB corpus contained **783,214 instructions**, 48,817 validated addresses and 31,268 string operands. Only proven player-facing operands were exposed: **10,282 fields**, including 30 choice labels. The final classification attached confirmed read-only speaker context to 6,618 fields. Technical strings were preserved.

Typed `0A` decoding required signed `MOVSX` semantics before subtraction; an unsigned reference shortcut was incorrect. Cross-MES calls carried function IDs, and the second little-endian address table targeted the position after the `1A` marker. The writer relocated proven addresses, preserved the existing 1,901 newline instructions, and emitted changed plain text through native CP932 `0B` operands. New internal LF, CR, NUL and control sequences were rejected. The 4,096-byte field limit was plugin policy, not an invented native buffer size. Ruby and AKB+ were outside this recipe.

All **428 AKB images** received independent pixel and no-op checks. Native 32-bit alpha remained meaningful regardless of the `0x80000000` flag; that flag controlled background fill outside the crop. Without it, the outside area was transparent black. A 24-bit rectangle used the low flag byte for alpha. Unsupported outside-crop edits, alpha or canvas changes failed explicitly. Technical BIN transition masks and other non-image members passed through unchanged.

## Acceptance and later corrections

- Package API 2 bound all seven archives and immutable language context. Every member was read before and after rebuild; all seven no-op archives were byte-identical. Mixed scenario/AKB edits preserved the other 4,707 members and five entire archives.
- Adversarial review corrected three consumed-source races involving index/hash views, compression buffers and replacement buffers. Verification then covered 240 generated valid archives with 3,076 members and 2,500 index mutations. Output was not published on source or callback substitution.
- The full closeout recorded **175 passing tests**, 29 manifests with no errors and two fresh-process isolation checks. The normal HTTP flow imported the 1.874 GB input in 227 parts, exposed all 10,282 fields and 428 graphics, verified no-op export, then exported three text edits and one approved image. Invalid CP932 preserved the previous ZIP and published no partial results. This host proof took 339.196 seconds.
- A later four-import concurrency test found mutation of a two-entry cache during iteration. Iterating an immutable copy fixed it. The additional proof recorded 30 passing Silky/LiveMaker tests and 1,600 independent reads; the large corpus tests were **not** repeated for that narrow change.

Historical rollout reported 31 read/write profiles, SDK 2.16, a ready host and unchanged access to the existing ISLAND project. Private evidence is under `.artifacts/silky-shinsou-tests/`, including corpus, host, source and concurrency proofs.

## Sources and unresolved limits

Format comparisons used GARbro `ArcAzurite`, `ArcAi6Win` and `ImageAKB` at commit `b09ee4570ccb1daf6ac56710ee8934dc0b8baeb0`, and VNTranslationTools Silky support at `36fbe909d02f2e9bb187443e03e2df595f56bfec`. Required MIT notices were retained in the former plugin distribution. A format comparison or old test result is not a new legal clearance.

The installation remained read-only. No game EXE, DLL, script, installer, saves or preferences were executed or modified. Exported-game behavior, fonts, Polish glyphs and compatibility with existing saves remained unverified.
