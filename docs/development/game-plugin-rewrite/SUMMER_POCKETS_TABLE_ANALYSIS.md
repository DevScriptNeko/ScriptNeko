# Summer Pockets: tables and bounded prefix comparisons

> **Dated research checkpoint — reviewed 27 October 2026.** The investigations, plans, edition fingerprints and test totals below apply to their stated original checkpoint. A format fact or proposed gate is not a current full-game support or runtime acceptance claim. Current implemented scope is defined by the installed plugin code, versioned manifests and corresponding tests. No historical result was rerun by this documentation review.

Checkpoint: 22 October 2026. This separately commissioned metadata study concerns replacement build 22108909. It supplements the [initial source gate](SUMMER_POCKETS_SOURCE_GATE.md) and [independent XXH64 finding](SUMMER_POCKETS_DEEP_SOURCE_FACTS.md). It adds no codec, variant, profile or runtime guarantee.

## Read scope and method

The study covers all 18 non-font PAK: 56,233 directory entries, 39 extra tables and 8,694 optional 12-byte records. `archive_ref` values are ordinal identifiers from the private earlier census, not archive names. Reports retain aggregates, categories and digests without resource names, raw tables, prose or images.

An independent parser read the bounded metadata region before `data_offset`. It then selected at most 24 members per archive: extreme/spread indices and first occurrences of selected distinct table values. This is purposeful sampling, neither random selection nor complete member classification.

There were 413 prefix checks. After four-byte magic identification, only recognized binary categories were extended to at most 32 bytes:

| Prefix category | Samples |
| --- | ---: |
| CZ0 | 25 |
| CZ1 | 110 |
| CZ3 | 24 |
| CZ4 | 80 |
| Ogg | 119 |
| Other, stopped after four bytes | 55 |

No PNG, JPEG or RIFF occurred in this sample. The first run read 1,925,724 metadata bytes and 11,676 member-prefix bytes. A separate field comparison reread the same 239 recognized CZ prefixes, 32 bytes each; it did not extend any member's scope. I/O counters describe each execution, not unique bytes or the sum of repeats.

The later separately authorized Ogg probe below also includes bounded tails of 24 members. The 32-byte limit applies to the prefix census/CZ comparison, not that audio stage.

No game programs, decoders, transforms or key search were run. Font bodies were excluded. Sources were opened read-only; size, modification time and file identity were unchanged after each run. No archive/resource copies were persisted.

## Confirmed numeric structure

The starting point was a commented experimental description of n records in morkt's `ArcPAK.cs`, commit `b09ee4570ccb1daf6ac56710ee8934dc0b8baeb0`, per-file MIT, morkt 2018. It does not assign semantic meanings to descriptor fields; its active reader uses a different heuristic. No implementation was copied.

The independent model takes the full byte `n` at offset 32, flags at 33, n six-byte records, four-byte alignment and a separate LE32 before the directory. Directory start is `align4(34 + 6*n) + 4`.

| n | Archives | Directory start |
| ---: | ---: | ---: |
| 1 | 5 | 44 |
| 2 | 7 | 52 |
| 3 | 4 | 56 |
| 4 | 2 | 64 |

Flags are 0x06 in 15 files and 0x07 in three. Interpreting the second descriptor byte as width and its LE32 as offset gives `offset + count*width` before data in 39/39 tables. Aligning the last table end to block size equals `data_offset` in 18/18 archives. All 56,233 member spans fit their sources; nonempty spans do not overlap and the first begins at `data_offset`. Names are nonempty and unique within each archive.

These relationships establish the inspected layout, not every type's function, bit 0x04 or dependencies on changed members.

## Extra-table distributions

Values below are unsigned little-endian. Different table types can describe the same members; do not sum their rows as distinct files.

| Type / width in bytes | Tables | Rows | Zero rows | Constant tables | Value range |
| --- | ---: | ---: | ---: | ---: | --- |
| 0 / 4 | 1 | 851 | 851 | 1 | 0 |
| 1 / 2 | 10 | 54,700 | 4,098 | 2 | 0–65,528 |
| 2 / 1 | 1 | 851 | 851 | 1 | 0 |
| 3 / 1 | 6 | 4,168 | 3,759 | 2 | Only 0, 2, 3 |
| 4 / 2 | 3 | 44,750 | 891 | 2 | 0–20,947 |
| 11 / 8 | 18 | 56,233 | 1 | 0 | Digests/statistics; separately investigated hashes |

No nonconstant table is monotonic in either direction. Two 4/2 tables are entirely zero, with 856 and 35 rows. The third has 43,859 nonzero values, range 136–20,947 and 7,027 distinct values. Type 1/2 includes all-zero and two-value tables, which does not establish purpose. Zero is not proof a field may be omitted or should remain zero after payload changes.

Each non-11/8 row was compared with its index, native ID, block/byte offset, stored length and name position/length. No whole table matched any tested field. Isolated equalities or values occurring somewhere in another table remain weak correlations.

Type 3/1 is not simply the CZ magic number: the same prefix category has differing values.

| Prefix magic | Value 0 | Value 2 | Value 3 |
| --- | ---: | ---: | ---: |
| CZ0 | 1 | 0 | 0 |
| CZ1 | 56 | 0 | 6 |
| CZ3 | 21 | 1 | 2 |
| CZ4 | 55 | 0 | 1 |

This general census did not identify the semantics of 0/4, 1/2, 2/1, 3/1 or 4/2. ID, audio, time, protection and image hypotheses were not promoted to facts. The separate audio comparison below later establishes a bounded numerical relation for one 4/2 table, not all types.

Type 11/8 was studied independently: two archives with six and 427 members gave 6/6 and 427/427 matches to LE64 XXH64 of each raw member, seed 0. That specific comparison alone does not qualify the other 16. See [the separate hash study](SUMMER_POCKETS_DEEP_SOURCE_FACTS.md) for algorithm sources and later scope.

## What CZ sources actually name

Morkt's `ImageCZ.cs`, same commit, has per-file MIT, copyright 2019. It models LE32 header length at 4, LE16 width/height at 8/10 and BPP at 12. It does not explain 24..31 and registers CZ0/CZ1/CZ3, not CZ4. It cannot independently qualify these extensions.

G2 `common.rs` at `69a238702a83690a4da53fb8611206b496fdd150` supplies more field names. `dynamic.rs` reads a 15-byte common header and immediately reads extensions for lengths above 15, except CZ2. That order yields:

| Offset | Type | G2 source name | Condition |
| ---: | --- | --- | --- |
| 24 | LEu16 | bounds_width | Extension |
| 26 | LEu16 | bounds_height | Extension |
| 28 | LEu16 | Local offset_width, field unknown_width | Length above 28 |
| 30 | LEu16 | Local offset_height, field unknown_height | Length above 28 |

These are **parser-author names**, not independent evidence of runtime behavior. They are LEu16 pairs, not two source-defined LE32 values. That `cz/Cargo.toml` declares GPL-3.0-or-later; facts only were used, with no code/dependency adoption. The earlier gate records the wider provenance chain.

Sixteen selected CZ0/CZ1 prefixes had LE16 value 248 at offset 12. G2 uncertainly clamps values above 32 to 8; that heuristic was not adopted. Recognized magic alone does not qualify depth, the whole header or a decoder.

## Optional 12-byte records: exact matches and limits

Three archives with flags 0x07 contain 8,694 records of 12 bytes. Viewed as three LE32 values, the last is zero in 8,694/8,694. The first eight bytes were also recorded as four LEu16 values without importing names from another format.

In 72 selected recognized CZ prefixes, the first four optional bytes match member bytes 24..27 in 72/72; the next four match 28..31 in 45/72. Header length at offset 4 explains the second boundary:

| Magic | Header length field | Optional12 samples | Match 24..27 | Match 28..31 | 28..31 within declared header |
| --- | ---: | ---: | ---: | ---: | --- |
| CZ0 | 64 | 1 | 1/1 | 1/1 | Yes |
| CZ3 | 36 | 7 | 7/7 | 7/7 | Yes |
| CZ3 | 28 | 16 | 16/16 | 0/16 | No |
| CZ4 | 36 | 37 | 37/37 | 37/37 | Yes |
| CZ4 | 28 | 11 | 11/11 | 0/11 | No |

Thus the second comparison is **45/45 inside the declared header and 0/27 outside**. Bytes 24..27 are inside all 72 headers. This strongly supports value copying for the selected records, consistent with G2 field-pair positions. It proves neither engine semantics nor the rule for the other 8,622 records.

The first optional LE32 matches base width/height at 8..11 in only 32/72 samples. Do not equate optional12 with base dimensions. No rule for creating the absent second pair in length-28 headers was proved.

Across 239 CZ prefixes, header lengths are 28 × 146, 36 × 68 and 64 × 25. A 32-byte prefix is not always a 32-byte header: 146 samples include four bytes beyond the declared header end. They were not interpreted as pixels or compression structures.

## Seven-byte gap before names

One archive, `archive_ref=11`, has seven bytes between directory end and name base. Header field 0x10 points to this gap. It contains six printable ASCII bytes and one final NUL; SHA-256 is `7f3ef1357e012b405c5a78a3f39fdccd608c50cff303fd6eb23f350d4b87bd1a`.

The content was not retained. It matched neither a complete member name, a name prefix nor a first path component. A directory-label interpretation is a hypothesis supported by the pointer/terminator; runtime purpose is unknown. The gap cannot be discarded as padding.

## Separate 4/2 versus Ogg/Vorbis metadata probe

After separate scope authorization, an audio-time hypothesis was tested in `archive_ref=17`, using framing facts only from RFC 3533 section 6 and Xiph Vorbis I sections 4.2.2/A.2. Ogg defines page size, lacing, serial, EOS flag, granule position and page CRC. Vorbis mapping establishes identification in the initial 58-byte page and granule position in PCM samples per channel. No implementation was copied.

Twenty-four 4/2 value quantiles, including minimum/maximum, were selected. Each read included the initial 58-byte page and at most 65,536 tail bytes. Tails also contain encoded audio: bytes were read to check page bounds and CRC, without audio-packet interpretation, decoding, playback or content persistence. This run read 1,176,900 member bytes and 1,360,000 outer metadata bytes.

| Check or relationship | Result |
| --- | --- |
| Valid first Vorbis identification page and CRC | 24/24 |
| Channels / sample rate | 1 / 48,000 Hz in 24/24 |
| Complete final EOS page, valid CRC, serial matches BOS | 24/24 |
| EOS ends exactly at member boundary | 24/24 |
| 4/2 = `floor(EOS_granule * 1000 / sample_rate)` | 24/24 |
| 4/2 = ceiling of that value | 0/24 |
| 4/2 = nearest millisecond, half up | 14/24 |
| 4/2 = centiseconds with any of those three roundings | 0/24 |

This strongly suggests an integer-millisecond final audio-position field. It does not yet prove total playback duration: initial PCM offset, stream middle, complete page continuity, setup and all 43,859 members were not checked. Matching endpoint serials do not replace those checks. Runtime use and how to update the field for arbitrary replacement audio remain unknown.

All 43,859 type-1/2 values in that archive lie in 664–32,677, with bit 15 unset. Signed16 interpretation therefore changes nothing there, but its purpose remains unknown. Across the full 54,700 type-1/2 rows, bit 15 is set in 88: 48 would be signed16 −977, 39 would be −3483 and one −8. This is an alternative numeric description, not proof the engine uses signed values.

Four independent synthetic framing tests cover identification, bounds/truncation, mutated CRC, serial, missing EOS and trailing bytes. They are not Vorbis decoder tests or validation of complete streams. Private script/report: `probe-ogg-duration.py`, `ogg-duration-probe.json`. Source stats were unchanged; zero rejections, decodes, font reads or public-codec changes.

## Consequences for writing

This study does not qualify a general changed-output writer. Keeping unknown metadata does not guarantee correctness after a dependent member changes. Separately confirmed 11/8 support requires explicit limits, fixtures and local proof; it does not qualify optional12, other types, CZ, fonts or runtime by analogy.

Private machine reports/scripts remain in `.artifacts/game-plugin-rewrite-summer-deep-20261022/`: `metadata-table-analysis.json`, `table-findings-summary.json`, `cz-source-field-comparison.json`, `ogg-duration-probe.json`. This document changes no public codec, manifest, profile or shared status.

## Pinned source links

These links preserve the original source-review references; the recorded review date is not renewed by this translation.

- [Source 1: ArcPAK.cs](https://github.com/morkt/GARbro/blob/b09ee4570ccb1daf6ac56710ee8934dc0b8baeb0/ArcFormats/Key/ArcPAK.cs)
- [Source 2: ImageCZ.cs](https://github.com/morkt/GARbro/blob/b09ee4570ccb1daf6ac56710ee8934dc0b8baeb0/ArcFormats/Key/ImageCZ.cs)
- [Source 3: common.rs](https://github.com/G2-Games/lbee-utils/blob/69a238702a83690a4da53fb8611206b496fdd150/cz/src/common.rs)
- [Source 4: dynamic.rs](https://github.com/G2-Games/lbee-utils/blob/69a238702a83690a4da53fb8611206b496fdd150/cz/src/dynamic.rs)
- [Source 5: Cargo.toml](https://github.com/G2-Games/lbee-utils/blob/69a238702a83690a4da53fb8611206b496fdd150/cz/Cargo.toml)
- [Source 6: rfc3533](https://www.rfc-editor.org/rfc/rfc3533)
- [Source 7: Vorbis_I_spec.html](https://xiph.org/vorbis/doc/Vorbis_I_spec.html)

