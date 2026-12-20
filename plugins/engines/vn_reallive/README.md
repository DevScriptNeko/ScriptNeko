# RealLive: opaque SEEN and explicit G00 image subsets

> Documentation review: 27 October 2026. The manifest and versioned local
> codec/profile definitions describe the installed contract. SDK versions
> named below are package minimums or the historical qualification baseline.
> Earlier local-file counts, timings and test results retain their original
> recorded scope; this review did not rerun games or native asset checks.
> File compatibility does not establish runtime behavior or redistribution rights.

Package **1.2.0**, public SDK 2.20, disabled by default.
Version 1.2.0 adds the explicit `g00-type2-sparse-strict-v1` variant for
empty regions without signed aliases or a trailing group flag. The original
`vn_reallive:g00` 1.0.1 retains the original two native variants and adds
canonical snapshot validation plus immutable input/request capture around
cancellation callbacks. Its decoding and compression grammar is unchanged.
Historical 1.0.0 packages are not overwritten. A separate
`vn_reallive:g00-extended` 1.0.0 adds qualified indexed type1 and multiple-region
type2 variants; use only the explicit configurations listed in
[G00_EXTENDED_FORMAT_FACTS](G00_EXTENDED_FORMAT_FACTS.md).
Palette edits must use existing palette colors. Region views retain their
native origins, order, coverage and opaque metadata; painting outside stored
rectangles, clipping or conflicting targets for shared storage is refused.
These image codecs do not imply support for a game's scripts or runtime.
Profiles exceeding 4096 physical sources require host SDK 2.21 separately.

Own implementation of a fixed 10,000-slot, 8-byte little-endian offset/size
directory. There is no magic; the explicit `seen-fixed-table-opaque-v1` variant
is mandatory. Empty slots, stable scenario numbers, original offsets, gaps and
trailing bytes are retained. Changed opaque records append; only their two
directory fields change. No-op is byte-identical. Overlaps, truncated or
oversize entries, changed snapshots and unknown keys are refused.

Facts were reviewed before implementation from Peter Jolly's
[libreallive archive.cc](https://github.com/eglaysher/rlvm/blob/e38cda7783dc67539ce27901596ed93a2bb5c826/src/libreallive/archive.cc)
(`ReadTOC`) and archive.h, pinned 2026-10-22. Those files have MIT notices;
the overall RLVM interpreter has separate GPL terms. No source implementation,
game-specific masks, registries, fixtures or payloads were incorporated.

The outer table has no payload decoding or licensing function. This codec
copies opaque records and does **not** interpret or reverse the scenario
compression/XOR layers. Their function and applicability to this CLANNAD
release remain unestablished. It does not touch activation, license checks,
EXEs, Gameexe.ini, GAN or loose override loading. No complete game profile or
scenario editing is claimed.

`vn_reallive:g00` supports two explicit variants: `g00-type0-v1` (opaque
BGR24) and `g00-type2-single-region-v1` (one native region, nonoverlapping
BGRA32 rectangles). It retains geometry, origin coordinates, native rectangle
headers, gaps and other metadata bytes. A changed same-size canvas patches
only native pixels, uses valid literal-only LZ compression and updates the
stored length. Empty replacements and equal pixels preserve the exact original
bytes. Type0 refuses transparency. Type2 retains alpha and refuses painting
outside native rectangles, overlapping rectangles or coordinate clipping.
This original codec refuses palette type1, multi-region type2, GAN/PDT and
unknown variants; the separate extended codec does not broaden its contract.
The public `vn_reallive:single-file` transport supports loose image members.

G00 format facts were reviewed before independent implementation from
[xclannad file.cc](https://github.com/eglaysher/rlvm/blob/e38cda7783dc67539ce27901596ed93a2bb5c826/vendor/xclannad/file.cc),
file.h and RLVM's COPYING.TXT at the same pin. These files attribute Kazunori
Ueno (JAGARL), 2000, 2007-, and carry **GPL-2.0-or-later** notices; RLVM in
aggregate is GPL-3.0-or-later. The original author site was unavailable during
review. No upstream implementation or fixtures were copied. G00's reviewed
image path is ordinary literal/backreference compression with no key or XOR;
the separate scenario transforms remain excluded. Literal-only output can be
larger than the original; compressed and expanded sizes are capped at 128 MiB,
canvas edges at 8192 and pixels at 16,000,000. Synthetic tests include LZ overlap,
alpha, malformed bounds, snapshots, no-op, changed round trips and cancellation.

Type0's length field denotes a **four-byte-per-pixel allocation**, while its
compressed stream expands to three BGR bytes per pixel. This was clarified
before local acceptance using Haeleth's
[rldev g00.ml](https://github.com/eglaysher/rldev/blob/074c8b1aa81f3fe7ce71a36be3408082f3d4fc20/src/vaconv/g00.ml)
(2006, per-file GPL-2.0-or-later), which also identifies the type2 block type
and rectangle count. Both are checked. These source facts were used separately
from their implementations; no GPL source was incorporated.

Code and synthetic tests: own MIT implementation (LICENSE). Game resources
and upstream code have separate rights. See the host legal/source review.
