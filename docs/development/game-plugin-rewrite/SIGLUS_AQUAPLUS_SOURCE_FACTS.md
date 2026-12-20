# Siglus and AQUAPLUS Steam: sources and implementation boundaries

> **Dated research checkpoint — reviewed 27 October 2026.** The investigations, plans, edition fingerprints and test totals below apply to their stated original checkpoint. A format fact or proposed gate is not a current full-game support or runtime acceptance claim. Current implemented scope is defined by the installed plugin code, versioned manifests and corresponding tests. No historical result was rerun by this documentation review.

Checkpoint: 22 October 2026. Establish format facts before implementing another module. No third-party tool or game is executed or adapted. A tool license does not grant rights to game assets or settle which operations are permissible on an installation. See [legal and distribution boundaries](LEGAL_AND_SOURCES.md).

## Implementation decision

The best-supported next format is **Steam `Texture`, keyless LZSS and RGBA**, alongside the existing clear SDAT transport. An independent implementation must require the explicit variant, exact header, calculated pixel size and complete stream termination. A writer may emit its own literal tokens without borrowing a match-search algorithm. Preserve unknown fields, dimensions and all later sections; unchanged exports must be byte-identical. Begin with synthetic fixtures, then qualified in-memory samples. This is a narrow format decision, not full AQUAPLUS or runtime support.

Inner BIN and Siglus dialogue require more evidence. Do not import heuristic string scanning, keys, secret discovery or EXE changes. Clear Scene and nested PCK metadata can be studied separately.

## Source provenance

The pinned links at the end retain the original primary-source references.

| Source and pin | Recorded event | License and evidential scope |
| --- | --- | --- |
| scientificworld/GARbro-Mod, `ArcSDAT.cs`, `d2882f03b8ffa0094e5a289e2a3a27425dbac647` | Steam SDAT added on 16 April 2026 | Full per-file MIT notice, copyright morkt 2026; commit by scientificworld. Reader only, `CanWrite=false`. Preserve the distinction between authors; no code adopted. |
| marcussacana/AquaPlusEditor, `TEX.cs`, `ce068288217e287da62d7e6a38300a56b290b238` | Snapshot 24 April 2024; Steam reader/writer added in `c469945ceca213f01497e65700f8fda0c5db51f1` on 27 January 2020; changed in `bf42ebf6d73b4bc40219063f97f3e5043cd0c2bf` on 30 January 2020 | No file notice or LICENSE in the inspected full tree. Format facts only; no code, dependency or binary adopted. |
| AquaPlusEditor `PAK.cs`, `CSTS.cs`, `DBD.cs`, same snapshot | Last CSTS change at that pin: `cae5efc583c5ba98bc68ae8ce6a85b538854d043`, 27 June 2022 | No per-file notices found; same unestablished licensing scope. A class named PAK does not identify every `.pck`. |
| scientificworld/GARbro-Mod, `ArcSCENE.cs` | Scene added in `66c51ceafefb774dfc218be29a79af98d19e9035`; lookup added in `764651faeeeb98ef1b35e9d264b18af701941aa5`, both 8 July 2026 | Per-file MIT, copyright morkt 2026; commits by scientificworld. Reader only. Key acquisition is outside the accepted scope. |
| hiroshil/SiglusEngine, `SceneUnpacker.py`, `GameexeUnpacker.py`, `82cf34e37ced71c8638f5eaf449136fa3722e76d` | 9 November 2020 snapshot | No file notices or root LICENSE in the inspected tree. README credits earlier authors. Not treated as a separately licensed library. Stage-separation facts only; no Decryption, key lists or DLL. |
| xmoezzz/siglus_rs, `scene_pck.rs`, `gameexe.rs`, `5f358ef1360b0439e92aed2b749e8f25d8721954` | Release 1.0.0, 8 October 2026 | No separate notices in the inspected file beginnings. `siglus_assets/Cargo.toml` and root LICENSE declare MPL-2.0. Facts only, without dependency, runtime or key-recovery paths. |

Jirehlov's SiglusSceneScriptUtility at `85700715aed8695a95183bb973f981a61ae9d9c7` (14 October 2026) describes an independent compilation reproduction. Its LICENSE offers Unlicense or 0BSD, copyright contributors 2026. The description and license were reviewed; neither its compiler/decompiler nor key workflow was adopted.

## Steam TEX format and transform function

The source distinguishes Steam from console files. Steam has a 12-byte, space-padded `Texture` label; LE32 section length at `0x0c`; eight preserved bytes at `0x10`; LE32 stored length at `0x18`; LE16 width/height at `0x1c/0x1e`; data begins at `0x20`. The RGBA branch swaps channels for the host bitmap; the physical stream is RGBA. Do not reproduce the incorrect DEBUG length assertion.

Local `LZ77` has a separate 16-byte header: magic, LE32 expanded length, operation count and token-data offset. Separate flag bytes precede tokens and are consumed MSB-first. A literal is one byte; a back-reference uses two byte values for distance and length with base 3, including overlapping copying. This is keyless repetition compression, not a licensing or authorization check. It is not Nintendo LZ10/11. The source does not specify a CRC. Its C# implementation narrows a reference length to byte; edge values need an explicit parser decision rather than silently accepting a broader grammar. An initial variant may reject unconfirmed tokens.

The independent contract adds dimension, decompression and operation limits; exact flag/token consumption; rejection of zero distances and references before the output start; exact output size; cancellation; canonical snapshots; and separate tail validation. Do not replace the entire source with a PNG or zero unknown fields. Literal-only encoding is a conservative writer choice, not adoption of the source compressor.

GARbro `ArcTEX.cs` at `b09ee4570ccb1daf6ac56710ee8934dc0b8baeb0` (per-file MIT, morkt 2016) instead describes **`TEX PACK0.02`**, a name table and raw spans. It does not establish Steam `Texture` compatibility.

## AQUAPLUS BIN and nested PCK

`PAK.cs` describes the same `Filename`/`Pack` sections as the qualified SDAT transport: raw storage, without an additional secret. Local Model PCK prefixes support this candidate, but the full inner index requires separate depth and total-size limits; an extension alone is insufficient.

The next census admitted only **metadata at depth 1**: pass a bounded substream of an existing raw PCK to the same independent SteamSDATCodec. Require complete section recognition, safe names and disjoint spans. For `.tex` members, read only recognized header/tail metadata, without model, font or unknown bodies. Rejection remains rejection. This does not add a recursive host API or an editable model profile. It expands the measured image denominator: 197 is not the total number of images in either build.

CSTS recognizes LE magic `STSC` and heuristically scans UTF-8 NUL strings and possible offsets after selected opcodes. It lacks a complete parser, all-reference validation and safe relocation proof. DBD also guesses string-table starts and pointer cells. Neither establishes that arbitrary `.bin` files contain dialogue or that bytecode. No XOR/compression transform has been admitted here. Unknown data remains unknown and is not automatically called protection. A text implementation needs a structural census and exact record, control and reference contracts.

AquaPlusEditor's README also describes SDAT decryption and EXE/font patching. That separate workflow was not run and is unnecessary for already clear sections. An absent license does not prevent independent recording of format facts; it prevents assuming permission to adopt the implementation.

## Siglus: clear directory versus scenario layers

ArcSCENE accepts header length `0x5c`, four matching scene counts, clear UTF-16LE name indices with code-unit offsets, and clear raw positions/sizes. The additional-key flag is at `0x54`. Its reader separates a fixed outer transform, an optional second key and LZSS. Key acquisition/guessing is not admitted. `CanWrite=false` is not a complete writer contract. Neighboring `ArcPCK.cs` describes **Flix**, neither Siglus nor AQUAPLUS.

GameexeUnpacker separates eight clear bytes, a fixed layer, an additional key only for flag 1, a compression header and UTF-16LE output. Names such as `Decrypt*` do not determine legal or functional status. The newer engine author explicitly describes the second key as needed for protected resources and documents a distinct historical string-table transform. Do not equate those layers with ordinary channel rearrangement or LZSS. No key material, key database or EXE was inspected.

**Local decision:** the ES edition's additional-key layer is not admitted for reversal. EN flag 0 establishes that this additional key is not required; it does not establish plaintext or qualify every transform. Independent metadata-only inspection and opaque raw no-op are possible. Dialogue reading still requires separate evidence for the fixed transform, decompressed record structure, string table, controls and offset relationships. None was implemented in this iteration.

## Local metadata evidence

The private independent `sources/probe_headers.py` and `header-census.json` in `.artifacts/game-plugin-rewrite-gry3-extended-20261022` contain counts, hashes and header fields, without published game text or images.

| Sample | Confirmed observation | Boundary |
| --- | --- | --- |
| Rewrite+ SceneEN / GameexeEN | 92/8 bytes read; 168 scenes; all four counts agree; flag 0 / word 0 | No scene bodies or embedded sources read. |
| planetarian HD ES SceneES / GameexeES | 92/8 bytes; 33 scenes; matching counts; flag 1 / word 1 | No key acquisition or layer reversal attempted. |
| AQUAPLUS Model, both builds | 16 quantile samples from each set of 235/246 `.pck`; all start with `Filename` | At most 48 bytes per sample; no inner-index/body decoding. |
| AQUAPLUS DataBase2 | 16 samples from each set of 578/351 BIN; no qualified magic | Prefixes only; no string scanning. |
| PatternFade and loose TEX | 32 + 5 samples, all `Texture`/`LZ77`; bounds and flag-byte arithmetic pass in 37/37 | 35 expanded sizes equal `4*w*h`, with identical opaque format bytes; two equal `w*h` with different format bytes, outside the planned RGBA variant. |

TEX reads stopped at 48 bytes, including the compression header but no image tokens. No decompression, pixel/prose decoding, font reads, game writes, uploads or EXE execution occurred. Source stats were unchanged. This is sampling, not a census of every image or BIN.

## Independent TEX pilot and writer gate

The independent `plugins/engines/vn_aquaplus_container/texture.py` implements explicit `steam-texture-rgba-lzss-v1`, with synthetic tests for channels/alpha, overlapping references, exact EOF, canonical snapshots and a separate simple decoder. No upstream code was copied. Package and registry integration remain the integrator's decision.

Nine real RGBA samples decoded to in-memory PNG and passed empty/equal byte-exact no-op. All had later sections, so the base variant correctly rejected changes: copying bytes alone does not prove safe tail relocation. Six PatternFade samples had 88 bytes of metadata after align8. These are sections, not zero padding. Source SHA/stats were unchanged. `sources/tex-selected-proof.json` stores only hashes/results.

Inori/SoftwareDevelopment `png2tex` at `ee1a94d67abc78852cb470138d9e35d3c252b5ba` explicitly leaves the final Part unexplained and concerns an older variant. Its Part removal and artificial padding were not adopted. No per-file or root LICENSE was found in the inspected source. Neither that implementation nor its neighboring inline-assembly decompressor was used.

The next writer step must explain later sections and their addressing, or use a distinct variant that preserves positions. The current base writer supports the synthetically confirmed form ending in zero align8 padding. Unknown-tail images remain readable and support identical no-op, without a false native-export claim.

### Distinct variant preserving tokens and positions

A later census read only header/tail metadata and **zero image-token bytes**: 192 PatternFade images plus five loose TEX. Of 197 headers, 195 have recognized RGBA format; 193 have exactly 88 tail bytes: `Parts` length 52/count 1, eight LE f32 values `0,0,width,height,0,0,1,1`, zero alignment, `Anime` length 20/count 0, then zero alignment/terminator. Two other RGBA files have 216/1976-byte tails; two other formats have 376-byte tails. They are not automatically qualified. Evidence: `sources/tex-metadata-census.json`. Identical tails accompanying previously different pixel SHA values are not per-image checksums. Geometric field names are inferred from values, not manufacturer declarations.

This supports separate `steam-texture-rgba-fixed-tokens-v1`: require that exact tail and unchanged dimensions; **preserve every position and every byte except literal image values**. Original flags, operation count, reference distance/length, section lengths, prefix and tail remain identical. Every target reference must satisfy the same byte-copy relation; unrepresentable images are rejected. Replacing literal values then yields the requested RGBA under the original grammar without moving/interpreting animation sections. This is stronger than no-op proof but does not allow arbitrary edits or establish runtime acceptance. A uniform byte-value transform preserves copy relations; an isolated pixel often does not. It does not qualify a growing writer for files with later sections.

The selected proof was repeated on final code: 9/9 decode and empty/equal no-op; 7/9 constant synthetic RGBA targets pass native write and full re-decode with identical lengths/prefix/tail. The two different tails still reject changes. A real host proof covered one TEX and 89 opaque passthrough records in a complete PatternFade: full no-op SHA, one changed image, all 90 records checked, a 9,805-byte delta and exact SHA reconstruction. Temporary output was removed; source SHA/stats stayed unchanged. No runtime test occurred.

### Wider TEX denominator: Exi and models

The 197 total above covers only PatternFade 192 and five loose files. The existing outer-index inspection also finds 315 direct `.tex` records in `1151451/6150670/Data/Exi_UT2.sdat`, whose Filename/Pack form is accepted. The next stage was restricted to their headers/tails under the same TEX gate, without other `.exi` or font reads. Different descriptors/tails do not automatically qualify as RGBA or writable.

That stage read 305 non-font bounded 48-byte prefixes; ten font-like names were excluded before header/body reads. None of the 305 qualified for the strict TEX header. No further tokens/tails or `.exi` were read and no pixels decoded. Three subsequent 16-byte samples suggest a compact header: eight opaque descriptor bytes, LEu32 length and LEu16 dimensions. The earlier 48-byte reads may therefore include up to 32 uninterpreted body bytes; **do not describe this entire stage as zero raw-payload reads**. A matching one-byte-per-pixel size does not establish channels, palettes or BCn. `TEX.cs` recognizes a sectionless path but neither names the descriptor nor supplies a complete compact contract through its returned stream offset. Evidence: `sources/tex-exi-metadata.json`. This unresolved format is not automatically protection or corruption.

The other build's Exi outer index rejects duplicate/case-colliding names. This is not evidence of protection or damage, but profile matching cannot ignore it. Container rules were unchanged at this stage.

A separate depth-1 metadata census opened 235/246 confirmed Model PCK containers: 2,683/2,630 `.mdl`/`.anm` records and zero direct `.tex`. It did not read model/animation bodies or exclude embedded textures. It adds no recursive host API or full model profile.

### Complete proof for this TEX scope

`sources/tex-top-level-proof.json` covers all 197 PatternFade/loose records using one unchanged independent codec implementation.

| Asset build | TEX inspected | Decode and empty/equal exact no-op | Synthetic fixed-token target and re-decode |
| --- | ---: | ---: | ---: |
| 1149551/6086398 | 93 | 92 | 91 |
| 1151451/6150670 | 104 | 103 | 102 |
| Total | 197 | 195 | 193 |

Two read rejections have other opaque format bytes. Two further change rejections have different tails but remain valid RGBA reads/no-op. Full SHA/stats of all seven sources stayed identical. No game images were persisted, installations changed or runtime executed. The 2,474 seconds measures verification, not import speed alone.

Private `sources/tex-profile-proposal.json` qualifies only the 192 checked PatternFade records in two archives of 90/102 records. It binds codec pin, full source SHA from the complete proof, exact key sets, name SHA, sizes and decode/no-op/change outcomes. It neither publishes nor activates a profile. Loose TEX need separate single-file bindings and writable/read-only/unknown separation. Exi and models remain separate gates; 197 is not every image in either game.

## Pinned source links

These links preserve the original source-review references; the recorded review date is not renewed by this translation.

- [Source 1: ArcSDAT.cs](https://github.com/scientificworld/GARbro-Mod/blob/d2882f03b8ffa0094e5a289e2a3a27425dbac647/ArcFormats/Leaf/ArcSDAT.cs)
- [Source 2: d2882f03b8ffa0094e5a289e2a3a27425dbac647](https://github.com/scientificworld/GARbro-Mod/commit/d2882f03b8ffa0094e5a289e2a3a27425dbac647)
- [Source 3: TEX.cs](https://github.com/marcussacana/AquaPlusEditor/blob/ce068288217e287da62d7e6a38300a56b290b238/AquaPlusEditor/TEX.cs)
- [Source 4: c469945ceca213f01497e65700f8fda0c5db51f1](https://github.com/marcussacana/AquaPlusEditor/commit/c469945ceca213f01497e65700f8fda0c5db51f1)
- [Source 5: bf42ebf6d73b4bc40219063f97f3e5043cd0c2bf](https://github.com/marcussacana/AquaPlusEditor/commit/bf42ebf6d73b4bc40219063f97f3e5043cd0c2bf)
- [Source 6: PAK.cs](https://github.com/marcussacana/AquaPlusEditor/blob/ce068288217e287da62d7e6a38300a56b290b238/AquaPlusEditor/PAK.cs)
- [Source 7: CSTS.cs](https://github.com/marcussacana/AquaPlusEditor/blob/ce068288217e287da62d7e6a38300a56b290b238/AquaPlusEditor/CSTS.cs)
- [Source 8: DBD.cs](https://github.com/marcussacana/AquaPlusEditor/blob/ce068288217e287da62d7e6a38300a56b290b238/AquaPlusEditor/DBD.cs)
- [Source 9: cae5efc583c5ba98bc68ae8ce6a85b538854d043](https://github.com/marcussacana/AquaPlusEditor/commit/cae5efc583c5ba98bc68ae8ce6a85b538854d043)
- [Source 10: ArcSCENE.cs](https://github.com/scientificworld/GARbro-Mod/blob/764651faeeeb98ef1b35e9d264b18af701941aa5/ArcFormats/RealLive/ArcSCENE.cs)
- [Source 11: 66c51ceafefb774dfc218be29a79af98d19e9035](https://github.com/scientificworld/GARbro-Mod/commit/66c51ceafefb774dfc218be29a79af98d19e9035)
- [Source 12: 764651faeeeb98ef1b35e9d264b18af701941aa5](https://github.com/scientificworld/GARbro-Mod/commit/764651faeeeb98ef1b35e9d264b18af701941aa5)
- [Source 13: SceneUnpacker.py](https://github.com/hiroshil/SiglusEngine/blob/82cf34e37ced71c8638f5eaf449136fa3722e76d/SceneUnpacker.py)
- [Source 14: GameexeUnpacker.py](https://github.com/hiroshil/SiglusEngine/blob/82cf34e37ced71c8638f5eaf449136fa3722e76d/GameexeUnpacker.py)
- [Source 15: README.md](https://github.com/hiroshil/SiglusEngine/blob/82cf34e37ced71c8638f5eaf449136fa3722e76d/README.md)
- [Source 16: scene_pck.rs](https://github.com/xmoezzz/siglus_rs/blob/5f358ef1360b0439e92aed2b749e8f25d8721954/crates/siglus_assets/src/scene_pck.rs)
- [Source 17: gameexe.rs](https://github.com/xmoezzz/siglus_rs/blob/5f358ef1360b0439e92aed2b749e8f25d8721954/crates/siglus_assets/src/gameexe.rs)
- [Source 18: Cargo.toml](https://github.com/xmoezzz/siglus_rs/blob/5f358ef1360b0439e92aed2b749e8f25d8721954/crates/siglus_assets/Cargo.toml)
- [Source 19: LICENSE-MPL-2.0](https://github.com/xmoezzz/siglus_rs/blob/5f358ef1360b0439e92aed2b749e8f25d8721954/LICENSE-MPL-2.0)
- [Source 20: 85700715aed8695a95183bb973f981a61ae9d9c7](https://github.com/Jirehlov/SiglusSceneScriptUtility/tree/85700715aed8695a95183bb973f981a61ae9d9c7)
- [Source 21: LICENSE](https://github.com/Jirehlov/SiglusSceneScriptUtility/blob/85700715aed8695a95183bb973f981a61ae9d9c7/LICENSE)
- [Source 22: ArcTEX.cs](https://github.com/morkt/GARbro/blob/b09ee4570ccb1daf6ac56710ee8934dc0b8baeb0/ArcFormats/Leaf/ArcTEX.cs)
- [Source 23: README.md](https://github.com/marcussacana/AquaPlusEditor/blob/ce068288217e287da62d7e6a38300a56b290b238/README.md)
- [Source 24: ArcPCK.cs](https://github.com/scientificworld/GARbro-Mod/blob/66c51ceafefb774dfc218be29a79af98d19e9035/ArcFormats/RealLive/ArcPCK.cs)
- [Source 25: README.md](https://github.com/xmoezzz/siglus_rs/blob/5f358ef1360b0439e92aed2b749e8f25d8721954/README.md)
- [Source 26: main.cpp](https://github.com/Inori/SoftwareDevelopment/blob/ee1a94d67abc78852cb470138d9e35d3c252b5ba/WhiteAlbum/png2tex/main.cpp)

