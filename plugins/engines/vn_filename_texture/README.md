# Plain Filename/Pack and strict BGRA Texture sheets

GPL-3.0-only; version 1.1.0; API 2 / SDK 2.20.0; disabled by default.
Only standard Python and the public ScriptNeko SDK are used. No game assets,
external converter or runtime code is bundled.

`vn_filename_texture:bgra` version 1.0.0 requires exactly
`{"variant":"texture-le20-bgra-plain-lz77-v1"}`. The admitted little-endian
Texture signature is padded to 20 bytes; format is BGRA `0x4000` with exact
default-loader/version flags `0x08100000`. A sheet has one bounded fixed canvas,
known pixel-section lengths, a Parts section and an empty Anime section.
Only a full-sheet PNG view is exposed. Parts float32 records are retained
literally; their animation/compositing semantics are not interpreted.

Pixel storage may be native BGRA or a strict separate-flag-region LZ77 subset;
an optional explicit ZLIB wrapper requires exact sizes, checksum, EOF and no
trailing bytes. The LZ77 decoder checks positive backward distances, output
counts, complete token/control-region consumption and zero unused flag bits.
Its opaque field receives no guessed semantics. Unsupported flags, DXT/indexed
formats, other section structures, nonempty animation, unknown/trailing chunks
and malformed compression are refused.

Empty/equal edits retain exact original native bytes. Changed output uses the
documented native uncompressed BGRA representation, preserving geometry,
format/version flags and all original Parts/Anime bytes. Only known pixel and
section lengths, required zero alignment and the optional ZLIB envelope change.
No LZ77 writer or opaque-field rewrite is invented. Output may be larger.
An initial BGRA pixel equal to the `LZ77` marker is nonrepresentable in this
writer and is refused. Every output is reparsed for exact requested pixels.

Bounds: 128 MiB native/expanded wrapper, 8,192 pixels per edge, 16 million
pixels, eight million LZ77 operations, 4,096 Parts records. An immutable private
pixel/metadata cache holds at most two entries and 64 MiB, keyed by complete
literal native bytes; every public/private snapshot is reconstructed. Caller
snapshot, frame, geometry, PNG and cancellation checks remain active on hits.

`vn_filename_texture:loose` version 1.0.0 is the public `SingleFileArchiveCodec`
with explicit `member_name` configuration. Exact-edition data profiles select
qualified loose common/English UI files and separately qualified packed images.

`vn_filename_texture:pck` version 1.0.0 requires
`{"variant":"filename-pack-le20-align8-utf8-v1"}`. It admits ordinary
20-byte Filename/Pack signatures, UTF-8 names, eight-byte section/data alignment,
relative name pointers and absolute member offset/size pairs. Native names and
all old payload bytes remain unchanged; changed resources append and only their
known extent fields change. Empty/equal output is byte exact. Limits: signed
31-bit native file offsets, 100,000 members, 32 MiB metadata and 256 MiB members.
Fresh literal source metadata/size, snapshots, physical file aliases, callbacks
and cancellation are checked; a two-entry metadata cache is capped at 32 MiB.

A separate explicit
`{"variant":"filename-pack-le20-align8-utf8-ordinal-collisions-v1"}`
projects duplicate/case-colliding records under a deterministic unused
`__filename_ordinals_000000__/member-000123/` logical namespace. The namespace
is chosen to avoid every original native first path component. Original native
name bytes/order are retained, and the strict variant still refuses collisions.
Profiles leave every ambiguous native-name slot passthrough; native lookup
precedence is unverified. Public path projection is not a filesystem rename.
Whole-archive ZLIB wrappers and alternate signatures/alignment
are outside the plain PCK contract.

Primary fact references: [DALTools](https://github.com/thesupersonic16/DALTools/tree/4d4766acfe75347fc73be3db9919e060bd9a935e),
commit `4d4766acfe75347fc73be3db9919e060bd9a935e`, MIT licence,
SuperSonic16 2023: `TEXFile.cs`, `TEXConverter.cs`, `FileBase.cs`,
`LZ77Compression.cs` and `IO/StreamTools.cs`. The sources explicitly describe
ordinary compression, channel layouts and a writer option for raw BGRA.
Exact repository paths are `DALTools/DALLib/File/TEXFile.cs`,
`DALTools/DALLib/File/PCKFile.cs`,
`DALTools/DALLib/Imaging/TEXConverter.cs`,
`DALTools/DALLib/File/FileBase.cs`,
`DALTools/DALLib/Compression/LZ77Compression.cs` and
`DALTools/DALLib/IO/StreamTools.cs`.
Parts records are exactly eight stored float32 values each, with no native
absolute-offset field; their literal bytes remain unchanged when moved.
Source bodies may end on an eight-byte boundary; changed output follows the
reference writer's final 16-byte zero alignment. No-op retains original padding.
Only structural facts informed the independent GPL implementation and owned
fixtures; no upstream implementation is copied, adapted or redistributed.
No credentials, keys, executable lookup, authentication or DRM operation is
used. The licence grants no rights to original game resources or translations.
Native format checks are not a certification of in-game rendering/acceptance.

## STSC dialogue

`vn_filename_texture:stsc4` and `vn_filename_texture:stsc7` version 1.0.0
admit the two distinct, witnessed Psychedelica script dialects. They expose
literal UTF-8 messages and choices. A native Name followed by a message
directly or through its Voice instruction supplies the actor label. A branch
target clears this lexical association. The original inline escape sequences
must stay in their original order.

Edited strings append after the complete original member and change only
the selected literal operands. A retained noneditable pointer identifies the
original string boundary. The code and all known branch targets are validated
against the selected exact layout, and fresh parse checks the text and actors.
The STSC v4 layout facts use the pinned DALTools MIT source above,
`DALLib/Scripting/STSCInstructions.PBB.cs` and `STSCFile.cs`. The version 7
layout was verified independently against the exact local English archive.
The adapters do not run game code or alter branch targets.
