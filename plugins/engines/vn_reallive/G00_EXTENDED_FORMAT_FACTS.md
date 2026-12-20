# G00 type1 and separate type2 regions: source gate and independent contract

> Documentation review: 27 October 2026. This is a dated format-facts and
> qualification record. Earlier source pins, observations and test results
> retain their original dates and limits; this prose review neither repeats
> native-game checks nor grants rights over referenced code or assets.

Reviewed 2026-10-22, before the new decoder/writer. This is a format-facts
review, not adoption of an upstream implementation or permission to redistribute
game resources. No executable, scenario transform, key, font or game image is
included. The existing `vn_reallive:g00` type0 and single-region type2 format
contracts retain their variants. A later snapshot/callback capture bug fix uses
codec version `1.0.1`; it does not change the decoder or LZ methods.

## Primary provenance and licenses

| Exact source | Verified attribution / license | Facts used |
| --- | --- | --- |
| [Haeleth rldev `src/vaconv/g00.ml`](https://github.com/eglaysher/rldev/blob/074c8b1aa81f3fe7ce71a36be3408082f3d4fc20/src/vaconv/g00.ml), pin `074c8b1aa81f3fe7ce71a36be3408082f3d4fc20` | Own file notice: Haeleth 2006, GPL-2.0-or-later. [COPYING](https://github.com/eglaysher/rldev/blob/074c8b1aa81f3fe7ce71a36be3408082f3d4fc20/COPYING) distinguishes the main GPL package from separate LGPL libraries. | `decode_format_1` / `encode_format_1`: palette cardinality and expanded size. `decode_format_2` / `encode_format_2`: ordered region/block/part layout and coordinates. |
| [RLVM attributed xclannad `vendor/xclannad/file.cc`](https://github.com/eglaysher/rlvm/blob/e38cda7783dc67539ce27901596ed93a2bb5c826/vendor/xclannad/file.cc) and [`file.h`](https://github.com/eglaysher/rlvm/blob/e38cda7783dc67539ce27901596ed93a2bb5c826/vendor/xclannad/file.h), pin `e38cda7783dc67539ce27901596ed93a2bb5c826` | Per-file JAGARL / Kazunori Ueno 2000, 2007-, GPL-2.0-or-later; [COPYING.TXT](https://github.com/eglaysher/rlvm/blob/e38cda7783dc67539ce27901596ed93a2bb5c826/COPYING.TXT) separately records this provenance and RLVM's GPL-3.0-or-later aggregate. | `G00CONV`, `Read_Type1/2`, `Extract_DataType_SCN2k`: directory, byte LZ dialect, palette lookup and part placement. Its clamping/tolerant reads are not our acceptance policy. |
| [morkt GARbro `ArcFormats/RealLive/ImageG00.cs`](https://github.com/morkt/GARbro/blob/b09ee4570ccb1daf6ac56710ee8934dc0b8baeb0/ArcFormats/RealLive/ImageG00.cs), pin `b09ee4570ccb1daf6ac56710ee8934dc0b8baeb0` | Own per-file MIT, morkt 2016; [root MIT](https://github.com/morkt/GARbro/blob/b09ee4570ccb1daf6ac56710ee8934dc0b8baeb0/LICENSE) also checked. | `UnpackV1` explicitly assigns source bytes 3/2/1/0 to A/R/G/B; `UnpackV2` declares BGRA32. This resolves rldev's informal RGBA channel labels. Its single-block rendering is not a multi-region writer specification. |
| [rldev `src/vaconv/g00-bt.cpp`](https://github.com/eglaysher/rldev/blob/074c8b1aa81f3fe7ce71a36be3408082f3d4fc20/src/vaconv/g00-bt.cpp) and [`src/common/lzcomp.h`](https://github.com/eglaysher/rldev/blob/074c8b1aa81f3fe7ce71a36be3408082f3d4fc20/src/common/lzcomp.h), same rldev pin | `g00-bt.cpp`: per-file GPL-2.0-or-later Haeleth2006. `lzcomp.h`: its own two-clause BSD-style notice, JAGARL2001-, Haeleth changelog, and an explicit notice of algorithmic inspiration from zlib1.1.3. The broader rldev COPYING does not replace this per-file notice. | `va_decompress_g00_1` terminates at output size. Normal `va_compress_g00_1` uses `RLDataContainer` and `Flush`. `TmpData.Reset`, automatic append after eight tokens and unconditional `Compress.Flush` establish the optional empty control byte described below. No compressor implementation or lookup table is adopted. |

No functions, tables, fixtures, foreign codecs or GPL code are copied, ported
or linked. The new design uses the public SDK and the already independently
written local G00 byte-LZ helper. Its synthetic fixture generator is original.

## Established binary facts

All integers below are little-endian. Width/height are two 16-bit fields after
the one-byte type. A stored-size field includes its own 8-byte size pair.
Type1 and type2 use byte literals and byte backreferences: flag bits run low
to high; a set bit is one literal byte, otherwise a LE16 token has distance
`token >> 4` and length `(token & 15) + 2`. This is ordinary image compression;
the reviewed paths have no key, XOR, activation or license-check operation.

| Layout | Fields / relation |
| --- | --- |
| Type1 native prefix | type `1`, width, height, stored size at 5, expanded size at 9, compressed bytes at 13 |
| Type1 expanded bytes | LE16 palette count, that many 4-byte **BGRA** entries, exactly `width*height` 8-bit indexes |
| Type1 strict size | `expanded = 2 + 4*palette_count + width*height`, palette count `1..256`, every index below count |
| Type2 native prefix | type `2`, width, height, LE32 region count at 5; count ordered 24-byte records at 9 |
| Region record | six signed LE32: `x1,y1,x2,y2,origin_x,origin_y`; bounds use inclusive far edges |
| Type2 size pair | starts at `9 + 24*region_count`; remaining native bytes equal stored size |
| Type2 expanded index | LE32 block count, then ordered `(LE32 offset, signed LE32 length)` records; count equals region count |
| Positive block | 116-byte block header; first two LE16 fields are block type `1` and part count |
| Part record | 92-byte header, then `part_width*part_height` BGRA pixels; local x/y at 0/2, metadata at 4, width/height at 6/8 |
| Placement | source part local x/y plus the matching region's x1/y1; origin fields are separate metadata, not an additional pixel shift |

The block's remaining fields and the part's remaining bytes are preserved
without assigning runtime semantics. Parts retain their exact source order.
Unindexed expanded gaps and trailing bytes are also preserved. Sources disagree
in their handling of duplicate or negative lengths, clamping, empty regions
and flattened overlaps. Those behaviors do not justify guesses by a writer.

## New narrow implementation policy

The separate implemented and registered ID is `vn_reallive:g00-extended` version `1.0.0`. The initial proposal and later qualification are retained below.
Configuration has exactly one string field, `variant`:

- `g00-type1-indexed-v1`: same canvas, exact existing palette colors, no
  quantization or palette replacement. Unchanged pixel indexes retain their
  original aliases; a changed pixel can select an exact existing RGBA entry.
- `g00-type1-indexed-flush-v1`: the same indexed contract, with only the exact
  optional empty-control-byte framing established below. The pinned rldev
  `g00.ml` line 85 binds `compress_1` to `va_compress_g00_1`; `encode_format_1`
  calls it at line 147. The normal branch in `g00-bt.cpp` lines 232–250 uses
  the same `RLDataContainer` and unconditional `Flush`. This applies the known
  eight-token rule to indexed type1 without changing its strict original variant,
  physical BGRA palette, index preservation or color representability policy.
- `g00-type2-regions-v1`: independent ordered native regions. Each nonempty
  region gets a local view cropped to its parts' bounding box, optionally split
  into stable 2048-pixel tiles. Native coordinates, origins, regions, block
  indexes, part headers, gaps and ordering remain in the canonical snapshot.
  Regions are never composited together. Inter-region spatial overlap alone
  is therefore not an ambiguity or a reason to merge pixel storage.
- `g00-type2-regions-flush-v1`: the same region contract with the independently
  verified rldev empty-control-byte framing. It accepts either the exact stream
  or exactly one unused zero byte after a complete eight-token group, with
  exact declared output and no final-token overrun. Other tails are refused.
- `g00-type2-linked-regions-v1`: additionally accepts only negative block lengths
  whose offset and absolute length exactly match an earlier **positive** block
  and whose complete six-field outer descriptor is identical. This follows
  rldev's explicit duplicate-region writer (`encode_format_2`, duplicate labeling
  at lines 332–340 and signed index output at 395–400). The shared storage gets
  separate stable region IDs. Every alias view, including unselected baseline
  views, must request identical target pixels; conflicting requests are refused.
  A consistent edit patches the positive physical block once and preserves all
  signed directory entries. No different-coordinate aliases, zero lengths,
  forward references, arbitrary physical overlap or runtime composition is inferred.
- `g00-type2-sparse-regions-v1`: separately permits a zero-length index entry
  only when its offset lies from the expanded index end through the expanded
  body end, inclusive. The pinned rldev `decode_format_2` at lines 282–312 only
  reads a block when its signed length is positive; a zero-length entry has no
  pixel storage. Such entries retain their exact offset, zero length, six-field
  outer descriptor and ordinal, with no invented SDK frame or blank layer.
  At least one actual nonempty positive storage view is required. The established
  linked-region and flush rules remain strict. Offset0, offsets in the index or
  beyond the body, arbitrary negative references and overlapping positive blocks
  are refused. This is a storage-preservation contract, not a claim about runtime
  composition or how an empty logical region is displayed.

Initial strict refusals: wrong types/configuration, unknown block types,
negative/alias block lengths outside the exact linked variant, overlapping positive physical block spans, overlapping
parts inside one region, malformed counts, clipping outside the declared
canvas, painting view holes without native storage, and exceeded budgets.
Empty regions have no editable pixel storage; the implementation must either
retain them without inventing pixels or explicitly refuse them. It must not
silently omit unknown data or reinterpret origins as placement.

Only native pixel/index bytes change. A changed output recompresses the same
expanded body with our literal-only byte-LZ encoder and updates the stored
size; other native prefix bytes and all nonpixel expanded bytes remain exact.
Empty replacements and equal pixels return original bytes, including the
original compression. Canonical reparse binds raw bytes, complete private
metadata and every frame/state; forged caller snapshots are refused.

The first small native framing witness contained 400 tokens producing exactly
3728 bytes: 737 of 738 compressed bytes were consumed, leaving one zero byte.
This was not 4-byte alignment (consumed/stored mod4 were 1/2). The pinned normal
rldev writer explains it: its temporary group resets to one empty flag byte
after automatic eight-token output; final `Flush` still appends that group.
The separate flush variant emits our literal-only stream followed by this empty
flag only when its own literal token count is divisible by eight. With a partial
final group no extra flag is emitted. Thus compression may change on edits,
while the expanded body and its unknown bytes retain the established contract.
There is no arbitrary truncation, generic padding tolerance or change to the
old strict G00 helper. A nonzero tail, multiple tail bytes, tail after a partial
group, output overrun, invalid distance or truncated token is rejected.
The indexed flush variant follows the same rule; its palette and exact indexed
extent are checked after expansion and its private state binds the original tail.
Eight observed single-region type2 files also use this established framing.
Their explicit `g00-type2-regions-flush-v1` configuration uses region-local cropped
views, which can differ from the old single-region full-canvas view. They are
qualified by fresh public decode/no-op checks under that explicit configuration,
not by relabeling a failed old-codec observation.

Budgets must precede allocation and follow actual SDK limits: native/expanded
bytes at most 128 MiB, at most 4096 SDK frames, at most 16 million pixels per
frame and 128 million pixels across frames, PNG at most 32 MiB per frame and
256 MiB across frames. Additional conservative canvas/part/count limits are
explicit implementation choices. No resizing, layer flattening, unsupported
alias editing or game runtime guarantee follows from this gate.

The new codec's native canvas edges are bounded to 32767 (the nonnegative
signed 16-bit domain read by the pinned xclannad constructor), with at most 64 million
canvas pixels. This is distinct from the SDK's 8192-pixel per-frame edge. Cropped
region views retain native coordinates; any view exceeding an SDK edge or
16-million-pixel frame budget is split into 2048-pixel tiles. A synthetic
1×8193 indexed image and a region at native y=9999 verify this separation without
large allocations. Initial native headers included three heights 11291/18720;
no clamping or resizing is inferred from them.

Synthetic channel/alpha, palette aliases, separate region overlap, origins,
parts/holes, opaque metadata, LZ, no-op/change, snapshot forgery, bounds and
cancellation tests precede local qualification. Subsequent original image
decoding is RAM-only. Private reports retain counts, dimensions, categories,
hashes and booleans, not pixels, original prose or executable outputs.

One observed native source has a declared compressed extent ending at 6,218,022
bytes while the file has 18,618,032 bytes. Four bounded 64-byte probes at that
boundary, eight bytes either side and the file tail do not establish an appended
G00 or other reviewed framing. No primary source reviewed here establishes a
multi-stream interpretation. That source remains unqualified for image decode
and changed writes; a byte-preserving opaque passthrough is a separate operation.
The extra bytes are neither silently discarded nor characterized as protection
or corruption. Two other observed sources have respectively 14 and 2 zero-length
records, all with offsets inside the explicit sparse variant's bounds; these
observations motivate its qualification, not acceptance of arbitrary empty offsets.

Full native observations retain the exact loaded source and live-code witnesses
of their worker processes. The older codec's `1.0.0` observations are not relabeled
as a fresh all-source `1.0.1` export run. Binding the current patch additionally
requires unchanged decoder/LZ method witnesses, independent callback regressions
and separately recorded current native export samples. The private final report
distinguishes these evidence sets. The unqualified extent-mismatch image has a
separate public single-file byte-preservation proof to a bounded hash-only sink;
that qualifies opaque passthrough, without image decoding or an image-write claim.

## Local qualification summary

The final 2026-10-22 metadata proposal covers the following exact local builds:

| Local build | Physical sources | Qualified images | SDK views | Explicit opaque sources |
| --- | ---: | ---: | ---: | ---: |
| `623081/9521431` | 61 | 61 | 300 | 0 |
| `1680001/9931954` | 4160 | 4159 | 9893 | 1 |

The merged keyset has exactly 4221 unique sources. All 4220 qualified images
have public decode and byte-exact empty/equal export observations. The final
current-code series freshly checked all 648 extended candidates and the eight
explicitly retargeted single-region files: 655 images passed and the known
extent-mismatch source remained refused. The other 3565 accepted sources retain
their frozen older-code observations and the separately reviewed current-writer
binding described above. Eleven current representative native samples also passed
owned pixel changes and full pixel rechecks, with source SHA/stat unchanged.
The 24 extended synthetic tests and independent focused review passed.

All qualified sources fit the deterministic literal writer's output budgets.
That arithmetic is separate from a changed-write test for every source. Existing
palette colors, consistent linked-region targets, native holes and geometry still
constrain edits. These observations establish the explicit storage contracts,
not game runtime behavior, arbitrary recoloring of indexed images, scenario or
font support. The single opaque source has no qualified image view.

## Strict sparse regions, 16 December 2026

Independent local inspection of 639 type 2 streams found 113 directories with empty
records. All 639 streams end with their last token, with no trailing flag, and
none has signed aliases. Only structural observations are recorded here.

The explicit `g00-type2-sparse-strict-v1` configuration uses the type 2
byte stream and positive region rules. Zero-length slots retain their ordinal
and bounded offset without an editable plane. Negative lengths and trailing
flags are invalid. Literal output ends on the last token even when that token
fills a group of eight. This configuration is separate from the historical
sparse writer and does not change it. Runtime behavior is unverified.
