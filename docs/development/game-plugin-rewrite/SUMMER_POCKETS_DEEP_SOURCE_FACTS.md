# Summer Pockets: deeper source review and checksums

> **Dated research checkpoint — reviewed 27 October 2026.** The investigations, plans, edition fingerprints and test totals below apply to their stated original checkpoint. A format fact or proposed gate is not a current full-game support or runtime acceptance claim. Current implemented scope is defined by the installed plugin code, versioned manifests and corresponding tests. No historical result was rerun by this documentation review.

Checkpoint: 22 October 2026. This continues the [initial gate](SUMMER_POCKETS_SOURCE_GATE.md) with explicitly authorized raw-table and bounded raw-member hash comparisons. There was no game execution, scenario compilation, EXE key recovery, resource publication, copied tool code or new dependency. Format facts remain separate from code-copying rights; an empty historical LICENSE does not prohibit independent data analysis.

## Expanded primary-source review

| Source and pin | License/provenance | Established scope |
| --- | --- | --- |
| wetor LucaSystemTools `d84738a787619b77d5b8e49007b16ddbc0c6a74b`, `PakTools.cs` | Root MIT, wetor 2021; file credits marcussacana 2018 and later wetor. Do not assume rights to every ancestor. | Heuristic offset/size search, filename bit and header copying, without typed extra-table semantics. |
| marcussacana LucaSystem `786df1276c6f3c3b1595fece86ed2f07d06a53e3`, `PAKManager.cs` | No root/file license found. Facts only; no code reused. | Older unknown fields and directory heuristic; skips rather than explains metadata. |
| thedanill LB_repack `b4da9adb769f2298ba7463040322593c2e1fd4e0`, `pak_archive.py` | No established code license; no samples, SCRIPT.PAK or assets fetched. | Describes a no-checksum form, but assumes a fixed 40-byte header/directory, not this n-descriptor layout. |
| thedanill LuckSystem `75c74dab1d42dc347ac4509bba380c417202621b`, `pak.go` | Empty historical LICENSE; no copying. | 32-bit flags and heuristic directory, not a semantic descriptor dictionary. |
| BaoLyHoseki `482d0085df09a74c8b3cf60313e64b015f2545ae`; finsofblueimnotyou `3a7ab35dc403280f5272be6bb2fab031882b0dfb` | Crate Cargo/license MIT, G2 2024; older forks, distinct from later GPL upstream. | Same partial G2 model, without n×6 or typed functions. |
| GARbro/crskycode ArcPAK history | Per-file MIT, morkt 2018; last file commit `b35a80dcdcc1073663fba1189ac2c84c27a729c2`. | No newer explanation found; val1/val2/val3 remain unnamed. |

This is the inspected source set, not a claim that no other documentation exists. Codeberg/GitHub issue lists were empty at review. No author was contacted and no game attachments were downloaded. Exact links are retained below.

## Leads that do not establish outer checksums

LuckSystem `8146592658f61cd4016464fa67da6348c6bbc3af`, Fork-TECHNICAL Patch 4 and Fork-CHANGELOG discuss Summer RawSize, LZW block lengths and CZ3 carry-over, not PAK type 11/8. Its current MIT declaration does not close historical contribution-rights chains.

LucaSystemTools issue 12, by masagrator, describes a patch PAK that omits unchanged bodies and zeroes their offsets, lengths and necessary extra entries. This suggests presence dependencies, not every type's meaning. PARTS2.zip was not downloaded.

Danar435 lbee-restoration NOTES at `d3b9a907b8d2da45035e7c78b7a43cdb4e3014a0` and commit `7eab73617228060b507517b1a381454193718c65` describe incomplete metadata/overlay handling. That commit/current repository has GPLv3. No patch or code was executed, copied or reproduced. It does not map the new Summer type numbers.

## Experimental type-11/8 result

Yann Collet's xxHash specification at `d9dfb8203cd67c576f1d46965ef5c0e48582196d` defines noncryptographic XXH64 with a public seed, modulo-64-bit arithmetic and little-endian lanes. The specification carries its own permissive notice; the library has a separate BSD-2-Clause license. The independent implementation imports no xxHash library. Nine numeric sanity vectors and a mathematically generated data sequence were checked independently. `cli/xsum_sanity_check.c` itself is GPL-2.0-or-later, Yann Collet 2013–2021; do not apply the library's BSD license to that file or copy its implementation.

| Archive | Members | Raw bytes | Match |
| --- | ---: | ---: | --- |
| PARAM | 6 | 347,035 | 6/6, same order and multiset |
| SCRIPT | 427 | 15,714,911 | 427/427, same order and multiset |

Each slot equals LE64 XXH64(seed 0) over the exact raw member bytes. Calculated-series SHA equals stored-table SHA in both archives. Name variants, FNV1/FNV1a and Murmur64A/B did not match. This initial proof excluded the other 16 archives. Independent review found no specific defect; four generated tests passed. Review covered framing, order, 64 KiB reads, metadata rechecks and source stats without rerunning the installation probe. `standard64-probe.json` contains no prose, names or payloads.

The match establishes checksum values, not where runtime consumes them or whether their purpose is integrity, deduplication or another policy. It proves neither licensing protection nor its absence. No secret-seed search, EXE inspection or control removal occurred. Independently implemented standard checksum logic is distinct from access-control bypass.

## Remaining fields and sample relationships

Type 11/8 was confirmed for PARAM/SCRIPT without a vendor specification of its runtime consumer. Types 0/4, 1/2, 2/1, 3/1 and 4/2 lacked a semantic dictionary. In the active primary reader, byte 33 bit 0x02 means filenames; bit 0x04 remained unexplained, and correlation with extra tables was not equivalence. Bit 0x01 corresponded to 12 extra bytes per entry in G2, with full semantics still separate.

Local findings: 0/4 and 2/1 are entirely zero; 3/1 contains only 0/2/3 and is not simply the CZ type. The optional 12-byte region has 8,694 records, all with third LE32 zero. First LE32 matches header bytes 24..27 in 72/72 selected CZ samples. Second matches 28..31 in 45/45 headers at least 32 bytes long; the other 27 headers end at 28, so those positions are not header fields. Do not turn 45/72 into universal eight-byte copying.

G2 `common.rs` calls the LEu16 pairs at 24/26 bounds_width/bounds_height, and 28/30 unknown_width/unknown_height (local offset_width/height); the latter are read only for length above 28. Those are tool-author names, not runtime interpretation. The crate's GPL-3.0-or-later review remains separate; no code was adopted. The seven-byte PARTS gap contains six printable ASCII bytes plus NUL and a header reference. Its content/names were not reported, and it cannot be removed as padding.

Independent raw-hash/public-field analysis is admitted; unknown structure alone does not prohibit it. Negative hash candidates prove neither encryption nor permission to ignore dependencies. No legal guarantee or content-publication rights follow.

## Implemented variant review

`luca-pak-xxh64-v1` passed 18 layout/integrity tests, six incremental-hasher tests and 22 clear-PAK regressions. Coverage includes the public SDK harness, canonical snapshots, unknown-descriptor rejection and verification of bytes actually copied. XXH64(empty) is `ef46db3751d8e999`, not zero. A separately observed offset 0 / length 0 / checksum 0 record is a container sentinel, not an altered hash algorithm; other empty combinations are rejected. Synthetic empty replacement does not qualify game-level deletion. Review read no installation payload.

## Complete streaming scan

A later independent scan covered 18 non-font PAK and 8,298,065,950 raw bytes in 289.163 seconds. All 56,232 nonempty records matched their ordered LE64 XXH64(seed 0) slots. The only remainder was the proved 0/0/0 placeholder; no other mismatch occurred.

Reads were at most 64 KiB and the hasher retained at most 31 pending bytes. Every archive's metadata, size, modification time and identity were rechecked. No resource output, font bodies or payload decoding occurred. Six hasher tests and independent review passed. This qualifies the shared checksum, **not writers for all 18 archives**, other descriptors/flags or runtime consumption.

The current metadata_summary accepted all five N1/flags-6 archives: 870 records, correct table bounds, no unknown trailer, and correspondence with the earlier raw scan's 869 nonempty checksums plus one sentinel. That metadata-only check did not reread payloads or claim to call _verify_source again. Public write scope remains distinct from broader analytical coverage. See [metadata implementation](SUMMER_POCKETS_METADATA_RESEARCH.md).

## Private evidence location

The source-review and hash-comparison reports are retained in `.artifacts/game-plugin-rewrite-summer-deep-20261022/`, including `standard64-probe.json` and the later streaming-scan evidence. These private reports record bounded observations and hashes; they are not included in the public manual source download.

## Pinned source links

These links preserve the original source-review references; the recorded review date is not renewed by this translation.

- [Source 1: PakTools.cs](https://github.com/wetor/LucaSystemTools/blob/d84738a787619b77d5b8e49007b16ddbc0c6a74b/LucaSystemTools/LucaSystemTools/PakTools.cs)
- [Source 2: PAKManager.cs](https://github.com/marcussacana/LucaSystem/blob/786df1276c6f3c3b1595fece86ed2f07d06a53e3/LucaSystem/PAKManager.cs)
- [Source 3: pak_archive.py](https://github.com/thedanill/LB_repack/blob/b4da9adb769f2298ba7463040322593c2e1fd4e0/utils/pak_archive.py)
- [Source 4: pak.go](https://github.com/thedanill/LuckSystem/blob/75c74dab1d42dc347ac4509bba380c417202621b/pak/pak.go)
- [Source 5: header.rs](https://github.com/BaoLyHoseki/lbee-utils/blob/482d0085df09a74c8b3cf60313e64b015f2545ae/luca_pak/src/header.rs)
- [Source 6: header.rs](https://github.com/finsofblueimnotyou/lbee-utils/blob/3a7ab35dc403280f5272be6bb2fab031882b0dfb/luca_pak/src/header.rs)
- [Source 7: ArcPAK.cs](https://github.com/morkt/GARbro/commits/master/ArcFormats/Key/ArcPAK.cs)
- [Source 8: Fork-TECHNICAL.md](https://github.com/wetor/LuckSystem/blob/8146592658f61cd4016464fa67da6348c6bbc3af/Fork-TECHNICAL.md#patch-4--incorrect-rawsize-in-cz-block-table)
- [Source 9: Fork-CHANGELOG.md](https://github.com/wetor/LuckSystem/blob/8146592658f61cd4016464fa67da6348c6bbc3af/Fork-CHANGELOG.md)
- [Source 10: 12](https://github.com/wetor/LucaSystemTools/issues/12)
- [Source 11: NOTES.md](https://github.com/Danar435/lbee-restoration/blob/d3b9a907b8d2da45035e7c78b7a43cdb4e3014a0/NOTES.md)
- [Source 12: 7eab73617228060b507517b1a381454193718c65](https://github.com/Danar435/lbee-restoration/commit/7eab73617228060b507517b1a381454193718c65)
- [Source 13: xxhash_spec.md](https://github.com/Cyan4973/xxHash/blob/d9dfb8203cd67c576f1d46965ef5c0e48582196d/doc/xxhash_spec.md)
- [Source 14: common.rs](https://github.com/G2-Games/lbee-utils/blob/69a238702a83690a4da53fb8611206b496fdd150/cz/src/common.rs#L202-L312)

