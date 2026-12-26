# XP3 inventory name framing

The original engine reader at
[`krkrz/krkrz` commit `fd5c4baa6a2ef5978db1bd043634351f48667daf`](https://github.com/krkrz/krkrz/blob/fd5c4baa6a2ef5978db1bd043634351f48667daf/base/XP3Archive.cpp)
reads a 16-bit name length from `info` byte 20, followed by exactly that many
UTF-16 code units from byte 22. It does not interpret remaining `info` bytes.
The [header at that commit](https://github.com/krkrz/krkrz/blob/fd5c4baa6a2ef5978db1bd043634351f48667daf/base/XP3Archive.h)
defines protected-member bit `1 << 31` separately from raw/zlib encodings.

The engine [license](https://github.com/krkrz/krkrz/blob/fd5c4baa6a2ef5978db1bd043634351f48667daf/LICENSE)
has BSD-style engine terms and separate bundled-library notices. These sources
supply facts only. No upstream implementation is copied or translated here;
this existing independent component retains its own MIT license.

`metadata_summary()` recognizes a declared UTF-16 name followed by exactly one
literal zero code unit. This narrow inventory rule allows the diagnostic to
count protection flags when such a terminator is present. It never reads member
payloads or returns an editable index, and reports neither names nor content.
Foreign, truncated, nonterminal or repeated trailing code units are refused.

The original [KiriKiri 2 writer](https://github.com/krkrz/krkr2/blob/dec49af97e174d31059c3ccd7efc700ba3c6b788/kirikiri2/trunk/kirikiri2/src/tools/win32/krdevui/RelSettingsUnit.cpp#L1224-L1283)
emits the declared name without a terminator. The [KiriKiri Z reader](https://github.com/krkrz/krkrz/blob/fd5c4baa6a2ef5978db1bd043634351f48667daf/base/XP3Archive.cpp#L449-L508)
reads only those declared units. The two opt-in terminated variants preserve
the observed extra zero unit independently of that length. The older variants
reject it. Each segment still occupies 28 bytes and both logical and stored
size totals must agree with the directory.

The [writer's warning record](https://github.com/krkrz/krkr2/blob/dec49af97e174d31059c3ccd7efc700ba3c6b788/kirikiri2/trunk/kirikiri2/src/tools/win32/krdevui/RelSettingsUnit.cpp#L863-L896)
has a 157-byte segment and matching declared sizes. Some local releases
declare 910 bytes instead. The reference does not validate that discrepancy.
The scanner reports incompatible entries and never drops, renames or repairs
them. No filters or game code are involved. A flag alone cannot establish
whether data was transformed.

KiriKiri 2 revision `dec49af97e174d31059c3ccd7efc700ba3c6b788` has
[KiriKiri terms or GPL](https://github.com/krkrz/krkr2/blob/dec49af97e174d31059c3ccd7efc700ba3c6b788/kirikiri2/trunk/license.txt).
Only format facts were used. No code was copied. The wire codec remains
`vn_kirikiri:xp3` version `1.0.0`.

## Literal KAG speaker names

The optional `kag-nm-literal-v1` variant reads the literal `t` attribute
of an `nm` tag in accessible scenario text. The `s` attribute identifies
audio. It cannot establish the speaker's name. See the [G-senjou macro
notes](https://github.com/maxkagamine/Serifu.org/blob/5fa87131cfb9511cdc9c8d25c3b15233b898f2fb/Serifu.Importer.Generic/README.md#L57-L69)
in Serifu.org (AGPL-3.0). Only format observations were used. Tests use
synthetic scripts. Archive compatibility with the Steam release remains
unverified.

## Separate language archives

The three localized layouts in `locale_xp3.py` require exact file sizes,
directory signatures and SHA-256 values for each selected stock archive.
The first record is a fixed producer notice. It remains opaque and is
never handed to the filesystem or exposed as a member key. All editable
entries use ordinary raw or zlib segments with native checksums. Reopening
an export verifies the complete stock prefix with its original directory
pointer, the appended data in record order, the new directory chain and
the semantics of every replacement. Always generate exports from stock.

The [KiriKiri 2 writer](https://github.com/krkrz/krkr2/blob/dec49af97e174d31059c3ccd7efc700ba3c6b788/kirikiri2/trunk/kirikiri2/src/tools/win32/krdevui/RelSettingsUnit.cpp#L869-L900)
stores the notice with consistent sizes. The [engine reader](https://github.com/krkrz/krkrz/blob/fd5c4baa6a2ef5978db1bd043634351f48667daf/base/XP3Archive.cpp#L443-L508)
describes segments separately from member totals. An ordinary file with
inconsistent sizes is rejected. Some plain NUL-terminated archives carry an eight-byte
[`time` field](https://github.com/awaken1ng/krkr-xp3/blob/544f66e52056b849502da0830d9eafd8007709d7/structs/file_entry.py#L45-L60).
The generic timed reader requires a uniform time/adlr/segm/info layout.
Unflagged entries may store the counted UTF-16 name alone or append a
single uncounted NUL. The convention must be consistent across entries.
The timed variant is covered by synthetic round trips. It does not relax
the checks for flagged entries. An unreadable patch next to a readable
base archive blocks automatic selection because its overrides are unknown.

## Authoring notice and tagged directories

The scanner recognizes a second authoring layout. A fixed record declares
910 bytes and references 157 bytes inside the 910-byte literal at byte 40.
The pinned record includes the Adler-32 of the entire literal. Both the
literal and the record are checked by SHA-256. The diagnostic reader
checks the other records, segment ranges and optional timestamps. It only
reports counts and an allowlisted tag. It never uses an opaque auxiliary
field as a path or a command. Hxv4, hnfn, sen:, yuzu and eliF extensions
are diagnostic only. File denotes an ordinary top-level record layout.

For an ordinary File directory, the standard-notice-plain-v1 reader keeps
the exact notice bytes outside the editable entries. Every remaining entry
must pass the bounded plain-file checks, including entries without a flag.
The reader checks the file format, segment sizes and Adler-32 before
offering an import. If the archive exceeds the limits or contains another
unsupported format, a limited check of scenario checksums can explain a
failure but cannot enable import. No content filters are applied.

## Marco & The Galaxy Dragon

Only the measured stock files can grant access through the extended
layout. The first record and an untimed INI in the base are preserved.
The two large WMV entries in others.xp3 remain opaque. The scanner
offers the updated scenario set in patch.xp3. These scenes duplicate
the logical identifiers in data.xp3 and add a French text track. This
selection does not establish runtime priority or signature acceptance.

The SCN reader accepts bounded PSB v3 data with zero flags, a checked
header and empty resource tables. Only explicit text cells and selections
in one requested language are edited. Independently named dialogue cells
can point at the same string, including a string used in a command.
An edit splits the relevant reference and the writer rechecks the tree.
Linked literal percent fields are synchronized. A Japanese annotated
line exposes only its common text suffix. A display name can be absent.
Chorus, ambiguous and conflicting voice metadata cannot supply one.

The PIMG variant validates separate PSB v3 chunk tables and direct TLG5
references. Only independent slots appear as frames. Rebuilding keeps
four-byte alignment, updates the header checksum and verifies unedited
blocks byte for byte. Shared slots and zero-bounds placeholders are
preserved. The [TLG reader](https://github.com/krkrz/krkrz/blob/fd5c4baa6a2ef5978db1bd043634351f48667daf/visual/LoadTLG.cpp)
in KiriKiri Z (BSD-style terms) documents the underlying image format.
JPEG edits retain the original marker list, geometry and colour transform.
The single-frame writer excludes the vertical atlas and oversized metadata.

The [PSB layout reference](https://github.com/UlyssesWu/FreeMote/blob/d87be1f3b8458c81822825fd6d56123d4df860b4/FreeMote.Psb/Psb.cs)
was consulted for format facts (FreeMote, CC BY-NC-SA 4.0).
The implementation is independent. No third-party code or game assets
from these references are bundled.

## Offline review of matching image pairs

The simplified Chinese editions of The House in Fata Morgana and A Requiem
for Innocence contain six and twenty identical artwork pairs respectively
whose runtime use is unresolved. A separate local review tool can update
both files together. The normal scanner leaves these pairs alone.

1. Run `python tools/xp3_morgana_duplicates.py morgana GAME EMPTY_DIR` or
   use `requiem` as the title. Choose a separate existing output directory.
2. Review the PNGs in the new directory. Put only approved PNGs into
   a separate edits directory, retaining the file names and dimensions.
   An RGB original requires opaque pixels. JPEG originals remain lossy.
3. Export your simplified Chinese project with artwork. Keep the two
   XP3 files together, separate from the game and the edits.
4. Repeat step 1 with `--project EXPORT --edits EDITS --confirm-shared`.
   Only a fresh export from the same original files can be merged.
   Changes to the shared archive can affect other languages.
   The combined volume of prior and new edits is limited to 128 MiB
   per archive. Never use these review copies to replace your originals.

The code checks the full original hashes, replays the prior project,
requires identical bytes in both copies, preserves metadata and reopens
both outputs. No runtime precedence or game acceptance is asserted.
