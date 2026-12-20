# MT Framework ARC 7 PC container

> Documentation review: 27 October 2026. The manifest and versioned local
> codec/profile definitions describe the installed contract. SDK versions
> named below are package minimums or the historical qualification baseline.
> Earlier local-file counts, timings and test results retain their original
> recorded scope; this review did not rerun games or native asset checks.
> File compatibility does not establish runtime behavior or redistribution rights.

Independent partial container plugin, API 2 / SDK 2.20.0. It registers
`vn_mt_arc:arc7` version `1.0.0`, disabled by default, with explicit config:

```json
{"variant": "arc7-pc-le-name128-size40-v1"}
```

This is a deliberately bounded PC archive subset. It registers no game profile,
scenario codec, image decoder or font handling and does not claim full support
for The Great Ace Attorney Chronicles. GMD, TEX, character encodings, console
ARC variants, keys, DRM and executable changes are outside this implementation.

## Source gate and independent design

The primary author sources reviewed before implementation were Kuriimu2 at
commit `6babcdc3562975f445f258f0b7f1d9bd8e5e2a83`:

- [`MtArc.cs`](https://github.com/FanTranslatorsInternational/Kuriimu2/blob/6babcdc3562975f445f258f0b7f1d9bd8e5e2a83/plugins/Capcom/plugin_mt_framework/Archives/MtArc.cs),
  [`MtArcSupport.cs`](https://github.com/FanTranslatorsInternational/Kuriimu2/blob/6babcdc3562975f445f258f0b7f1d9bd8e5e2a83/plugins/Capcom/plugin_mt_framework/Archives/MtArcSupport.cs)
  and [`MtArcPlugin.cs`](https://github.com/FanTranslatorsInternational/Kuriimu2/blob/6babcdc3562975f445f258f0b7f1d9bd8e5e2a83/plugins/Capcom/plugin_mt_framework/Archives/MtArcPlugin.cs).
- The same commit's [GPLv3 LICENSE.md](https://github.com/FanTranslatorsInternational/Kuriimu2/blob/6babcdc3562975f445f258f0b7f1d9bd8e5e2a83/LICENSE.md)
  and the plugin project were checked. The listed ARC files have no separate
  license notice. That license governs the referenced implementation; no source
  implementation was copied, translated, linked or vendored here.

The adopted facts are the signature, little-endian PC version 7 header,
extended 128-byte filename record layout, absolute offsets, packed-size field,
initial data alignment and raw/standard-zlib storage distinction. The source
also handles other platforms and shorter name fields; these are not inferred
from this PC subset. Its extension hash database, GMD logic, keys and other
components are not incorporated. TurnaboutTools and archived ScriptNeko engine
code were not used. The new Python implementation and synthetic fixtures were
written independently; this plugin's MIT license covers that code, not assets.

## Accepted structure

All numeric fields below are unsigned little-endian values. This variant uses
144-byte directory records, not the 80-byte records of the shorter-name branch.

| Structure | Offset | Field |
|---|---:|---|
| Header, 8 bytes | 0 | `ARC\0`, 4 bytes |
| Header | 4 / 6 | Version / record count, uint16; require version 7 |
| Directory, starts at 8 | 0 per record | 128-byte NUL-terminated ASCII path, zero padding |
| Directory record | 128 | Opaque type tag, uint32 |
| Directory record | 132 | Stored length, uint32 |
| Directory record | 136 | Packed expanded length, uint32 |
| Directory record | 140 | Absolute payload offset, uint32 |

Only a packed-length high byte of `0x40` is accepted; the low 24 bits give the
expanded length. A `0x41` high byte is an **unconfirmed packed-size field
variant** here: it may include a further size bit for members over 16 MiB.
It is not evidence of protection. This codec rejects it until the PC field's
semantics and writer behavior have a separate source review and tests.

The first payload must begin after the directory rounded up to 32768 bytes.
All payload spans must be bounded and disjoint. The archive budget is
2 GiB minus one byte, expanded members are at most 16777215 bytes, and a
directory contains 1 to 32767 entries. Unsupported name fields, versions,
size fields and overlapping or incomplete metadata fail explicitly.

Native backslash separators become portable `/` separators for SDK access.
An opaque eight-digit hexadecimal type tag is appended to each exposed name,
for example `message/example.1234abcd`. No extension name is guessed and no
hash database is included. Original directory bytes are retained for export.
The SDK validates portable names and collisions before exposing the index.

Equal stored and expanded lengths denote raw data. Other accepted entries
require a complete standard zlib stream, with its checksum, exact expanded
length and no trailing or concatenated streams. No raw-deflate fallback,
dictionary, key or other transformation is attempted. Inspection reads only
metadata. Member reads and decompression use bounded 64 KiB blocks and check
cancellation throughout.

## Writer and validation

Empty replacement sets and replacements equal to the decoded selected member
produce byte-identical archives. Changes preserve raw versus zlib storage and
append the newly encoded payload after the original archive. Only a selected
record's stored length, packed expanded length and absolute offset change.
The original archive, gaps, opaque tags, names, directory order, trailer and
obsolete selected payload bytes survive. Absolute offsets in the reviewed PC
reader allow this representation; launch acceptance by a native game is not
claimed. If compressed and expanded lengths would coincide, standard zlib
level 0 avoids the source format's raw/compressed ambiguity.

Selected original streams are validated and replacements are staged in one
private bounded spool before output starts. The spool is closed on every exit.
Fresh metadata checks bind operations to the immutable inspected snapshot;
full source hashes and export lineage remain the host's responsibility.

Synthetic tests cover exact no-op and identical replacements, raw and zlib
reads, changed/empty members, preserved original bytes, compressed-size
ambiguity, malformed versions/fields/paths, bounds and overlap, checksum and
stream failures, decompression budgets, source mutation, stream aliases,
cancellation and disabled archive-only registration.

```powershell
.venv/Scripts/python.exe -m unittest discover -s tests -p test_rewrite_mt_arc.py -v
```

Local read-only checks inspected 587 archive directories: 583 met this subset
and four were refused for the unconfirmed `0x41` packed-size variant. Only eight
`msg*.arc` containers had their payloads read: 134 standard-zlib members,
763770 expanded bytes, and eight byte-identical no-op exports to digest sinks.
No game assets were copied or used as fixtures, no fonts were read, and no GMD
text was interpreted. Aggregate reports remain in the excluded
`.artifacts/game-plugin-rewrite-20261022/` directory. Other inner formats and
the larger-size field variant remain separate source-review tasks.
