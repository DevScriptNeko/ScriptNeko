# Qualified WillV2 image transport

Independent GPL-3.0-only engine, disabled by default. Requires Plugin API 2 and
SDK 2.20. The archive codec `vn_advhd_plain:will-v2` version `1.0.0` requires
`{"variant":"will-v2-raw-utf16le-v1"}`. Its PNG adapter
`vn_advhd_plain:raster` version `1.0.0` requires `{"format":"png"}` and uses
the public SDK raster implementation. Version 1.1 also registers the separate
`vn_advhd_plain:will-v2-pnap` archive codec with configuration
`{"variant":"will-v2-pnap-utf16le-v1"}` and image codec
`vn_advhd_plain:pnap` with configuration
`{"variant":"pnap-rgba8-premultiplied-layers-v1"}`. Both codec versions are
`1.0.0`. Optional game profiles are separate.

The one admitted directory is a positive signed 32-bit member count followed
by an unsigned 32-bit directory byte length. Records contain unsigned 32-bit
stored length and offset relative to `8 + directory_length`, then terminated
UTF-16LE names. The complete count must consume the exact bounded directory.
Names must be portable, unique flat names; empty members, aliases, overlaps,
invalid Unicode, unknown trailing directory bytes and out-of-bounds records
refuse. No older Will grammar or version detection is attempted.

All native records, name bytes and their order are retained. Only image
candidate suffixes PNG/JPG/JPEG/BMP/MOS/MSK are exposed as stored byte streams.
A suffix is not a format guarantee: only independently qualified ordinary PNG
bytes belong in a PNG profile. The separate PNAP-capable transport additionally
exposes PNA members. WS2/JSON, PSP, scripts and unrelated members remain opaque.
No script transform, key, interpreter or executable operation is provided.

The PNAP adapter accepts only the independently qualified bounded container
and non-interlaced RGBA8 PNG layers. It offers each nonempty layer separately,
retaining native group records and qualified PNG metadata. The game data are
treated as premultiplied alpha; color edits must be exactly representable after
conversion back to native alpha or are rejected. Zero-alpha and half-transparent
pixels therefore impose constraints on arbitrary edits. The layer composition
and this alpha interpretation were not verified against a running game. Unknown
PNG metadata is retained for no-op output and rejected for changed layers rather
than discarded. These details do not establish support for other PNAP variants.

Inspection hashes the complete source and each exposed candidate. A bounded,
locked weak registry retains immutable private primitive facts, separate from
the public snapshot and lookup. Reads check fresh literal metadata and selected
payload SHA-256; unrelated bodies are not rehashed on every member read.
Registry misses require full source validation, never stat-only trust. Rebuilds
validate the whole source before, during and after copying. Caller mappings,
configurations and snapshot facts are captured before callbacks; each bounded
read seeks after cancellation and each write uses a private output position.
Source/output/replacement aliases are rejected, including filesystem aliases.
Outputs must be separate empty seekable binary streams. Failed operations must
not be published; concurrent source writes are unsupported and are detected by
fresh literal/body checks rather than an operating-system lock.

Empty and equal replacements retain every original byte. Changed replacements
append in native record order without invented alignment. Only selected record
length/relative-offset fields change. The complete old payload body, unused
data, gaps/trailer and every unselected record remain exact. The complete
planned directory is independently reparsed before writes. No native checksum
field is established for this variant, so none is invented or bypassed.

Limits are 4 GiB minus one byte per archive, 100,000 records, 4 MiB of directory,
256 MiB per exposed member and aggregate prepared replacements, and eight
private proof entries with a 32 MiB logical fact-weight budget. Public SDK PNG
budgets also apply. Native format/no-op/preservation proof does not establish
game runtime, loader, external manifest, font or full localization acceptance.
An external catalog positively binding a changed archive requires its own
complete supported update contract or the affected source must be withheld.

Structural and function facts were reviewed at morkt/GARbro commit
`b09ee4570ccb1daf6ac56710ee8934dc0b8baeb0`, specifically
[ArcPulltop.cs](https://github.com/morkt/GARbro/blob/b09ee4570ccb1daf6ac56710ee8934dc0b8baeb0/ArcFormats/Will/ArcPulltop.cs).
That source carries an MIT notice, Copyright (C) 2015 morkt; the repository
[MIT license](https://github.com/morkt/GARbro/blob/b09ee4570ccb1daf6ac56710ee8934dc0b8baeb0/LICENSE)
credits morkt 2014–2020. The older ArcWILL grammar, WIP layers and script paths
are separate and are not reused. PNG layers use the publicly documented
[PNG format](https://www.w3.org/TR/png/); PNAP layout and preservation behavior
were independently qualified on local files. No foreign implementation or game
resource is included. Stream/snapshot guard design is shared with our own GPL
raw transports; no other plugin is imported. Tool licenses do not grant rights
to redistribute game assets.
