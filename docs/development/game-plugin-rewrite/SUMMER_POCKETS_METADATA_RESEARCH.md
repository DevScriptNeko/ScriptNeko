# Summer Pockets: metadata-table functions

> **Dated research checkpoint — reviewed 27 October 2026.** The investigations, plans, edition fingerprints and test totals below apply to their stated original checkpoint. A format fact or proposed gate is not a current full-game support or runtime acceptance claim. Current implemented scope is defined by the installed plugin code, versioned manifests and corresponding tests. No historical result was rerun by this documentation review.

Later LUCA 1.2.0 adds CZ/limited SCRIPT and complete decoding of 10,847 images with two profiles: [current checkpoint](SUMMER_POCKETS_CURRENT_STATUS.md). This retains earlier 1.1.0 research, not whole-game export qualification. Started 22 October 2026 after the owner requested investigation of unresolved tables.

## Research plan and boundaries

Read bounded 1.4.2.1 metadata and verify counts/offsets/names/source identity before/after. Compare type 11/width 8 against documented name/raw-content hashes, endian, order, multisets/across archives. For other tables compare dimensions, lengths, types, IDs, offsets/proven binary headers; separate hypotheses from facts, including optional 12 bytes per record and the PARTS gap. Review primary author history/file licenses without adapting code/old plugins. Only proven dependencies admit explicit new variants and original generated tests covering no-op/edit/preservation/checksums/bounds/forged snapshots/source/replacement mutation/cancel/aliases. Local proof precedes host/profile acceptance.

Sources are read-only. Streaming raw hashes/bounded binary headers are allowed; no game execution, protection decryption, key recovery, DRM bypass/decompilation. Unknown transforms are not automatically protection. Font bodies remain excluded. Reports contain counts, classes, digests/comparisons, never dialogue/images/raw payloads or uploads. Negative hash tests identify neither an algorithm nor field purpose.

## Proven checksum and implementation

Type 11/width 8 is **XXH64 (seed 0) of exact raw member bytes, LE64 in directory order**. First complete PARAM 6/6 and SCRIPT 427/427 comparisons matched records, multisets/full-series SHA. Name hashes, MD5/SHA/BLAKE/CRC64/FNV/Murmur did not explain them. No secret seeds/keys were sought. Independent XXH64 passed official numeric vectors/review. Full streaming scan later matched 56,232/56,232 nonempty members in all 18 non-font archives, 8,298,065,950 bytes. The sole empty placeholder is offset 0/length 0/checksum 0, distinct from XXH64(empty), and handled separately. Reads ≤64 KiB; metadata/source identity checks passed, no font bodies read. [Deep sources](SUMMER_POCKETS_DEEP_SOURCE_FACTS.md).

Explicit vn_luca:pak configuration:

```json
{"variant":"luca-pak-xxh64-v1","name_encoding":"utf-8"}
```

The admitted layout has one 11/8 descriptor, flags 6, zero subdir/reserved, catalog 44, contiguous UTF-8 names and checksum table up to aligned data. Other descriptors/optional 12 bytes are rejected; their independence from changed data is unproven. Plugin defaults off; no unqualified profile was added at 1.1.0.

Inspect reads no payload. Read verifies member checksum. Rebuild checks entire source before output and the actual copied bytes again. Edits append aligned data and change only offset/length/checksum slot; other metadata/old payloads survive. Tests cover corrupt checksums, other descriptors/flags, overlaps, forged snapshots, aliases/source/replacement mutation, cancel/short reads. Streaming XXH64 retains at most 31 input bytes and introduces no dependency.

PARAM/SCRIPT native tests: exact no-op, two synthetic raw replacements in each, reread all 433 members/checksums, unchanged other metadata/original payload, identical source SHA/stat; outputs in RAM. Separate 2048-block PAK with 41 members passed exact no-op, aligned 68-byte edit/reread and empty 0/0/0 sentinel preservation. Three writes cover 474 members. These were synthetic bytes, not translated scripts or game-runtime proof. A legal container sentinel does not prove deleting an arbitrary script is semantically safe.

## Other tables

Across 18 archives, 39 tables were inventoried: 11/8 × 18, 1/2 × 10, 3/1 × 6, 4/2 × 3, 0/4 × 1 and 2/1 × 1. Optional 12-byte records (8,694 in total) always ended in zero LE32. In 72 CZ samples, the first LE32 copied header bytes 24..27. The second copied bytes 28..31 in 45/45 cases where the declared header included them; 27 headers ended at 28, so interpreting position 28 as part of the header there was wrong. This is sample dependency evidence, not qualification of all 8,694 records.

The PARTS gap contains six printable ASCII bytes/NUL and is header-referenced, not padding to zero. Types 0/4 and 2/1 are zero here; 3/1 values 0/2/3 do not simply identify CZ type. Types 1/2 and 4/2 need independent evidence.

A 24-sample Ogg/Vorbis 4/2 probe matched `floor(final_granule_position×1000/sample_rate)` in 24/24. It checked identification/EOS/CRC/serial without audio decode, not all 43,859 records/page continuity/audible duration or audio editing. Positive 1/2 values below 32,768 do not establish signed-16 semantics. [Table analysis](SUMMER_POCKETS_TABLE_ANALYSIS.md).

## Verification

46 LUCA cases (18 new layout cases, six hasher cases, 22 clear-PAK regressions) passed. The wider set had 404 new component + 79 host checks = 483 passes; Ruff, 32 manifests, ten profiles and static LUCA 1.1.0 package inspection passed. No new game profile at this stage; no original assets/code fixtures or publication. SCRIPT/CZ/other metadata remained separate gates, subsequently advanced as documented above.
