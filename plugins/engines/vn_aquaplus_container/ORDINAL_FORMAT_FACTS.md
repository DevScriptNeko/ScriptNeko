# Steam Filename/Pack: ordinal transport variant

> Documentation review: 27 October 2026. This is a dated format-facts and
> qualification record. Earlier source pins, observations and test results
> retain their original dates and limits; this prose review neither repeats
> native-game checks nor grants rights over referenced code or assets.

The following plan and proof were recorded on 23 October 2026. Package 1.2.0 now registers this separate variant beside unchanged `sdat` 1.0.0; existing profile bindings are not retargeted. It was originally planned as separate `plugins/engines/vn_aquaplus_container/archive_ordinal.py`. Existing `archive.py`, `sdat` 1.0.0, manifest/registration/profiles remained unchanged during this scope; native proof followed independent review. [Source facts](../../../docs/development/game-plugin-rewrite/SIGLUS_AQUAPLUS_SOURCE_FACTS.md).

## Contract

ArcSDAT.cs pinned source carries MIT, copyright morkt 2026, commit scientificworld. No implementation is transferred. Existing independent bounded-stream/length/write/alias helpers are admitted, not private host APIs.

`vn_aquaplus_container:sdat-ordinal` 1.0.0 requires exactly `{"variant":"steam-filename-pack-ordinal-v1"}`. No new transformation/key/protection layer exists: clear raw spans retain their original representation. Only record identity changes, not TEX/BIN interpretation.

Validate each native portable name before virtualizing. One explicit leading backslash is this format's logical root; other backslashes become POSIX separators. NFC affects only the SDK display name. Reject traversal, device names, colons/UNC, absolute/empty/extreme components, controls, invalid UTF-8 and limits. A virtual prefix cannot hide an unsafe original name.

Virtual name: `records/000000/<portable-native-name>`; key: `member-000000`. Ordinal is physical record index, not filename. Duplicate/case/NFC-colliding names remain separate records. Preserve native name bytes/order/index/padding/unknown fields/untouched payloads/trailer. Do not deduplicate, overwrite by name or claim game lookup semantics.

No-op/equal replacements are exact. Edited ordinals update only offset/length and append new owned bytes, retaining old data/unknown dependencies. No inner relocation. Inspect/rebuild require a fresh matching canonical snapshot and strict public/private field types. Cancellation callbacks cannot replace captured configuration/index/replacement mapping.

## Test plan and reviewed prototype

Generated cases cover duplicates/case/NFC, zero/gaps/padding/trailer/unsorted safe spans, portable/virtual path limits, UTF-8/NUL/string bounds, each ordinal and empty/growing/multiple edits, reread, invalid counts/overlap/aliases/truncation, forged snapshots, bool-as-int, lookup cache, callback mutation, stream aliases/errors and cancellation. Bounds: 64 KiB reads, 100,000 records, 32 MiB metadata, 256 MiB per member, 16 GiB per archive, uint32 offsets. Existing SDAT rules remain strict except native-name collision identity.

OrdinalSteamSDATCodec initially passed 37 new synthetic and 16 existing cases plus Ruff. Review added explicit cursor anchoring after cancellation observers that could seek source/replacement/output. Verify output length/position and exact EOF; external extent changes conflict. Mapping.items pairs are copied into owned tuples, preventing mutable-list retargeting. Header, full-metadata and source-length stability is rechecked during inspect and before first nonempty write. Replacement length is rechecked even for equal/no-op candidates; appended data uses two SHA passes.

Final review removed early `write(empty)` from output validation. Capture index/key-stream pairs before output tell/seek/write callbacks. Output extent must be empty; operation owns cursor 0, so observer seeks cannot add holes/prefixes. tell/seek exceptions become controlled `GameAssetError`.

## Native proof after review

Frozen module SHA `93f8b0108993bed474618a150ce1aa9d9a1de32852494d9e558b21b62b1ee7bc` completed in 4.8 seconds; private `ordinal-sdat/native-proof.json`.

All 18 top-level SDAT indexes across both builds admitted 55,996 records (29,476/26,520). Seventeen previously accepted archives matched old metadata bytes/keys/offsets/lengths/normalized native names. Reads remained metadata-bounded; source stats unchanged.

Previously rejected Exi_UT2 in 1149551/6086398 had 304 records (303 TEX, one EXI), one colliding-name group; every original name was portable and ordinals retained both. The whole 26,780,480-byte archive passed empty no-op and equal replacement of three non-font spans, hash `f4b723c397e73206f4783596a47d27b34673a8d4ed3e76dacc319a1028b073e6`. A synthetic 41-byte payload appended only in RAM changed at most eight offset/length bytes for one ordinal; all other bytes/names/order remained exact and reread recovered that payload.

The driver hashed/copied the whole archive as opaque, including unparsed font bytes; it was not zero opaque-payload reads. No pixels/text/models/fonts decoded, no assets written to disk, no game/external tools run. Source hashes/stats/module pins unchanged; manifest/profile edits remained outside this scope. Transport success does not qualify compact TEX, all dialogue/images or game runtime.

## Pinned source links

These links preserve the original source-review references; the recorded review date is not renewed by this translation.

- [Source 1: ArcSDAT.cs](https://github.com/scientificworld/GARbro-Mod/blob/d2882f03b8ffa0094e5a289e2a3a27425dbac647/ArcFormats/Leaf/ArcSDAT.cs)

