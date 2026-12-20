# RPYC 6.x: source facts and bounded symbolic editing gate

> Documentation review: 27 October 2026. This is a dated format-facts and
> qualification record. Earlier source pins, observations and test results
> retain their original dates and limits; this prose review neither repeats
> native-game checks nor grants rights over referenced code or assets.

Source review: 2026-10-22. This is a separate scope from the earlier RPA image
profiles and source-only RPY editor. It does not certify runtime behavior,
decompile RPYC to RPY, compile Python, or authorize redistribution of game text.
No upstream implementation, unrpyc implementation, game classes or legacy plugin
is copied, adapted, imported or executed.

## Exact primary sources and notices

The locally witnessed engine versions select these author commits:

| Version | Pinned primary files | Per-file notice checked |
|---|---|---|
| 6.16.5.525 | [script.py](https://github.com/renpy/renpy/blob/4967862763b6e78e4fd76f529fa609a4bc8d7041/renpy/script.py), [ast.py](https://github.com/renpy/renpy/blob/4967862763b6e78e4fd76f529fa609a4bc8d7041/renpy/ast.py), [init](https://github.com/renpy/renpy/blob/4967862763b6e78e4fd76f529fa609a4bc8d7041/renpy/__init__.py) | Full MIT header, Tom Rothamel 2004–2013, in each file. |
| 6.99.12.4.2187 | [script.py](https://github.com/renpy/renpy/blob/e60f170f7f5c152b4f656b5fe94ccc7ed4b2c3d2/renpy/script.py), [ast.py](https://github.com/renpy/renpy/blob/e60f170f7f5c152b4f656b5fe94ccc7ed4b2c3d2/renpy/ast.py), [substitutions.py](https://github.com/renpy/renpy/blob/e60f170f7f5c152b4f656b5fe94ccc7ed4b2c3d2/renpy/substitutions.py), [textsupport.pyx](https://github.com/renpy/renpy/blob/e60f170f7f5c152b4f656b5fe94ccc7ed4b2c3d2/renpy/text/textsupport.pyx) | Full MIT header, Tom Rothamel 2004–2017, in each file. |

Tag dereferences and local literal version witnesses are recorded in
[GRY3_SOURCE_GATES.md](../../../docs/development/game-plugin-rewrite/GRY3_SOURCE_GATES.md). MIT covers these sources; it does
not confer rights to game dialogue or establish every game-specific transform.

Protocol grammar is checked against PSF's CPython 2.7.18 commit
`8d21aa21f2cbc6d50aab3f420bb23be1d081dac4`,
[pickletools.py](https://github.com/python/cpython/blob/8d21aa21f2cbc6d50aab3f420bb23be1d081dac4/Lib/pickletools.py),
[pickle.py](https://github.com/python/cpython/blob/8d21aa21f2cbc6d50aab3f420bb23be1d081dac4/Lib/pickle.py)
and [LICENSE](https://github.com/python/cpython/blob/8d21aa21f2cbc6d50aab3f420bb23be1d081dac4/LICENSE).
The files have no additional per-file license; the root carries PSF v2 and
historical notices. These are format references, not adopted implementation.
Standard zlib framing/checksum is specified by
[RFC 1950](https://www.rfc-editor.org/rfc/rfc1950).

## Outer framing and loading consequences

In 6.16.5, the author writes protocol-2 `(metadata, statements)`, compresses it
as ordinary zlib, and appends a 16-byte digest of the original RPY source.
The compiled loader directly decompresses this representation. Metadata carries
`version` and `key`; the engine checks a configured lock and cross-file key
consistency. The normal unlocked marker is `unlocked`; this scope refuses other
key values without trying to discover, change, remove or bypass a lock.
The ordinary engine script-version integer is 5003000. Python bytecode caches
are separate and remain opaque; their marshal path is never used here.

In 6.99.12.4, the author writes `RENPY RPC2` (10 bytes), then three native
32-bit triples `(slot, start, compressed_length)`. Its Windows little-endian
branch writes slots 1 and 2 plus a zero terminator. Each slot is ordinary zlib
of a protocol-2 pair. Slot 1 precedes static translation restructuring; slot 2
follows it. The loader prefers slot 2, then falls back to slot 1. The final
16 bytes retain the original-source digest. A legacy non-RPC2 zlib branch
still exists, but it is not silently selected by an RPC2-specific variant.

A narrow writer may replace only the active, validated slot. It must preserve
the inactive slot verbatim, preserve the source-digest trailer as provenance,
and update explicit slot lengths/offsets after growth. It must not claim the
trailer authenticates the edited compiled graph or regenerate source code.
Unknown slot layouts, overlap, unclassified padding, extra compression streams,
missing trailers and unsupported transforms require an explicit refusal.

## Object and text projection

Both pinned AST files store `Say.what` separately from `who`, attributes,
expressions and control-flow metadata. `Menu.items` contains triples of caption,
condition and block. `TranslateString.new` is the replacement text; its `old`
anchor and language identity must remain unchanged. Slot-state dictionaries are
part of the serialized object records. `next`, labels, filenames, line numbers,
Python sources, expressions and opaque class state are not translation fields.

Pickle protocol 2 includes binary primitives, containers, memo references and
symbolic class/construction/state instructions. The real deserializer resolves
GLOBAL, calls constructors/reducers and applies BUILD. An independent parser
can instead retain their identifiers, arguments and state as inert data nodes.
It must never call them. Memo identity and cycles are graph properties, not
permission to flatten or reconstruct arbitrary runtime objects.

The planned writer retains the original instruction stream and changes only
proven Unicode literal instructions used exclusively by qualified text fields.
Shared scalar references require a single consistent edit; aliases into opaque
fields, anchors or expressions make that scalar read-only. Unknown record
classes stay symbolic and unchanged. Stable keys use literal-node ordinals,
not byte offsets, so growth and deliberately empty targets do not renumber later
units. Changed output must reparse and preserve every other instruction byte.

Tags, interpolation, doubled delimiters, literal percent signs, narrowly recognized `%(identifier)s` placeholders and U+200B zero-width spaces remain raw protected tokens.
The primary tokenizer distinguishes `{...}`/`{{`, and the formatter uses
square-bracket fields with nesting. This scope does not evaluate their contents
or infer an expression grammar. Unsupported/malformed control syntax remains
readable with an explicit read-only diagnostic. Targets cannot insert, remove,
reorder or change protected tokens; blanking retains existing tokens.

## Implementation and qualification gate

This document was written **before** the independent implementation. Initial
admission is bounded protocol 2, known outer framing, ordinary zlib with exact
EOF/checksum, and unlocked metadata. Bounded stacks, marks, memo IDs, nodes,
edges, literal sizes, operations and decompressed bytes are required. Extension
registries, persistent IDs and newer protocol opcodes are refused. No
`pickle.loads`, `Unpickler`, `marshal`, `eval`, compilation, game import or game
execution is permitted.

First use owned synthetic fixtures for symbolic GLOBAL/NEWOBJ/REDUCE/BUILD,
memo aliases/cycles, text-only edits/growth/empty targets, malformed bounds,
compression failures, cancellation and forged snapshots. Only after those pass,
selected local game RPYC may be read through the qualified Python2 RPA reader
or directly from the game directory, in RAM. Reports persist counts/digests and
refusals, never original strings, original names or asset fixtures. Broader
coverage, native package profiles and runtime claims require separate proof.

## Implemented subset and frozen qualification

The independent `CompiledRpycLiterals` adapter is Format API 1,
`vn_renpy_container:rpyc` version `1.0.0`. Config contains exactly `variant`:
`rpyc-6.16.5.525-unlocked-literals-v1` or
`rpyc-6.99.12.4.2187-unlocked-literals-v1`. Registration and public profile composition were separate host work at
that checkpoint. Current package 1.3.0 registers this adapter; the separate
DDLC and Katawa localization packages provide explicit versioned profiles.

The local symbolic grammar bounds raw/decompressed input to 64 MiB, each
literal to 1 MiB, nodes to 510,000, memo IDs/stack to 500,000, edges to 2,000,000,
instructions to 4,000,000 and nested marks to 1,024. Host SDK limits also apply.
There is no persistent cross-file graph cache. A local classification cache
visits a shared dictionary once per known class, retaining object-specific
ownership checks. Known structural roles are explicit for Label, Init, While,
If, Menu, Translate, Say and TranslateString; TranslateBlock is added only for
6.99. Unknown classes and their state stay opaque. Constructor arguments,
conditions, nonstructural attributes and aliases of complete containers/objects
taint their text descendants as read-only.

Twenty-one owned tests pass, including 500 deterministic mutations, deliberate
blanking with stable later keys, protected-token changes, symbolic reducers,
cycles/aliases, forged private snapshot fields, compression failures and
cancellation. The shared-map regression traps a second full iteration instead
of relying on timing. Independent review covered the format/snapshot/taint
logic and the final cache-only delta. Ruff passes.

The following table is the original baseline, before support for the protected `%%`, `%(identifier)s` and U+200B tokens. A subsequent local rescan found no read-only projected literals across the 11 selected Katawa source variants and the selected DDLC RPYC files; that does not cover dynamic text or imply runtime compatibility.

Qualification reports are private under
`.artifacts/game-plugin-rewrite-gry3-extended-20261022/rpyc/`; no original text,
character values or asset files were persisted. Counts below are projected
literal units, not unique dialogue events or a claim about every runtime string.
Zero-unit files still have valid compiled structures and are not corruption.

| Local selection | RPYC files / zero-unit files | Readable | Editable | Read-only |
|---|---:|---:|---:|---:|
| DDLC, packed scripts | 35 / 13 | 10,855 | 10,854 | 1 |
| Katawa, unsuffixed loose selection used for the English recipe | 32 / 10 | 31,042 | 31,040 | 2 |
| Katawa, loose ES filename selector | 23 / 1 | 31,385 | 31,383 | 2 |
| Katawa, loose FR filename selector | 23 / 1 | 31,086 | 31,084 | 2 |
| Katawa, loose JP filename selector | 23 / 1 | 31,471 | 31,471 | 0 |
| Katawa, eight packed language selections together | 163 / 9 | 218,494 | 216,197 | 2,297 |
| All alternate selections together | 299 / 35 | 354,333 | 352,029 | 2,304 |

All observed read-only units are in the unsupported-controls category; no
observed unit required the opaque-alias refusal. Those protections remain
covered by owned adversarial fixtures. Alternate languages are separate recipe
components; these totals must not be presented as one English script.

The evidence deliberately distinguishes two own code snapshots:

- Reviewed baseline `compiled.py` SHA-256
  `8440b7b922e677ec87712133929aec744b5ecd8a2fb67140b71ee62d032571d1`:
  all 299 files accepted; exact empty/equal no-op for all; 1,194.113 seconds.
  Per-source physical SHA/stat and per-member raw SHA were checked.
- Final cache-only version SHA-256
  `7f0a70df274f36c7b00bfe6a88ed0ce25e93bc80affc2f8578cb21165f4e6227`:
  fresh exact projection equivalence for all 299 files, zero differences.
  The comparison includes every document field and primitive type, private
  spans/flags, diagnostics, units, raw bytes and source bindings. The own
  hash-pinned baseline is QA history, not an external implementation. The full
  299-file empty/equal run was **not repeated** on this final snapshot.
- Final-version public `FormatRegistry` dispatch independently passed empty/
  equal no-op and actual growing edits for both dialects: 81,336 to 88,635 bytes
  for RPC2, and 102,017 to 108,179 bytes for legacy. The English loose-file
  proof also grew 97,832 to 104,142 bytes and accepted an intentional blank
  target, preserving controls and every later key. Unselected instruction bytes,
  inactive slot and source-digest trailer remained exact. Full source hashes and
  file identity stayed unchanged. These were RAM format-dispatch proofs, not a
  full workspace import or game execution.

The private reports `all-rpyc-proof.json`,
`projection-equivalence-20-to-21.json`, `frozen-growing-writer-proof.json` and
`english-loose-writer-proof.json` retain these separate witnesses. Metadata-only
proposed profiles and component counts are private drafts: 264 text-bearing
file bindings, 46 preserved container members, zero ambiguous/unmatched
bindings across all inventoried components. One of those preserved members is
in a zero-text-only archive that has no proposed dialogue profile. Thirteen
DDLC zero-unit RPYC and the seven other packed members stay
passthrough; zero-unit loose files are not required. Existing image profiles
were not modified. The host owner may compose qualified images with one
explicit language selection. No lock/custom transform, Python-body string
translation, speaker rewrite, decompilation, compilation or runtime acceptance
is claimed.
