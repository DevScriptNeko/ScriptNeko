# Independent LUCA PAK transport

> Documentation review: 27 October 2026. The manifest and versioned local
> codec/profile definitions describe the installed contract. SDK versions
> named below are package minimums or the historical qualification baseline.
> Earlier local-file counts, timings and test results retain their original
> recorded scope; this review did not rerun games or native asset checks.
> File compatibility does not establish runtime behavior or redistribution rights.

## Current package 1.2.0 — qualified inner formats

Package 1.2.0 registers `vn_luca:cz`1.0.0 and `vn_luca:script`1.0.0, besides
the existing `vn_luca:pak`1.1.0. This still does **not** claim complete native
import/export of Summer. Independent source/proof details:
`docs/development/game-plugin-rewrite/SUMMER_POCKETS_INNER_SOURCE_FACTS.md`.

SCRIPT requires exactly
`{"variant":"luca-script-steam-literals-fixed-v1","language":"en"}`,
or language `jp`/`cn`. All 421 recognized bytecode members passed no-op,
equal output and owned literal edits in each language. EN projects97,252
fields, including 501 marker-containing fields which remain read-only.
Changed literals must preserve encoded byte length. No guessed controls,
inferred speakers, growing records or cross-file relocation are implemented.
Six other source members remain opaque; they are not called corrupt scripts.

CZ requires exactly `{"variant":"cz0-v1"}` / `cz1-v1` / `cz3-v1` / `cz4-v1`.
Indexed8 and RGBA32 are explicit supported depths; CZ4 requires 32. The
separate `cz0-indexed8-tag248-v1` and `cz1-indexed8-tag248-v1` require the
literal 248 tag, checked headers and the original black/white alpha palette.
That palette stays byte exact, and only its existing exact colors can be
written. No arbitrary depth clamping is performed. `cz0-summer-rb-v1` is an
explicit union of these qualified CZ0 shapes, for the fingerprinted mixed
MOVCG source; it does not admit other magic or depths.

Changed images preserve native canvas dimensions and header bytes. Empty
and same-pixel replacements keep original compressed bytes. Large supported
canvases use stable SDK views; native limits still apply. All 190 observed
tag248 images passed public no-op and changed-pixel proofs in RAM; other
native proof sets and the full decode census are reported separately. No
original resource, font, image or dialogue is included in this package.

Outer PAK metadata dependencies remain separate. Successful CZ encoding
does not authorize writing a container with unknown descriptor dependencies.

`vn_luca:pak-descriptor-view`1.0.0 supplies checked raw reads for the qualified
N1..4, flags 6/7 descriptor layouts, including optional 12 and the seven-byte
label. Exact configuration is
`{"variant":"luca-pak-descriptor-view-v1","name_encoding":"utf-8"}`.
It is **read-only**, and native export is rejected before output. Every
operation reads fresh bounded metadata; a two-entry cache of private
primitive facts has a shared 32 MiB metadata budget and never keeps public
snapshots. Strict checks include SDK hidden lookup/order and exact numeric
types; member copies bind private offset/length/checksum and original metadata.
The measured 6045-member metadata check fell from 820 ms to 20.5 ms (about forty times);
this is not a claim that complete image import is40 x faster.

The companion inert profile package offers partial native export for 421
recognized SCRIPT files plus 308 MOVCG images, and a separate full qualified
CZ/SCRIPT preview using this read-only transport. The complete disjoint
decode census covers 10,847/10,847 recognized images; this does not certify
full real host import, all native archive writers or game runtime. Current
scope: `docs/development/game-plugin-rewrite/SUMMER_POCKETS_CURRENT_STATUS.md`.

## Historical package 1.1.0 / archive codec 1.1.0 checkpoint

The archive codec remains available in package 1.2.0. Statements in this section
about missing inner formats describe the earlier 1.1.0 checkpoint, before the
CZ/SCRIPT and separate preview implementations above.

Two explicit configurations of `vn_luca:pak` are supported, with exactly
`variant` and `name_encoding` (`utf-8`):

- `luca-pak-clear-v1`: the original zero-descriptor layout described below.
- `luca-pak-xxh64-v1`: **one** descriptor `(11,8,pointer)`, observed flag byte
  **6**, zero subdirectory/reserved words, block size 4/2048. Directory starts
  at 44; strict UTF-8 NUL names immediately follow it, then one LE64
  XXH64(seed0) per directory record. Its block-aligned end must equal the
  data boundary. The narrow layout is qualified on PARAM/SCRIPT from the
  locally supplied Summer Pockets REFLECTION BLUE1.4.2.1 selection.

There is no fallback, masked flag acceptance or support for other descriptor
types/optional 12-byte tables. Byte32 is the descriptor count and byte33 is
flags in the new layout. The meaning of bit0x04 outside this selected layout
remains unresolved. At that checkpoint, no inner script or CZ codec, editable Summer profile or
full-game import/export was claimed. Default disabled, minSDK 2.20.0.

Inspection reads bounded metadata only. Member reads verify the exact raw
bytes. Checksum-variant rebuild verifies **all** source members before output
and verifies the actual bytes copied. Changed raw members append at block
alignment; only their directory offset/length and checksum slot change.
Names, order, gaps, original bodies, unselected metadata and trailing bytes
are preserved. No-op/equal output is byte exact.
Native empty placeholders use offset/length/checksum0, not
XXH64(empty); this rule is established by the selection's single empty record.
Nonzero unknown padding blocks changed rebuilding. Failed
or cancelled output remains disposable; it must not replace the original.

Own `checksum.py` implements the fixed public seed-zero algorithm from
[the author's specification](https://github.com/Cyan4973/xxHash/blob/d9dfb8203cd67c576f1d46965ef5c0e48582196d/doc/xxhash_spec.md).
Its own permissive document notice and the library's separate BSD-2-Clause
license were checked. No upstream implementation or dependency is included.
Incremental state retains at most31 input bytes. Official numeric vectors
and own synthetic inputs test stripe boundaries and incremental behavior.

The descriptor framing was independently checked against morkt's
[ArcPAK.cs](https://github.com/morkt/GARbro/blob/b09ee4570ccb1daf6ac56710ee8934dc0b8baeb0/ArcFormats/Key/ArcPAK.cs)
(its own MIT 2018 notice, no code adopted). The type11/8 dependency itself was
established by exact raw-payload comparisons6/6 PARAM and 427/427 SCRIPT,
reviewed independently. The subsequent full18-archive stream scan confirms
56,232/56,232 nonempty raw members and one zero empty placeholder. This
does not qualify unknown descriptor types for writing.
Local digest-only tests verify exact no-op, two raw
replacements per archive, all 433 reopened checksums and unchanged sources.
An additional real 2048-byte-block container proof verifies41 reread members,
an aligned owned replacement and unchanged empty placeholder. Sources remain
unchanged. Those synthetic replacements are **not** valid translated scripts or game
runtime certification. Details:
`docs/development/game-plugin-rewrite/SUMMER_POCKETS_METADATA_RESEARCH.md`.

## Historical clear-v1 scope and package 1.0.1 hardening

`vn_luca:pak` uses public SDK streams and explicit configuration
`{"variant":"luca-pak-clear-v1","name_encoding":"utf-8"}`. It supports only
flags 0/0x200, zero subdirectory/reserved header words, block sizes 4/2048 and
the independently checked single extra-word layout. Other flags fail explicitly.
These accepted word values select the zero-descriptor layout only. Newer
headers can use byte 32 as a descriptor count and byte 33 for flags; accepting
them by masking the remaining bytes would be incorrect.
Names are strict UTF-8, or stable native-ID labels for unnamed entries. Original
name bytes, table order, metadata/padding and old payload offsets are retained.
Overlapping/aliased payloads are rejected. No-op output is byte exact; edited
raw data is appended with block alignment. Unknown nonzero trailing metadata
blocks changed rebuilding rather than guessing its dependencies.

Format facts were reviewed in G2's [lbee-utils mirror](https://github.com/G2-Games/lbee-utils/tree/69a238702a83690a4da53fb8611206b496fdd150),
specifically `luca_pak/src/header.rs`, `entry.rs` and `lib.rs`, after its own Cargo
GPL-3.0-or-later declaration and LICENSE were checked. The mirror identifies
Codeberg as canonical; the original review could not reach that host. A later
2026-10-22 source-only check reached the canonical repository and confirmed the
same commit. No GPL code,
old ScriptNeko implementation or asset is copied or translated into this plugin.
Header arithmetic was independently checked against local metadata only.

The clear outer reader performs no XOR. At this historical clear-v1 gate,
possible inner script transformations were unassessed and not implemented. CZ image provenance includes declared
LuckSystem derivation and historical GARbro derivation; its full chain was not
verified at that gate, so that historical package included no CZ decoder.
The independently qualified later CZ scope is described in the current section above. No LB_repack file, original SCRIPT.PAK,
logo or repository image fixture was downloaded. Inner members remain opaque;
no editable game profile is claimed. Inputs belong to the host and must remain
immutable: index/size and replacement changes are checked, but the format has
no documented payload checksum for detecting same-size content mutation.

Package 1.0.1 hardens the stream/snapshot contract without changing codec
version 1.0.0 or its explicit variant. Every operation canonically reinspects
only bounded metadata and compares all derived fields, including SDK fields
with `compare=False` and exact numeric types. Output must be a separate,
seekable empty binary stream positioned at zero; native handles identifying
the same file are refused before writing. Replacement streams must not alias
source or output. Equal replacement digests are captured during
the actual equality comparison and rechecked before and after copying, so a
mutating equal target cannot be silently dropped. Empty replacements still
require binary streams. Cancellation diagnostics propagate unchanged.

At the initial metadata-only gate, the newly supplied Summer Pockets REFLECTION BLUE selection (PE version
1.4.2.1) has nonzero descriptor counts in every one of its 18 non-font PAKs.
It is outside this codec's selected clear variant. Bounded private metadata
checks establish directory extents, not the meaning of the additional tables;
no descriptor variant, payload transform or editable Summer game profile is
registered at that stage. Package 1.1.0 adds the narrow variant above. See the separate source gate in
`docs/development/game-plugin-rewrite/SUMMER_POCKETS_SOURCE_GATE.md`.

## Voice-linked Steam editions

The current provider adds variable-length English story projection for the pinned LOOPERS, Kanon and LUNARiA editions. It reads each title's original voice roster and assigns a speaker only when a message's voice ID resolves to one native roster entry. Local branches, chapter bookmarks and explicit cross-file addresses are relocated together. Unchanged game parameters and source voices remain original.

The corresponding CZ package preserves dimensions, crop data, resource links and archive descriptors. Proven type-10/8 and type-11/8 digest tables use raw XXH64 with seed zero and are updated on export. Entries with unqualified nonzero auxiliary data remain outside editing. Large native graphics can use lossless PNG tiles when a single preview would exceed the host byte limit.

This version is distributed under GPL-3.0-only. The original MIT notice is retained in `REFERENCE-MIT.txt` for the earlier provider components originally released under MIT.

## Kanon chapter titles and Japanese ruby

The opt-in Kanon locale codecs project the native `_varstr` table as 34 titles
for the selected language. The three locale fields retain their native IDs,
and the files presented to the editor use `.kanscript` suffixes only in the
project workspace. Japanese prose can be edited around unchanged ruby base
text and readings. Movie localization is outside the static image profile.

The opcode framing is independently checked against the installed files.
Primary format references are the [Kanon opcode map](https://github.com/wetor/LuckSystem/blob/8146592658f61cd4016464fa67da6348c6bbc3af/data/KANON.txt)
and [Kanon variable bytes](https://github.com/wetor/LuckSystem/blob/8146592658f61cd4016464fa67da6348c6bbc3af/data/KANON.py#L25-L28).

