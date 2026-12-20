# NKNOEVL ordinary packages

GPL-3.0-only; version 1.1.0; API 2 / SDK 2.20.0; disabled by default.
Only standard Python and the public ScriptNeko SDK are used.

`vn_nknoevl:nkpack` requires the exact configuration
`{"variant":"nknoevl-zlib-utf8-backslash-v1"}`. It admits the length-prefixed
`NKNOEVL PACKAGE` signature, UTF-8 native backslash names, a final directory
pointer and standard zlib members. Native offset/size fields use fixed uint32
complement representation. No payload cipher, credentials or executable is
involved. Public paths use `/`; original native names remain literal.

Every operation rereads the literal header, footer, directory and source size.
Private immutable metadata facts may be reused within a two-entry / 32 MiB
cache. Bounds, overlap, portable path collisions, caller snapshot forgery,
zlib checksum/EOF/length/trailing bytes and cancellation are checked.
Limits: native uint32 archive offsets, 100,000 members, 32 MiB directory,
256 MiB per stored/expanded member and 256 MiB of prepared changed member
data per rebuild. Exceeding a limit refuses the operation.

Empty/equal replacements retain the exact original archive bytes. Changed
members use standard zlib, append after the complete old file and get a new
directory/footer. Only their directory offset/length fields change; native
name bytes, member order, every old body byte and unselected extents remain
unchanged. Original header fields are preserved as opaque bytes. The host
provides immutable source streams; exact-edition profiles pin full SHA-256.
No source file is written in place. Runtime acceptance is not certified.

`vn_nknoevl:raster` version 1.0.0 delegates explicit PNG/JPEG/BMP/WebP formats
to the public `RasterImageCodec`; unsupported cursor or unknown types remain
passthrough. The optional `vn_nknoevl:dialogue` adapter parses qualified UTF-8 BOM/CRLF NekoNovel scene commands. Its profile supplies actor IDs verified from the exact local native display-name script; branch boundaries and unsupported commands clear the association. It preserves native placeholder sequences and edits only command bodies. XML/Lua, unrelated commands and runtime execution remain outside this scope.
This plugin contains no original game resources or upstream implementation.

Primary structural reference: Luigi Auriemma's author-hosted
[lucy.bms](https://mirror.aluigi.org/bms/lucy.bms). The script has attribution
but no explicit per-script licence grant. Only format facts informed this
independent implementation; no script code is copied or redistributed.
The fixed metadata representation and ordinary zlib framing introduce no
authentication, entitlement, key recovery or DRM manipulation. The GPL licence
does not grant rights to distribute original game resources or translations.

