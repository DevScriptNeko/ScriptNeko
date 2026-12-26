# ScriptNeko KiriKiri — independent rewrite

> Documentation review: 27 October 2026. The manifest and versioned local
> codec/profile definitions describe the installed contract. SDK versions
> named below are package minimums or the historical qualification baseline.
> Earlier local-file counts, timings and test results retain their original
> recorded scope; this review did not rerun games or native asset checks.
> File compatibility does not establish runtime behavior or redistribution rights.

Work in progress. This package has a new namespace, `vn_kirikiri`; it is not a
compatibility alias for the archived implementation. It runs locally and uses
only the public ScriptNeko SDK. No engine or game executable is executed.

## Sources and scope gate

Format facts reviewed on 2026-10-22:

- KAG's official [tag and command-line reference](https://krkrz.github.io/krkr2doc/kag3doc/contents/Tags.html).
- The engine authors' [XP3 reader](https://github.com/krkrz/krkrz/blob/master/base/XP3Archive.cpp)
  and [headers](https://github.com/krkrz/krkrz/blob/master/base/XP3Archive.h),
  with the project's [license](https://github.com/krkrz/krkrz/blob/master/LICENSE)
  checked for provenance. These are references for format facts; their C++ code
  is not included or translated into this package.
- PNG/JPEG handling uses the existing host SDK raster codec and its documented
  limits. No separate third-party decoder is embedded here.

This codec reads ordinary raw and zlib XP3 data. It has no extraction filter,
key handling, EXE reader or runtime hook. Adler-32 checks integrity only.

Existing profiles use `standard-unprotected-v1` for one
index block or `standard-unprotected-chain-v1` for the separately qualified
chained-index representation. The latter retains block order and framing, with
at most 128 blocks and a combined 32 MiB index budget. Cycles, overlapping
blocks and unknown flags fail explicitly; neither variant permits protected
payloads. A separate metadata-summary diagnostic may report protection flags
without reading member bodies. That inventory result does not authorize
decoding or rebuilding protected contents.

The experimental VN scanner can try `standard-flagged-plain-v1` after the
standard reader reports a marked entry. The bit alone does not establish
whether a filter was applied. See the [original reader](https://github.com/krkrz/krkrz/blob/fd5c4baa6a2ef5978db1bd043634351f48667daf/base/XP3Archive.cpp#L450-L484)
and the separate [filter call](https://github.com/krkrz/krkrz/blob/fd5c4baa6a2ef5978db1bd043634351f48667daf/base/XP3Archive.cpp#L990-L1012).

- Only zero and the single bit `0x80000000` are allowed. The new reader requires
  at least one mark, known chunks, canonical names, complete segments and a
  matching size and checksum for every entry. It rechecks bodies on inspection
  even when directory metadata is cached.
- Every marked entry must parse as plain KAG with a display command and
  dialogue, PNG without trailing bytes, or supported TLG5. The scanner
  additionally requires an unambiguous binding for every marked entry.
  An unrecognized marked file disqualifies its archive.
- Bounds are 4096 entries, 128 MiB of stored and expanded member data,
  4 MiB per marked script, 32 MiB per marked image, 4 Mi pixels per image
  and 32 Mi pixels combined. The reader validates replacements before output.
  No-op exports are byte-identical. Edited records preserve the original flags.
- A successful offline trial covers the tested files only. It cannot certify
  engine loading order, in-game rendering or other editions.

The optional SDK batch reader validates the archive index at transaction
boundaries and checks native and decoded bytes of every requested member
before and after consumer callbacks. Consumers receive provisional data until
the complete batch succeeds. The existing single-member API is unchanged.

The metadata summary reports `terminal_nul_name_members` without reading bodies.
The two explicit variants `standard-nul-terminated-v1` and
`standard-flagged-plain-nul-v1` require exactly one UTF-16 NUL after every
declared name and retain it on export. Older variants remain strict. Neither
mixed name framing, unrecognized chunks, embedded NULs nor inconsistent
segment sizes qualify. The marked variant has the same positive content
checks and budgets as `standard-flagged-plain-v1`.

The scanner can also select the existing WEE3 reader for one exact original
English XP3 release whose retained movie exceeds the editable member budget.
Selection requires an exact directory digest and the final plan also requires
the original archive SHA-256. No generic member limit changes.
Pinned engine facts and the scope distinction are in [FORMAT_FACTS.md](FORMAT_FACTS.md).

`kag-text-v1` edits only plain-text spans. Tags, command lines, labels, comments,
TJS code, macros and ignored blocks are retained rather than evaluated or
translated. Encoding is pinned. Brackets are escaped. Replacements cannot create
new commands/lines, change edge spacing or silently drop unencodable characters.
Multiline tags, compiled/transformed scenarios and per-game dialects require
separate reviewed variants. No-op retains identical bytes.

Game JSON profiles and local verification results will be added only after the
actual edition's unprotected metadata and grammar are established. An observed
XP3 signature alone does not certify a game. Native TLG and runtime/font behavior
are not advertised as supported. Source game bytes are never distributed.

The independent `kunado-dictionary` format additionally recognizes one exact,
game-specific static TJS dictionary layout; it never evaluates TJS. Keys and
all noneditable values are preserved, and unknown expressions or extra code
are rejected. Backslash escapes and control-bearing text remain read-only.
This adapter alone does not select a game edition or enforce project language;
those constraints require a separately qualified native package and profile.

Published tests are owned synthetic data: `tests/test_rewrite_kag.py` and
`tests/test_rewrite_xp3.py` in the ScriptNeko repository. Local game checks retain
only summaries and hashes under `.artifacts/`, outside release packages.

## Before publication

Consult the host's `docs/development/game-plugin-rewrite/LEGAL_AND_SOURCES.md`.
Compatibility and a permissive engine license do not grant rights to translate,
modify or publish a game's protected content. The applicable edition/EULA,
possible custom transforms, trade names and distribution permissions remain
separate review points. No blanket legal assurance is made.


## Current guard contracts

Package 1.0.2 preserves the existing XP3/KAG codec version 1.0.0, exact wire
layouts, explicit variants, native limits and protection refusals. It adds no
filter, key, transform, dialect or general game compatibility claim.

Every operation freshly rereads the exact literal header, complete encoded
index chain and current source length under the explicit variant. A bounded
instance-local LRU retains at most **4** primitive metadata proofs and **128 MiB**
of actual retained heap, including storage tuples, encoded-byte keys, names,
segments and all facts. Keys include the exact header/index bytes, length and
variant. Oversize entries are not retained. Cache hits skip repeated directory
parsing, not source metadata reads or public index/record/segment/lookup checks.
Only immutable builtin tuples, bytes, strings, integers, booleans and None are
retained as authority; no caller-accessible dataclass is cached. Reads reconstruct
only a selected private record; rebuilding reconstructs one full private index.
Cancellation remains active during metadata, heap accounting and field checks.

Separate file handles targeting the same ordinary physical file are refused
before writing, including replacement/source and replacement/output aliases.
Outputs must start empty at position zero, and every complete write must advance
by exactly its byte length. Replacement mappings are captured once with bounded
canonical keys. SHA-256 and length bind measured replacement bytes before and
after output, while native metadata retains Adler-32. Every bounded source read
restores its absolute offset after output or cancellation callbacks.

KAG captures original document bytes and identity before configuration callbacks.
Configuration capture admits exactly two known unique keys and bounded exact
string values; target capture admits only unique known span keys and exact
strings within the per-span limit. The sum of changed target character lengths
is bounded before any target control scan or escaping. Native output, encoding
and final-size limits remain enforced; later span deletions can offset an earlier
expansion. Document mutation is refused, and all unchanged source bytes come
from the private reparsed document.

The original MIT notice is retained intact in LICENSE. These new original guard
contributions and their additional owned tests are GPL-3.0-only; the complete
additional license text is also included there. No engine implementation was
copied. New regression fixtures are invented bytes and ordinary temporary files.
Their results establish these guard contracts, not native corpus or runtime
acceptance. Flag 0 and direct checksum-valid samples do not prove absence of a
global extraction filter in the game runtime.

## Edition-specific speaker projections

Package 1.0.3 adds the explicit Chrono Jotter and Seven Days KAG routes and a
separate Kunado English dictionary projection. The Chrono Jotter labels only
text immediately following a qualified native speaker macro. Seven Days
projects literal English spans from one exact bilingual branch and uses the
adjacent native speaker parameter when available. Kunado joins the literal
scenario and message keys with the native speaker identifiers from the same
local archive. Unknown, ambiguous and unqualified sources remain outside
these routes. Original codec IDs, syntax and native archive contracts remain
available. No scenario commands or game code are executed.

The experimental folder scan can pair a known shared XP3 with one
language archive for both Fata Morgana titles and Hashihime. Speaker
labels come from locally defined story macros or literal name tags.
Ambiguous paths and unqualified resources remain outside the editable
projection. Use the original installation as input for each rebuild.
See [format facts](FORMAT_FACTS.md) for directory and payload checks.

The experimental Marco & The Galaxy Dragon scan supports one measured
edition. Select Japanese, English, Simplified Chinese, Traditional Chinese
or French. The scanner checks the updated scenes and eligible images.
It exposes independent PIMG layers while preserving group metadata,
shared images and zero-bounds placeholders. Some Japanese ruby text,
large images and files with conflicting paths remain outside the
editable scope. JPEG changes use lossy re-encoding. File-level round trips
do not establish runtime compatibility. Keep the original signed archives
and signature files intact. Exports are for offline review.

For other editions, recognizing an XP3 directory or an authoring notice
alone never enables editing. TLG5 decoding uses NumPy when available
and has a pure Python fallback.
