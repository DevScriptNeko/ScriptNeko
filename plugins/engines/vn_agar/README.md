# Independent AGAR / raw PAK / fixed-byte LIN2 subsets

> Documentation review: 27 October 2026. The manifest and versioned local
> codec/profile definitions describe the installed contract. SDK versions
> named below are package minimums or the historical qualification baseline.
> Earlier local-file counts, timings and test results retain their original
> recorded scope; this review did not rerun games or native asset checks.
> File compatibility does not establish runtime behavior or redistribution rights.

`vn_agar:wad` exposes opaque member bytes through public SDK streams. It is not
a Doom or Nintendo WAD codec. Explicit configuration:
`{"variant":"agar-1.1-relative-v1","name_encoding":"utf-8"}`. CP932 is available
only when a caller has established that encoding for its input names.

The source gate traced [Spiral's technical format facts](https://github.com/SpiralFramework/Spiral/blob/f43cfdc845deabaecfc1183a16f77370faf8ec60/Formats.md)
to its credited source [TcT2k/HLMWadExplorer](https://github.com/TcT2k/HLMWadExplorer/tree/b19bc753dd1043d657ccc042daeb7c34d81ac1e2).
Both repositories' GPL licenses were reviewed; HLM's original copyright header
credits Tobias Taschner (2015), GPLv3 or later. No GPL implementation, translated
code, external decoder, old ScriptNeko plugin or game asset is incorporated.
This Python implementation uses structural facts and independently checked
local directory arithmetic. All published fixtures are owned synthetic bytes.

Only version 1.1, zero extra-header length and offsets relative to the complete
metadata end are supported. Directory records, name bytes, order, padding and
original data offsets remain unchanged. Edits append replacement bytes and patch
only the matching 64-bit size/offset fields. A no-op is byte exact. Inspection
reads bounded metadata only; safe SDK paths, counts, lengths and source bounds
are checked. The host supplies immutable source streams. With no documented
payload checksum, same-size payload mutation is not detectable from an index;
source metadata/size and replacement mutation are checked.
Overlapping or aliased payload spans are rejected as an unspecified layout.
The codec retains at most two private canonical directory parses in LRU order,
with a shared limit of 32 MiB of metadata bytes and bounded immutable primitive
records. Oversized entries are not retained. Every operation
still reads fresh literal metadata and source size and matches the explicit
encoding. A cache miss runs the full bounded parser; a hit only avoids repeated
parsing/allocation. All caller snapshot fields and every member field, including
opaque `state`, are compared strictly against the canonical facts on every
operation. No stream identity, timestamp, digest alone or caller record authorizes
cache reuse. API records are freshly allocated and cannot mutate cached facts.
Ordered structural boundaries compare each current count/length field before
reading its dependent extent. A shorter directory on an equal-size source
therefore triggers a cache miss before any new payload byte is read.

`vn_agar:pak` is a separate, explicit `{"variant":"dangan-pak-offset-list-v1"}`
raw offset-list container. Its first u32 is the count, followed by absolute u32
offsets. Blobs end at the next offset or EOF and have stable generated ordinal
names. Implicit lengths require rewriting subsequent offsets after a changed
blob; unchanged blob bytes, order and initial padding are retained. A no-op,
including equal replacement bytes, is byte exact. Nonzero initial padding may
contain a **PakText** terminal pointer: it remains opaque and blocks changed
generic PAK reconstruction. PakText is not implemented as a text format. There
is no automatic inner decoding or image import. Limits: 65,536 blobs, 1 MiB
metadata, 256 MiB/blob, native file at most 2,147,483,647 bytes. Read/output
contracts, replacement mutation, snapshots and cancellation are checked.
Before any indexed operation the complete derived snapshot, including opaque
member spans, is compared with a fresh metadata-only inspection. Recorded
metadata/size changes report a source conflict; forged derived fields report
an invalid snapshot. Header and payload writes stay within 64 KiB blocks.

`vn_agar:lin2-fixed-text` uses
`{"variant":"lin2-utf16-fixed-bytes-v1"}`. This original configuration retains
its strict zero-slot layout: type2,
16-byte header, exact physical file length, an aligned text-block offset, count
and relative u32 row offsets, and a four-byte zero terminal slot. Records have
UTF16LE BOM, aligned NUL terminator and bounded zero padding. Type1, different
directory layouts, invalid encoding and unknown trailing data are refused.

The separate `{"variant":"lin2-utf16-terminal-fixed-bytes-v1"}` configuration
supports the explicitly observed DR1 table: its final u32 is the actual relative
end of the last record, followed by zero or two alignment bytes. Empty tables
are accepted only as count zero, terminal pointer eight and an exact eight-byte
text block. The file is aligned to four bytes; a terminal pointer cannot refer
into the table or outside the file. The reviewed primary `Lin/LIN.cs` writer
records this pointer before aligning the complete file. Neither configuration
silently accepts the other table shape. Adapter version 1.1.0 adds only this
explicit variant; text-selection and fixed-byte rendering rules are shared.

Only nonempty literal text with a conservative alphabet is exposed as
**unclassified text rows**, without dialogue/speaker inference. CR/LF at the
record's boundaries stay literally outside the editable span. Internal line
breaks, CLT/other markup and unknown syntax make the whole row opaque. Targets
cannot introduce controls or markup. A replacement must have **exactly the same
UTF16 byte length** as its selected literal. Empty/equal edits return original
bytes. All prefix/bytecode bytes, file length, offsets, row identities, BOM,
terminators, padding and boundary line breaks remain fixed. Longer/shorter
translations and relocation are unsupported. Opcode 0x02's ordinal references
are documented, but other unknown instructions may contain absolute addresses;
this fixed-byte design does not assume otherwise or reconstruct any opcode.
Rendering reparses the original bytes and compares all derived spans and units
before applying edits; forged spans cannot address bytecode or extend EOF.
Limits: 64 MiB/file, 65,535 rows, 1,000,000 characters per row, 4096 padding bytes.

The PAK/LIN source chain was traced from Spiral's explicit credit to
[AdmiralCurtiss/HyoutaTools](https://github.com/AdmiralCurtiss/HyoutaTools/tree/fe3d23dd0094c20ecee7e078d27e015a1fbf0d32).
`Pak/Program.cs`, `Lin/LIN.cs` and `PakText/PakText.cs` under
`HyoutaToolsLib/DanganRonpa/` have no separate contrary notice; root LICENSE is
MIT, Admiral H. Curtiss, 2013–2018. Current-path file history for the first two
lists only that author. Their structural facts were reviewed before original
implementation; no code, opcode table, character names, fixtures or assets were
copied. Optional executable patching, databases and upstream importers were not
implemented. The reviewed outer PAK and LIN text paths have no compression,
XOR, encryption or licensing function.

Local read-only evidence: 1542 PAK indices accepted (1312 zero header padding,
230 opaque PakText-style terminal pointers), one refused index. A 492,566-byte
raw PAK had an exact no-op in memory. All 1921 LIN2 files decoded and had exact
no-op output; 22,609 simple literal rows were selected and 32,367 rows retained
opaque. A fixed-byte synthetic replacement and reparse passed in each of 1555
files with selected text; the remaining 366 had no editable units. All native
or changed bytes stayed in RAM; no installation file was overwritten and no
game text was saved to this package. 332 type1 LIN files remain excluded.

DR1 read-only evidence: all four WAD indices passed. Its 843 PAK indices included
778 zero-padding layouts and 65 opaque terminal-pointer layouts. An 8,276,890-byte
WAD and a 43,690-byte raw PAK had exact no-op output in memory. All 1871 LIN2 files
passed the explicit terminal variant and exact no-op: 19,320 simple literal rows,
32,102 opaque rows and 291 empty tables. Equal-byte synthetic edits and reparses
passed in 1402 files with selected literals; the other 469 had no editable units.
All 1871 LIN files are direct members of `dr1_data_us.wad`, under
`Dr1/data/us/script/`; they are not nested inside PAK. Their combined size is
7,959,788 bytes, maximum 76,408 bytes. Existing WAD-to-format host routing can
therefore address this subset without recursive container composition. This
codec evidence does not certify full host import/export, complete script
semantics or runtime acceptance.

Textures, fonts, audio, animation, full LIN/PakText semantics and runtime remain
unverified. No script execution, transforms, DRM bypass or complete game profile
is supplied. Synthetic tests contain only owned generated fixtures.
