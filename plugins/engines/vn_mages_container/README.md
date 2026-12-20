# MAGES MPK2.0 — raw/zlib, PNG and DXT5

> Documentation review: 27 October 2026. The manifest and versioned local
> codec/profile definitions describe the installed contract. SDK versions
> named below are package minimums or the historical qualification baseline.
> Earlier local-file counts, timings and test results retain their original
> recorded scope; this review did not rerun games or native asset checks.
> File compatibility does not establish runtime behavior or redistribution rights.

Independent plugin `1.4.0`, API2 / SDK2.22.0, disabled by
default. The original `vn_mages_container:mpk` codec remains version `1.0.0`
and raw-only, with unchanged explicit configuration:

```json
{"variant": "mpk-2.0-raw-aligned2048-v1"}
```

This is a partial container, standard-PNG and explicitly restricted DXT5 capability. It registers no game profile, scenario
format, font or character table. It does not claim full support
for STEINS;GATE, CHAOS;CHILD or any other game. SC3/SCX/MSB interpretation,
character encodings, protection/filter variants, DRM, keys and executable
changes are outside this implementation. Standard compression marker 1 is
available only through the separate codec/configuration described below.

## Separate compression-1 source gate (2026-10-22)

The same impacto commit's [zlibstream.cpp](https://github.com/CommitteeOfZero/impacto/blob/914fae7cbb9583f8aa231569a03aab27d8c042f8/src/io/zlibstream.cpp)
and [zlibstream.h](https://github.com/CommitteeOfZero/impacto/blob/914fae7cbb9583f8aa231569a03aab27d8c042f8/src/io/zlibstream.h)
were traced before implementing any compressed-member reader. MPK marker 1
selects that helper, which directly uses ordinary `inflateInit`/`inflate`
from `<zlib.h>`. These files have no separate notices and are not exceptions
listed in THIRDPARTY.md; the project ISC applies. That index separately lists
external zlib and its notices. No upstream helper implementation is adopted.

This qualifies the narrow [RFC1950 zlib](https://www.rfc-editor.org/info/rfc1950/)
wrapper around [DEFLATE](https://www.rfc-editor.org/info/rfc1951/) for independent
implementation. Its integrity checksum is **Adler-32**, not gzip's CRC32.
No key, XOR or game-specific filter occurs on this selected-member path.
Only Python's host-supplied standard-library `zlib` will be used; no binary
dependency or copied zlib code is packaged. Exact boundaries, length, ratio and
trailing-data checks are independent restrictions, not copied upstream buffering.
This does not qualify any further inner format or other protection layer.

`vn_mages_container:mpk-zlib` version `1.0.0` requires this separate config:

```json
{"variant": "mpk-2.0-zlib-aligned2048-v1"}
```

It accepts raw marker 0 plus one complete RFC1950 zlib stream for marker 1.
Names and stable IDs use exactly the existing ASCII MPK2 structure. Metadata
inspection never reads payloads. The compressed reader validates the wrapper,
DEFLATE data, Adler-32, exact declared output size and EOF at the stored member
boundary. Raw DEFLATE, gzip, dictionary-dependent streams, concatenated streams,
trailing bytes and unknown markers fail. Both stored and expanded members must
fit 256 MiB; the declared expansion ratio cannot exceed 1000:1. Input/output
blocks are at most 64 KiB and cancellation is checked throughout. A failed read
can leave partial bytes in the caller's temporary output; the caller must discard
that output. A successful no-op preserves opaque bytes, not a claim that every
unread stream or inner asset has been validated.

The new writer measures compressed size and SHA-256 of replacement plaintext
in a bounded first pass, then writes a second pass while verifying that digest
and length. It holds no whole-member buffer and writes no plugin-owned temporary
asset files. Changed marker-1 members retain marker 1 and use standard zlib;
unusually compressible replacements use standard stored DEFLATE blocks to stay
within the same reader ratio budget. Changed marker-0 members remain raw. Only
offset/stored/original-length fields are patched; replacements are appended at
aligned offsets. Unselected compressed streams and all original archive bytes
are retained verbatim. Identical plaintext replacements retain the original
compressed bytes even when its compression settings differ. No changed archive
has been certified by launching a game.

## Source gate and independent design

The exact primary author sources reviewed before implementation were:

- [`impacto/src/io/mpkarchive.cpp`](https://github.com/CommitteeOfZero/impacto/blob/914fae7cbb9583f8aa231569a03aab27d8c042f8/src/io/mpkarchive.cpp)
  and [`mpkarchive.h`](https://github.com/CommitteeOfZero/impacto/blob/914fae7cbb9583f8aa231569a03aab27d8c042f8/src/io/mpkarchive.h),
  commit `914fae7cbb9583f8aa231569a03aab27d8c042f8`.
- The same commit's [ISC LICENSE](https://github.com/CommitteeOfZero/impacto/blob/914fae7cbb9583f8aa231569a03aab27d8c042f8/LICENSE)
  and [THIRDPARTY.md](https://github.com/CommitteeOfZero/impacto/blob/914fae7cbb9583f8aa231569a03aab27d8c042f8/THIRDPARTY.md).
  The two MPK files have no separate license notice; MPK is not listed among
  the third-party implementations in that index. The source includes other
  components, which are not incorporated here.
- [`sc3tools`](https://github.com/CommitteeOfZero/sc3tools/tree/2945fe1a65e9e69c9c39eabcf729fd3895c4998f)
  at `2945fe1a65e9e69c9c39eabcf729fd3895c4998f`, its MIT license and source
  tree were checked. It supplies script tools, not the MPK implementation used
  as this container's reference. No SC3 parsing or tables were adopted.

The accepted material consists of format facts: MPK signature, version fields,
directory placement and record layout, raw/compressed marker distinction,
absolute member offsets and lengths, and an end-of-directory zero offset.
No upstream implementation was copied, ported, linked or vendored. No old
ScriptNeko engine package was consulted. The Python implementation and fixture
generator were written independently; synthetic names and payloads are owned
test data. The original MPK/PNG code retains its MIT license. The separate DDS module is GPL-3.0-only (GPL-3.0.md); neither license grants game-asset rights.

## Accepted structure

All numeric fields below are unsigned little-endian values. The signature
bytes are `MPK\0`.

| Structure | Offset | Field |
|---|---:|---|
| Header, 64 bytes | 0 | Signature, 4 bytes |
| Header | 4 / 6 | Minor / major version, uint16; require 0 / 2 |
| Header | 8 | Declared directory-slot count, uint32 |
| Header | 12 | 52 opaque bytes, preserved |
| Directory, starts at 64 | 0 per 256-byte slot | Storage marker, uint32; require 0 |
| Directory slot | 4 | Stable member ID, uint32 |
| Directory slot | 8 | Absolute payload offset, uint64 |
| Directory slot | 16 / 24 | Stored / original length, uint64; require equality |
| Directory slot | 32 | 224-byte NUL-terminated ASCII name field |

The variant requires 2048-byte-aligned payload offsets, portable unique names,
unique IDs, disjoint nonempty payloads and complete bounds after the directory.
An entirely zero directory tail is accepted as unused slots; partially empty
records or later nonzero slots are rejected. Opaque header bytes, bytes after
the filename terminator, directory order, alignment gaps and trailers survive.
Marker 1 is rejected by the original raw-only `:mpk` codec. It is accepted only
by the separately configured `:mpk-zlib` codec above. Other markers,
versions, name encodings and incomplete metadata are rejected too.

Inspection reads only the header and directory. Raw reads use bounded 64 KiB
chunks. The SDK's limits apply: 16 GiB per archive, 256 MiB per member and
100000 directory slots. Cancellation is checked during directory parsing,
streaming, comparison and export. The codec receives streams, not game paths.

## Writer and validation

Empty replacement sets and replacements identical to the selected native bytes
return the exact archive bytes. For a change, the writer preserves the original
archive including obsolete selected payload bytes, aligns a new raw payload at
the end, and updates only that entry's offset and two length fields. Absolute
offsets and lengths in the reviewed reader permit this representation. IDs,
names, slot count and all unselected bytes retain their original values.
Replacement streams are planned and bounded before output starts. A fresh
metadata check binds the source to its inspected snapshot; full source hashes
and job lineage remain the host's responsibility. Reading one member checks
the fresh directory and compares the full canonical derived metadata, including
private record fields, before reading the selected member.

Synthetic coverage includes byte-exact no-op, same-value replacement, changed
length and empty payloads, reopened output, arbitrary entry ordering, opaque
metadata, unused slots, path/name collisions, overlapping or overflowing spans,
unknown markers/versions, mutated snapshots, bounded streaming and cancellation.
Lazy plugin integration verifies its explicit disabled state and no game profile.

## Separate standard PNG capability (2026-10-22)

`vn_mages_container:png` version `1.0.0` delegates only the explicit
`{"format":"png"}` configuration to the public SDK `RasterImageCodec`.
It adds no dependencies or PNG implementation. PNG is an ordinary documented
[W3C image format](https://www.w3.org/TR/png-3/); its signature and extension do
not qualify an untested payload. The SDK checks decoding and CRC, retains exact
original bytes for empty or equal-view edits, and preserves the native canvas
and supported metadata for changed pixels. Atlas views remain one native file.
Own synthetic tests check pixel/alpha changes, no-op, CRC failures and manifest
registration. No WebP, DDS, LAY, texture conversion or game-specific transforms
are accepted by this image codec. Fingerprinted game profiles are separate
data-only packages and are added only after local native-PNG qualification.
This capability alone does not certify game-runtime acceptance.

```powershell
.venv/Scripts/python.exe -m unittest discover -s tests -p test_rewrite_mpk.py -v
.venv/Scripts/python.exe -m unittest discover -s tests -p test_rewrite_mpk_zlib.py -v
```

Local acceptance is recorded only as aggregate metadata and raw-stream evidence
under the excluded `.artifacts/game-plugin-rewrite-20261022/` directory. It does
not include extracted assets, interpretation of scripts, native game launch or
acceptance of changed archives by a running game. Inner formats and every unknown
transform remain separate review and implementation tasks.

Local zlib-layer evidence (2026-10-22): CHAOS;CHILD installation
`970571 / 3832581`, `chara.mpk`, has 626 raw and 626 marker-1 entries. All 626
marker-1 streams passed the exact zlib/Adler-32/length/boundary checks, consuming
4,977,725 stored bytes and emitting 33,428,292 bytes only into a SHA-256/counting
sink. All zlib headers were `78 9c`. Raw marker-0 payloads were not read during
this check. No decoded asset, member name, image or script was written or
interpreted. Source metadata and file identity stayed unchanged. Only aggregate
digests/counts are in the excluded `mpk-zlib-digest-summary.json` artifact.


## Explicit legacy DXT5 exact-palette images

`vn_mages_container:dds-bc3-palette`1.0.0 requires
`{"variant":"dds-legacy-dxt5-2d-single-mip-palette-indices-v1"}`.
It accepts only the bounded legacy128-byte DDS header, DXT5 FourCC, one2D level,
known ordinary flags, exact padded BC3 footprint and no cube/volume/DX10/trailer.
Dimensions are at most8192 peraxis and32MiPixels, with2048pixel PNG tiles.

Empty/equal edits retain every native byte. Changed RGB and alpha must come
from each original native block palette. Only visible selectors change;
endpoints, header, padding selectors and unselected pixels remain exact. Other
RGBA requests raise representability. This is not an arbitrary lossy BC3 encoder
or full translated-image support. Native FONT-named textures may be ordinary
rasters in an exact profile; glyph metrics/tables/font patching are not inferred.

The shared SDK2.22 utility uses the existing bundled Pillow's explicit BCN pixel
decoder, fixed3/DXT5, after strict complete-block checks; it never autodetects a
file or applies gamma/premultiplication. Its output is bound to independent
original scalar math on exhaustive endpoint/random vectors on Windows/Linux.
The selector writer is independent GPL code. SDK/core and Pillow notices remain
retained; no new external package or upstream decoder source is shipped here.

Typed document/native facts are captured before callbacks and rechecked after
capture/canonical decode and before both unchanged/changed returns. Missing or
forged fields refuse. Standard MPK raw/zlib and PNG contracts remain unchanged.
Raw container structural preservation is not game-runtime certification.


## DXT5 edited-block recompression

`vn_mages_container:dds-bc3-recompress` version `1.0.0` uses the variant
`dds-legacy-dxt5-2d-single-mip-recompress-v1`. It retains the original DDS
container and encodes only changed blocks. When a requested block fits the
existing palette, it uses the exact selector path. Otherwise it uses the
host's [Pillow DXT5 encoder](https://pillow.readthedocs.io/en/12.3.0/handbook/image-file-formats.html#dds)
and checks the decoded result. A recompressed block can show ordinary BC3
color and alpha quantization. Existing projects using the separate
exact-palette codec retain its unchanged contract.
