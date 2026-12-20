# PJADV plain PAC2 and EPA graphics

GPL-3.0-only; version 1.0.0; API 2 / SDK 2.20.0; disabled by default.
This independent plugin uses only standard Python and the public ScriptNeko SDK.
It bundles no game resource, external decoder or executable.

`vn_pjadv:pac2` version 1.0.0 requires exactly
`{"variant":"pac2-plain-flat-cp932-v1"}`. It admits standalone plain `GAMEDAT
PAC2`, CP932 flat names, the 32-byte name table and bounded relative offset/size
records. Bounds, overlaps, portable paths and caller snapshot
changes are checked. The private two-entry metadata cache is limited to 32 MiB;
every operation rereads exact literal source metadata. No-op/equal output is
byte exact. Changed resources append after the complete original body, with
only their native directory offset/length fields updated. Source length and
metadata are rechecked; the host supplies immutable source streams and profiles
pin whole-file SHA-256. Limits: 16 GiB archive, 100,000 members, 32 MiB directory
and 256 MiB member. Offset fields retain their uint32 limits.

The strict variant rejects duplicate/case-colliding native names. The separate
explicit `{"variant":"pac2-plain-flat-cp932-ordinal-collisions-v1"}` variant
projects only colliding records as `__pac2_member_000123/original.EPA` using
their zero-based directory ordinal. This gives each record a distinct public
path and key. Original flat native names and their directory bytes remain
unchanged, including duplicate names; no game lookup behaviour is inferred.

`vn_pjadv:epa` version 1.0.0 requires exactly
`{"variant":"epa-mode1-planar-bgr-bgra-literals-v1"}`. The admitted native
subset is `EP` mode 1, zero reserved bytes, BGR24 or BGRA32 planar channels.
Literal and geometry-relative backreference compression is checked for exact
output length, valid distances, positive progress, bounded operations and EOF.
Mode 2, indexed/paletted and 16-bit images, unknown reserved fields, truncation,
overruns and trailing data are refused. Bounds: 128 MiB native file, 8,192 per
edge, 16 million pixels and eight million compressed operations.
Repeated views/no-op checks may reuse two canonical pixel buffers within a
64 MiB budget, keyed by complete literal immutable native bytes. Only builtin
immutable facts are retained; caller snapshot objects are never cached.

The public image view is PNG. Empty/equal edits return the original native
bytes. Changed output retains the exact original header and canvas, uses an
independent literal-only encoder and is reparsed for exact pixels. BGR24 cannot
represent alpha edits. Native output may be larger than the original compressed
image and must still satisfy archive/member budgets.

`vn_pjadv:raster` version 1.0.0 delegates explicitly configured native
PNG/JPEG/BMP/WebP to the public SDK `RasterImageCodec`. A profile may select
such a resource only after its native bytes pass that separate decoder.

Separate Taisho x Alice data packages select only locally qualified graphics.
They do not imply scenario, animation, DEF/BNM metadata, audio/movie, compositing,
font or running-game support. `textdata.bin` transformation is excluded while
its purpose remains unresolved; no key material or executable is consulted.
Original installation files are never modified by these codecs.

[FORMAT_FACTS](FORMAT_FACTS.md) records the pinned primary references, per-file
licenses and compression/function review. Tests use owned generated fixtures.
The plugin license does not grant rights to game assets or their distribution.
