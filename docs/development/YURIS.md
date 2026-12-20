# YU-RIS / E-Ris plugin

> **Historical adapter documentation — reviewed 27 October 2026.** The implementation described below belongs to the engine packages retired from active discovery in the 22 October 2026 rewrite. Its plugin IDs, versions, profiles, registrations and test paths describe that earlier implementation; several cited files are absent from the active tree. They do not establish support in the currently installed rewritten plugins. Use the [current plugin standard](NEW_GAME_PLUGIN_STANDARD.md) and each installed plugin manifest for present capabilities. The retained format facts and recorded checks remain historical evidence.

The `yuris` plugin registers native YPF archive, E-Ris text and PNG adapters
through public SDK 2.12. It never loads a game DLL, executes YBN, patches an
executable or evaluates game code. The first pinned edition is the supplied
Steam **NEKO-NIN exHeart Demo**, whose main executable identifies YU-RIS 0.555
and whose framework files identify YBN version 555.

## Contracts and configuration

| Contract | Identifier | Version | Required config |
| --- | --- | --- | --- |
| Native archive | `yuris:ypf` | `1.0.0` | `variant`, `variant_version` |
| E-Ris text | `yuris:eris` | `1.0.0` | `variant`, `variant_version` |
| Native PNG | `yuris:image` | `1.0.0` | `format: png` |
| Native loose passthrough | `yuris:file` | `1.0.0` | `member_name` |
| Pinned game profile | `yuris:nekonin-demo-steam` | `1.0.0` | No executable configuration |

Archive config is exactly:

```json
{"variant":"ypf500-murmur2","variant_version":"1.0.0"}
```

Text config is exactly:

```json
{"variant":"nekonin-555","variant_version":"1.0.0"}
```

Unknown fields, incorrect JSON types, unknown strategies and mismatched versions
are rejected on parse/read and export, including no-op exports. The PNG adapter
uses public `RasterImageCodec`; the loose adapter uses public
`SingleFileArchiveCodec`. There are no private imports from another plugin and
no game-specific branches in the host.

## YPF500 variant

This specific native archive uses:

- `YPF\0` magic and version 500, a 32-byte header, and an absolute data-start
  address in the header rather than an index-length-only field.
- Original CP932 filename bytes XORed with `0xC9`, and a pinned permutation of
  the encoded filename-length byte.
- Native `u64` payload addresses; `u32` original/stored lengths.
- MurmurHash2, seed zero, for both original filename bytes and stored payload
  bytes. These fields are not CRC32/Adler32 and do not authenticate a source.
- Stored members and the observed zlib compression. Other YPF compression
  variants, including unobserved Snappy layouts, are not guessed from a DLL.

Names are exposed as safe relative POSIX paths while original wire bytes are
retained. Name hashes, ordering, metadata extents, member bounds, compression
lengths and path collisions are checked before use. Exact shared payload ranges
are legal. Partial overlaps are rejected by this verified variant.

Inspect stores SHA-256 evidence of the source. Member reads check the header,
their own unchanged native directory record, payload hash, decoded size and
zlib end marker. Comparing only one record keeps bulk reads linear; re-reading
the entire index for every member would be quadratic on large archives.
Rebuild verifies the complete source SHA-256 before emitting output.

### Alias-safe export

Many native entries share exactly the same stored bytes. For example, the
supplied `st.ypf` has 6,830 names but only 2,738 unique payload ranges.

Changed members are appended with updated native size/address/hash metadata
and the native four-byte payload footer. Their original payloads are retained;
other names continue referring to the old bytes. Existing ordering, flags,
reserved bytes, index/name encoding, padding, gaps and tails remain unchanged.
The only changed original bytes are the relevant TOC data fields. An unchanged
member supplied as an explicit replacement is recognized as a no-op. An archive
with no real changes is returned byte-for-byte.

Compression and reconstruction use bounded blocks and one shared temporary
spool, rather than allocating the archive or one open temporary file per
replacement. Limits are 16 GiB per archive, 100,000 members, 32 MiB of index,
256 MiB of decoded member data and bounded additional deflate overhead. The
host's aggregate workspace/export budgets remain in force. Export publication
is handled by the same transactional host pipeline as other native plugins.

### Extending archive variants

`YpfVariant` is an immutable trusted strategy containing the versioned identity,
native header version, name key and filename-length pairs. Another reviewed
variant can be registered in `YpfArchiveCodec(variants=...)` without changing
host code. This strategy still uses the verified u64/Murmur2/zlib wire grammar;
a genuinely different wire layout or checksum requires a new reviewed codec
strategy. Untrusted JSON is not allowed to supply algorithms or executable
patches. New profiles must pin actual edition fingerprints and must have their
own no-op, changed-member, alias and runtime compatibility proofs.

## E-Ris text adapter

The selected edition stores its story as seven native CP932 files in `sc.ypf`.
The adapter recognizes literal narration, `【character】` speaker prefixes and
quoted `\SEL(...)` labels. It preserves `\SEL.GO(...)` branch targets, `#` labels,
voice/image/camera commands, macro arguments, comments, whitespace and physical
line endings. Inline native macros are protected as exact controls.

The parser scans macro nesting and quoted fields without evaluating them.
`//` comment lines and `/* ... */` blocks remain opaque. Unverified inline
comment/escaped-choice syntax fails explicitly instead of being rewritten by
heuristics. Character identifiers remain native IDs, and gender is not inferred.
`ErisVariant` lets trusted community extensions register additional reviewed
literal-choice macro names with a distinct variant/version.

One supplied source line has an unbracketed prefix followed by TAB. Its runtime
meaning is not assumed to be a second speaker grammar: the prefix through TAB
is protected exactly, its speaker metadata remains unknown, and the subsequent
text can be changed. A translation cannot remove or introduce that control.

Unit keys are physical-line/field identities, not byte positions. The writer
changes only the selected text spans and reparses the native result, verifying
all keys, requested text, speakers and endings. Byte offsets are calculated with
a monotonic CP932 cursor. Native input/output and aggregate extracted text are
bounded to 64 MiB, units to 100,000, unit text to one million characters, lines to
one million, a line to 8 MiB and macro nesting to 128.

### CP932 and Polish text

This profile **does not claim Unicode/Polish font support in the original
runtime**. Full Polish spelling cannot be represented by standard CP932. Such
translations may be kept in the application, but native export fails with an
`encoding` diagnostic. It never writes `?`, silently transliterates, switches the
file to UTF-8 or applies an executable patch. CP932 aliases that encode to a
different logical character are also rejected.

Plain empty dialogue has no stable translatable line identity in this verified
native grammar and is diagnosed as `nonrepresentable`. A quoted choice may be
empty because the literal field still exists. Quotes, commas, escapes and
controls that the observed choice grammar cannot safely represent are rejected.

## Pinned demo recipe and coverage

The recipe selects **19 SHA-256-pinned sources** under `pac/`:

- Eleven true YPF archives, with 11,980 native directory entries in total.
- `sc.ypf`: seven CP932 text files, including two non-dialogue control files;
  five story files contain 1,279 dialogue/narration units plus two choice labels.
- `cg.ypf`, `cgsys.ypf`, `fc.ypf` and `st.ypf`: all 9,832 PNG entries, representing
  4,900 unique native payloads. These include poses, UI, frames and bitmap glyphs;
  each asset retains its own identity even when bytes are shared.
- `bn.ypf`: the complete YBN 555 framework remains byte-exact passthrough.
  The other YPF audio/resources also remain unchanged.
- `op.ypf` is actually MPEG-PS, not YPF. It and seven `YSMV` movies use the loose
  passthrough codec, selected by their pinned identity rather than extension.

No audio/video codec or generic YBN scenario editor is claimed. YBN 555 contains
operand flags and instruction-index jumps that differ from older readers;
guessing them as text offsets can damage route control flow. Additional system
UI inside those files requires a separate structural implementation and tests.

Static inspection of the installed E-Ris modules found the `scenario/` path
and the SCENARIO.LOAD → PREEXEC → PARSER.TEXT/LEXER → ScenarioAddText/MacroExec
chain. This strongly supports the text files as runtime sources. No modified
game binary or script has been executed, so an interactive walkthrough and
exact update/loose-file precedence remain explicit runtime acceptance work.
The plugin does not invent a patch load order from filenames.

## Tests and evidence

Portable tests are in `tests/test_yuris_archive.py`,
`tests/test_yuris_scenario.py`, `tests/test_yuris_plugin.py` and
`tests/test_yuris_host.py`. They cover native hash vectors, arbitrary streaming
chunk boundaries, stored/zlib members, exact aliases, COW isolation, reserved
metadata, gaps/tails, corrupt/truncated/oversized/concatenated zlib, empty members,
u64 bounds, unsafe paths, configuration and snapshots. Text tests cover speakers,
choices, routes, comments, CP932, unsupported Polish, controls and line identity.

Host tests exercise ordinary import/replay, editor updates, approved PNG
localizations, native export and independent alias retention. An unsupported
Polish translation fails export without publishing a partial delivery.

Private real-file evidence under `.artifacts/yuris-tests/` verifies all 11
archives, hashes and decoded sizes of all 11,980 members, exact no-op archive
SHA-256, every selected text field changed and reparsed, and all 4,900 unique
PNGs decoded/no-op encoded with every one of the 9,832 aliases accounted for.
A changed PNG was checked against requested pixels. These tests never modify
the installed game. Copyrighted game files and text are not bundled in public
tests or documentation.

A full disposable-host proof additionally uploaded and imported all 19 sources
(890,439,794 bytes), published five nonempty editor documents and 9,835 native
graphics/views, changed one CP932 dialogue and approved one PNG. Native export
returned all 19 original paths: two requested archives changed and the other 17
retained exact source SHA-256. The changed archive text and PNG pixels were
independently read back. Empty text-control files and all YBN/audio/video
resources remained part of the preserved native workspace.

## Provenance

The wire implementation is independently written from verified native bytes.
[GARbro's original YPF reader](https://github.com/morkt/GARbro/blob/master/ArcFormats/YuRis/ArcYPF.cs)
and [its maintained fork](https://github.com/crskycode/GARbro/blob/master/ArcFormats/YuRis/ArcYPF.cs)
were used as primary research references. Their defaults are not automatically
the same as this edition's variant.

The name-table/Murmur2/u64 facts were also cross-checked against
[YPF_Tool](https://github.com/crskycode/YPF_Tool/blob/main/YPF.cs), which does not
show a repository license. No code from that project was copied into this
plugin. Native hash behavior was independently verified against the installation.

MurmurHash2 was created by Austin Appleby; the
[original source](https://github.com/aappleby/smhasher/blob/master/src/MurmurHash2.cpp)
explicitly places the algorithm implementation in the public domain. This
plugin implements the 32-bit little-endian rule with a known-size incremental
wrapper and a plugin-owned Numba numeric kernel. No game implementation is JIT
compiled. The Numba/NumPy/llvmlite versions use the same pinned project extras
as the existing native image decoders.

[VNTranslationTools](https://github.com/arcusmaximus/VNTranslationTools) supplied
additional primary YBN notes; its older writer was not reused for the different
555 operand semantics.
