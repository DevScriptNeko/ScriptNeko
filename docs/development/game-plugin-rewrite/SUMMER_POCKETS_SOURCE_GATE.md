# Summer Pockets: fresh selection and separate format gates

> **Dated research checkpoint — reviewed 27 October 2026.** The investigations, plans, edition fingerprints and test totals below apply to their stated original checkpoint. A format fact or proposed gate is not a current full-game support or runtime acceptance claim. Current implemented scope is defined by the installed plugin code, versioned manifests and corresponding tests. No historical result was rerun by this documentation review.

The [current checkpoint](SUMMER_POCKETS_CURRENT_STATUS.md) describes LUCA 1.2.0, all 10,847 recognized CZ images and 421 scripts, full preview with an intentional native-export block and a separate limited writable subset. The initial gate below records how those facts were established, not a present whole-game export promise.

Later research identified type 11/8 as LE64 XXH64(seed 0) of raw member bytes: 56,232 nonempty members across 18 archives, plus one 0/0/0 placeholder. LUCA 1.1.0 added explicit luca-pak-xxh64-v1 with checksum validation/update. This does not itself parse dialogue/CZ. [Metadata research](SUMMER_POCKETS_METADATA_RESEARCH.md), [deep facts](SUMMER_POCKETS_DEEP_SOURCE_FACTS.md).

## Fresh local input and initial refusal

On 22 October 2026, new files in `D:/Gry2/3418571/22108909` replaced the zero-header input. Neither its earlier skip nor Little Busters qualification transfers to these files. [Source policy](LEGAL_AND_SOURCES.md) remains applicable. A separate synthetic hardening of the old clear variant in LUCA 1.0.1 did not admit this edition. Initial local reads were metadata-only, without member/font bodies; the original source reviewer used separate reports rather than reading the installation.

The private census covered 58 files and a valid x64 PE: SummerPockets REFLECTION BLUE, VISUAL ARTS, version 1.4.2.1. All 18 non-font PAK headers were nonzero; 20 font PAK bodies were excluded. Official title correspondence is not a fingerprint.

LE32 at 0x0C is 4 in two archives and 2048 in sixteen. Field 0x10 is nonzero once (3540); 0x14–0x1C are zero. Observed word-at-0x20 groups:

| Value | Files |
| --- | --- |
|0x080b0601|5|
|0x01030703|2|
|0x080b0702|1|
|0x01030604|1|
|0x080b0602|2|
|0x01030602|3|
|0x02010602|1|
|0x04000604|1|
|0x02010603|2|

These observations did not establish descriptor meaning. None matched the then-admitted luca-pak-clear-v1 flags 0/0x200. The census called no inspect/read_member or transformation. Similar headers established a family hypothesis, not variant admission.

## Author sources and provenance

G2 lbee-utils commit 69a238702a83690a4da53fb8611206b496fdd150 was confirmed on both GitHub mirror and canonical Codeberg main. The web tool could not read Codeberg, but a separate HTTPS API/source-text request succeeded; no newer format fix was found. Workspace Cargo identifies G2. luca_pak/cz Cargo manifests and separate licenses declare GPL-3.0-or-later. Only structural facts were used, without porting code or downloading assets.

LuckSystem v2.3.2 commit e1f3a212368af7080029a8e531bca3466849b9da has an empty LICENSE: size zero, blob e69de29bb2d1d6434b8b29ae775ad8c2e48c5391. That is not MIT. Later master 8146592658f61cd4016464fa67da6348c6bbc3af has MIT, copyright 2026 WeTor, and mentions the Yoremi fork. No complete rights chain was established for every historical contribution; neither version was adopted.

GARbro b09ee4570ccb1daf6ac56710ee8934dc0b8baeb0 ArcPAK.cs/ImageCZ.cs have complete per-file MIT notices, morkt 2018/2019. They are independent factual references; both writers are unimplemented. A tool license is not an asset license. An incomplete code-rights chain does not prohibit independent format facts, but code and facts must remain distinct.

## Outer PAK model

G2 header.rs models nine LE32 fields without a fixed signature:

| Offset | G2 name |
| --- | --- |
|0x00|data_offset|
|0x04|entry_count|
|0x08|id_start|
|0x0C|block_size|
|0x10|subdir_offset|
|0x14/18/1C|unknown2/unknown3/unknown4|
|0x20|flags|

It distinguishes 0x100 extra entry bytes and 0x200 names. Low-three-bit mapping to extra LE32 words is 0→1, 1→2, 2→4, 3→5, 4→7, 5–7→0. It does not explain 0x400, upper bytes or all remaining bits. Calling the word flags does not establish independent booleans, compression, version or encryption; never zero unknown bits.

G2 lib.rs reads LE32 offset/length pairs; absolute position is block index×block_size and length is bytes. Optional 0x100 adds 12 bytes per entry, then 0x200 NUL names. A preceding subdirectory string does not prove numeric subdir semantics. Unknown bytes up to data_offset are preserved. Lossy UTF-8 is not proof of every edition's encoding; new variants require explicit lossless encoding/refusals.

Historical/current LuckSystem pak.go locates tables heuristically and takes a preceding word as name base. This differs from G2's sequential model and does not qualify arbitrary flags. No heuristic is adopted.

SCRIPT arithmetic initially suggested two extra words, catalog 44, end 44+427×8=3460, matching word 40. First offset 3394×4=13576=data_offset; next 32113×4=13576+114876. These are header relations only, not payload or writer dependency proof.

## Correction: descriptor records, not one flags word

ArcPAK.cs has an active reader and separate commented PakDeserializer. The latter suggests byte 32 count n, byte 33 flags, n records of (u8,u8,LE32), alignment four, another LE32 then catalog. Active reader binds byte 33 bit 0x02 to names and the preceding LE32 to their base. Experimental val1/val2/val3 names do not prove type/width/offset or 11/8 meaning.

Catalog starts at align4(34+6n)+4: n=0–4 gives 40/44/52/56/64, explaining G2 without treating n as three independent flags. G2 n=5–7 mapping is incomplete. SCRIPT has n=1, flags 6, descriptor (11,8,10157), alignment 40, name base 3460 and catalog start 44; 10157's semantics were initially unknown. Thus 0x080b0000 already contains descriptor bytes, not upper encryption flags. Old 0x400 corresponds to byte 33 bit 0x04, still unexplained at this gate.

The earlier low3 arithmetic probe read 18 bounded directories/56,233 names: in-file nonoverlapping extents and first offset=data_offset. It did not qualify the codec. Its bounded metadata-tail read included raw bytes later recognized as descriptor tables, without semantic parsing/publication. It is historical/superseded; a zero descriptor-body-read claim applies only to the later full-n probe, not retroactively. Neither read member/font bodies.

The full-n probe found descriptor counts n=1 × 5, n=2 × 7, n=3 × 4 and n=4 × 2, flags 0x06 in 15 files and 0x07 in three. Its 39 descriptor pairs were 11/8 × 18, 3/1 × 6, 1/2 × 10, 4/2 × 3, 0/4 × 1 and 2/1 × 1. Interpreting the second field as width gave count×width spans before data_offset, with the final aligned end matching in 18/18. That supports table structure, not meaning. Correct name bases gave 56,233 unique nonempty names. PARTS differed by seven bytes (3547 versus 3540); its gap was not read or assumed padding. Range audit recorded zero descriptor/member/font-body intersections.

## CZ and separate inner layers

G2 README credits CZ1–4 to LuckSystem/older GARbro without exact ancestor pins. That incomplete chain does not import code or retroactively acquire another repository's MIT label. G2's article distinguishes raw CZ0 and CZ1–4 LZW/pixel transforms, but is not a complete specification/writer proof. It calls header_length u8 whereas pinned common.rs reads LE32/shared 15-byte header. No CZ had yet been observed by this member-free census; no image profile follows.

`SZ`, `CompressCZ` and `ScenePacked` were examples of possible layers, not observed tokens. Each would require its own primary sources, license/function assessment and generated fixtures.

## Next gate and chronology

A bounded metadata-only probe of the complete descriptor/catalog layout may report arithmetic and aggregates while leaving unknowns unresolved; it does not admit a public reader/writer. Changed writing needs evidence for byte-33 flags, descriptor dependencies, name representation and extra-table relationships with offsets, lengths and hashes. Independent metadata comparisons need no LuckSystem code. Generated tests of snapshots, EOF, budgets, cancellation, no-op and append-or-fixed-size writing must precede a local digest-only proof. A clear index does not prove a clear payload. EXE keys, game/helper execution and protection bypass remain outside scope.

The later explicitly authorized stage read raw tables/member hashes and established XXH64. Its broader reads are documented in the deeper source review; do not transfer earlier zero-body claims to it.

## Private evidence locations

The initial `census-current.json`, historical `candidate-directory-arithmetic.json` and later `descriptor-metadata-arithmetic.json` are retained in `.artifacts/game-plugin-rewrite-summer-20261022/`. They distinguish the initial census, low-three-bit hypothesis and full-descriptor model. These private reports are not distributed game resources and are not included in the public manual source download.

## Pinned source links

These links preserve the original source-review references; the recorded review date is not renewed by this translation.

- [Source 1: 3418570](https://store.steampowered.com/app/3418570/)
- [Source 2: lbee-utils](https://codeberg.org/g2_games/lbee-utils)
- [Source 3: Cargo.toml](https://github.com/G2-Games/lbee-utils/blob/69a238702a83690a4da53fb8611206b496fdd150/Cargo.toml)
- [Source 4: Cargo.toml](https://github.com/G2-Games/lbee-utils/blob/69a238702a83690a4da53fb8611206b496fdd150/luca_pak/Cargo.toml)
- [Source 5: Cargo.toml](https://github.com/G2-Games/lbee-utils/blob/69a238702a83690a4da53fb8611206b496fdd150/cz/Cargo.toml)
- [Source 6: LICENSE](https://github.com/G2-Games/lbee-utils/blob/69a238702a83690a4da53fb8611206b496fdd150/luca_pak/LICENSE)
- [Source 7: LICENSE](https://github.com/G2-Games/lbee-utils/blob/69a238702a83690a4da53fb8611206b496fdd150/cz/LICENSE)
- [Source 8: LICENSE](https://github.com/wetor/LuckSystem/blob/e1f3a212368af7080029a8e531bca3466849b9da/LICENSE)
- [Source 9: LICENSE](https://github.com/wetor/LuckSystem/blob/8146592658f61cd4016464fa67da6348c6bbc3af/LICENSE)
- [Source 10: ArcPAK.cs](https://github.com/morkt/GARbro/blob/b09ee4570ccb1daf6ac56710ee8934dc0b8baeb0/ArcFormats/Key/ArcPAK.cs)
- [Source 11: ImageCZ.cs](https://github.com/morkt/GARbro/blob/b09ee4570ccb1daf6ac56710ee8934dc0b8baeb0/ArcFormats/Key/ImageCZ.cs)
- [Source 12: header.rs](https://github.com/G2-Games/lbee-utils/blob/69a238702a83690a4da53fb8611206b496fdd150/luca_pak/src/header.rs)
- [Source 13: lib.rs](https://github.com/G2-Games/lbee-utils/blob/69a238702a83690a4da53fb8611206b496fdd150/luca_pak/src/lib.rs)
- [Source 14: pak.go](https://github.com/wetor/LuckSystem/blob/e1f3a212368af7080029a8e531bca3466849b9da/pak/pak.go)
- [Source 15: pak.go](https://github.com/wetor/LuckSystem/blob/8146592658f61cd4016464fa67da6348c6bbc3af/pak/pak.go)
- [Source 16: README.md](https://github.com/G2-Games/lbee-utils/blob/69a238702a83690a4da53fb8611206b496fdd150/README.md)
- [Source 17: the-cz-image-formats](https://g2games.dev/blog/2024/06/28/the-cz-image-formats/)
- [Source 18: common.rs](https://github.com/G2-Games/lbee-utils/blob/69a238702a83690a4da53fb8611206b496fdd150/cz/src/common.rs)

