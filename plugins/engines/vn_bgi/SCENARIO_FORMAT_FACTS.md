# DSC1 and V1 literal-message format facts

New original implementation: GPL-3.0-only; no external implementation, original
game script, key or binary is copied or distributed. Prior source exposure and
private local research receipts are recorded outside published source collection.
This is independent implementation from facts, not a formal clean-room claim.

## Primary references

- [GARbro ArcBGI.cs](https://github.com/morkt/GARbro/blob/9d13e023a2116fb04f5295ddd9c8b0d5568508b5/ArcFormats/Ethornell/ArcBGI.cs),
  commit `9d13e023a2116fb04f5295ddd9c8b0d5568508b5`, per-file MIT,
  morkt 2014–2015; SHA-256
  `574d48ef43779dad3170c3de936720cfda608f7b0c7b998b349045baea029f0b`.
  Reviewed header fields, represented Huffman code lengths and ordinary LZ
  distances/lengths. No decoder implementation is incorporated.
- [VNTranslationTools](https://github.com/arcusmaximus/VNTranslationTools/tree/36fbe909d02f2e9bb187443e03e2df595f56bfec),
  commit `36fbe909d02f2e9bb187443e03e2df595f56bfec`, MIT: the Ethornell V1
  disassembler and script definitions establish numeric instruction arities,
  relative operands and message roles. The plugin contains a separately authored
  closed subset of observed numeric framing facts, not that disassembler.

An unlicensed alternate Kaitai schema was inspected during research and differs
in its claimed inner header. It was not copied, adapted or used as the admitted
grammar. Exact local V1 samples follow the independently validated header/code
boundary and fail on unknown variants instead of applying that schema's guess.

## Compression function gate

DSC1 has an exact 16-byte signature, a 32-byte header and 512 represented Huffman
code-length bytes. The entire deterministic seed is in that header; the other
recurrence constant comes from the literal format signature. Only the code-length
table uses this representation. The body consists of ordinary MSB-first Huffman
literals and overlapping LZ copies. No external secret, credential, executable,
activation, authentication or access filter is consulted. BSE is a different
unsupported path.

The admitted role is self-contained compression metadata representation. This
does not establish permission for other protection layers, game modification or
asset/translation publication, or provide a blanket legal conclusion. The
project's Polish/EU legal and provenance policy remains applicable.

The helper enforces complete prefix trees of depth at most 32, exact token and
expanded counts, valid prior-history distances, bounded output and zero trailing
padding. A changed writer emits literal symbols only, retains seed/opaque fields
and updates only the documented counts. Empty/equal output is byte identical.

## Text and native reconstruction

The scenario adapter accepts only exact V1 magic, a bounded zero-aligned import
header, its closed 234-opcode set and valid typed relative code/string addresses.
No instruction is executed. CP932 is explicit and strict. Unknown opcodes,
unrepresentable target characters and markup/control-bearing message literals
are refused or left opaque as described in the engine README.

Each editable message is identified by its unchanged call offset. It must have
an immediate literal-string push and no branch entering the call without that
push. Rendering appends a new terminated native string and patches only that
push's verified address. Original strings, aliases from other text roles, names,
commands and unknown old data stay byte preserved. Reparse checks exact message
identities and requested text after every changed render.

A plain literal name immediately before the message push may supply read-only
speaker context only when both pushes are adjacent and no code target enters at
the message push or call. Variable, missing, blank or control-bearing names do
not acquire guessed context. The original name bytes and operand stay unchanged.

## Explicit opaque terminal suffix variants

`bgi1-literal0140-cp932-suffix-v1` and
`bgi1-literal0140-cp932-opaque-suffix-v1` retain the same verified native message
operand, pointer and opcode grammar. The latter also keeps the existing
opaque-source treatment of undecodable string-pool entries.

These variants additionally admit an already-plain CP932 message prefix followed
solely by a nonempty terminal sequence of ASCII spaces and `<` bytes, including
at least one `<` and at most 4,096 suffix characters. The full original suffix,
plus original surrounding whitespace, is immutable native data. It is not
interpreted as a glyph, markup operation or argument. Nothing following an
inline `<` is guessed to be prose. A prefix containing another unknown control,
an empty prefix, a nonterminal marker or an excessive suffix remains opaque.

Only the plain prefix is a translation unit. Rendering reuses the existing
append-only string writer and patches its one previously verified message-push
operand. The complete original string pool and code remain unchanged except
those selected pointer fields. Target text still rejects markup/control bytes
and must be representable in strict CP932. Original suffixes are neither
translated nor accepted from target text. Reparsing verifies message identities,
speaker context and exact retained suffixes. The two legacy variants keep their
original strict whole-message admission rules.

## Explicit native-separator literal runs

The separate `vn_bgi:scenario1-literal-runs` adapter uses
`bgi1-literal0140-cp932-separated-v1` or its
`bgi1-literal0140-cp932-opaque-separated-v1` source-pool counterpart. It retains
the qualified V1 instruction framing, message roles, CP932 representation and
all previously admitted plain/prefix units. The legacy adapter is unchanged.

Additional source messages must contain only plain prose and a closed set of
native separators: numeric-percent operands (decimal digits followed by `%`
and an end/spacing/punctuation/non-Latin-letter boundary), ampersands surrounded
by ASCII spaces, or the two observed CP932 private-use glyphs U+F8F1/U+E493.
The original numeric digits, markers, private-use glyph bytes and surrounding
ASCII/fullwidth spaces are immutable native data, not target text. These rules
do not assign meanings to the glyphs. The existing terminal `<` suffix can also
remain opaque. Cc characters, undecodable messages, other private-use characters,
printf placeholders and unknown inline tag bodies remain opaque.

Each nonempty plain prose run has a stable message-offset/run-ordinal identity
and the same proven native speaker context. Runs from one message are grouped
before rebuilding: all changed runs produce one appended native string and
one pointer patch, so one fragment cannot overwrite another fragment's edit.
Every retained separator/space and unchanged prose run is copied from its exact
original bytes. Targets are strict plain CP932 and cannot supply controls or
separators. Reparsing requires identical run identities, speaker contexts and
exact requested text; an edit that changes source separator admission is refused.

An explicit opaque-literal variant can continue structural parsing when a
referenced string pool entry is not valid CP932. Those bytes remain untouched
and never supply message or speaker content. This variant does not extend
the admitted instruction set or change encoding for headers or output. The
strict variant still refuses any invalid CP932 reference.

Before projecting text, the adapter bounds the aggregate message and eligible
speaker context to 16 Mi characters (16,777,216), including repeated string aliases.
Names longer than 256 characters do not become speaker context. Target messages
have a separate aggregate 16 Mi-character budget before content validation;
these limits supplement the native input, expanded size and unit-count bounds.

The archive variant transports stored DSC bytes; it does not silently expand
members or change their public sizes. Opaque unselected stored bytes may be
copied for preservation checks without decoding. Selected original/replacement
writer gates remain DSC1-only. Runtime branching, glyph coverage and loader
acceptance still require a separate game-level test.
