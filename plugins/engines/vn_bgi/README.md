# Independent BGI native resources

Version 1.2.0; plugin API 2 / SDK 2.20.0; disabled by default. Enable this engine
and a separate exact-edition game profile. The package uses standard Python and
the public ScriptNeko SDK, including its existing raster helpers. It includes no
game resources, external converter, interpreter, key or executable.

## Versioned contracts

All contracts below use wire version `1.0.0`.

| Contract | Explicit variant | Scope |
| --- | --- | --- |
| `vn_bgi:arc20` | `arc20-raw-v1` | Raw members; known DSC/CBG/BSE wrappers refused |
| `vn_bgi:arc20-cbg1` | `arc20-cbg1-native-v1` | Stored native transport; only CBG1 member replacements |
| `vn_bgi:arc20-dsc1` | `arc20-dsc1-native-v1` | Stored native transport; only DSC1 member replacements |
| `vn_bgi:cbg1` | `cbg1-gray8-bgr24-bgra32-v1` | Fixed-canvas grayscale8/BGR24/BGRA32 images |
| `vn_bgi:scenario1` | `bgi1-literal0140-cp932-v1` | Plain immediate V1 message literals |

Archive configuration also requires explicit `name_encoding` (`cp932` or a
separately proven `utf-8`). Scenario configuration requires `envelope: "dsc1"`
or `envelope: "plain"`; no guessing, alternate script version or codepage fallback
is performed. Image configuration contains only its variant.

The two native archive readers can copy unselected resources as **opaque stored
bytes** for host preservation checks. They do not decode unsupported families.
Their writer checks both the original selected member and replacement against
its exact native family. The original raw variant keeps its stricter reader
gate. BSE and CBG2 decoding, authentication and access-control bypass are absent.

## Editing and preservation

ARC20 indexing reads directory metadata, not bodies. Empty/equal exports are
byte exact. Changed members are appended; the writer updates only their known
offset/length fields, retaining the complete old body, order, raw names, padding
and opaque record bytes. Aliased/overlapping payloads are refused. Canonical
private facts and bounded per-read seeks prevent caller snapshot or callback
changes from redirecting member writes; file-handle aliases are refused.

CBG1 images retain geometry and exact native pixels. Grayscale cannot acquire
colour and nonalpha images cannot acquire transparency. The changed writer uses
documented literal Huffman/RLE representation, which can be larger. Read
[CBG1 facts and boundaries](CBG_FORMAT_FACTS.md) for the admitted compression,
bounded immutable cache, PNG predictor mapping and byte-transition reader.

V1 messages require a closed 234-opcode framing grammar, valid relative code and
string targets, zero header alignment and strict CP932. Only unambiguous literal
pushes immediately before opcode `0140` are exposed. Proven adjacent plain name
pushes can provide speaker context; name editing, choices, system instructions
and messages containing unknown markup/control syntax stay opaque.
The writer appends strings and changes only their validated operand addresses;
other old script bytes remain intact. Target text must be nonempty, plain and
representable in CP932. Polish characters outside CP932 are refused; this package
does not modify fonts or the engine codepage. See [scenario facts](SCENARIO_FORMAT_FACTS.md).

## Limits and source trust

Archives are bounded at 16 GiB, 100,000 members and 256 MiB per member, with
32-bit native relative offsets. Images are bounded at 128 MiB native input,
8,192 pixels per edge and 16 million pixels. Scripts and expanded DSC data are
bounded at 64 MiB; editable messages at 100,000. Projected messages and eligible
speaker context share a 16 Mi-character budget (16,777,216), including repeated aliases.
Speaker context is limited to 256 characters. Proposed target messages also
have a separate aggregate 16 Mi-character budget. Cooperative cancellation and
stream/source/replacement consistency checks remain active. ARC20 has no
documented payload checksum; the host supplies immutable, fingerprinted originals.

Source facts and licenses were reviewed before independent implementation:
[ArcBGI.cs](https://github.com/morkt/GARbro/blob/9d13e023a2116fb04f5295ddd9c8b0d5568508b5/ArcFormats/Ethornell/ArcBGI.cs)
and the fact documents above. New modules and the combined callback-safe archive
module are GPL-3.0-only under `GPL-3.0.md`; the original MIT notice remains in
`LICENSE`. No external implementation or legacy ScriptNeko code is incorporated.

Exact profiles identify qualified resource subsets. Format round-trips do not
certify every scene, branch, font or loader in the running game. The code license
does not grant rights to distribute game resources or translations.


## Optional opaque terminal suffixes

Two explicit scenario configurations support immutable native suffixes:

- `bgi1-literal0140-cp932-suffix-v1`: strict source strings.
- `bgi1-literal0140-cp932-opaque-suffix-v1`: undecodable source pool entries remain opaque.

Both also accept a verified plain message prefix followed only by original
terminal spaces and `<` bytes. Only the plain prefix is editable. Every suffix
byte is retained exactly, including surrounding native whitespace. This does
not interpret the suffix or enable a general markup grammar. Unknown inline
controls, empty prefixes and non-CP932 targets remain refused. Names and their
operands are unchanged. Legacy strict/opaque configurations retain their
original admission rules. See SCENARIO_FORMAT_FACTS.md for exact bounds.

## Native separator prose runs

`vn_bgi:scenario1-literal-runs` version1.0.0 offers explicit strict and
opaque-source separated variants. In addition to the same qualified ordinary
messages and suffix-bearing prefixes, it exposes plain prose around native
numeric-percent operands, ASCII-space-delimited ampersands and the observed
CP932 private-use glyphs U+F8F1/U+E493. The entire original numeric operand,
separator bytes and surrounding native spaces are retained, without guessing
their display meaning. Cc controls, undecodable operands, other private-use
characters, printf placeholders and unknown inline tag bodies stay opaque.

Each fragment retains the verified message's native speaker context. All edits
of one message are grouped into one replacement native string and one pointer
patch. Unchanged fragments are copied from their original bytes. Targets remain
strict plain CP932; they cannot supply separator/control bytes. Exact run
identities, requested text and native speakers are checked by fresh parsing.
The older scenario codec and all its variants remain unchanged.

## Exact-loader CBG2 image promotion

Provider1.6.0 requires SDK2.25.0 and adds two separately configured contracts:

- `vn_bgi:cbg2-exact-promote-cbg1` v1.0.0 with
  `{"variant":"making-lovers-cbg2-unitquant-promote-cbg1-v1"}`.
- `vn_bgi:making-cbg-reviewed-loader-package` API2 v1.0.0 with
  `{"variant":"making-lovers-two-cbg-archives-reviewed-loader-v1"}`.

The image adapter exposes the228 qualified native BGRA32 CBG2 images. Empty or
equal edits retain original bytes. Changed pixels are encoded losslessly as
native CBG1; fresh decoding must exactly match every target RGBA byte. This is
an explicit representation change under a reviewed content-dispatch loader,
not a generic CBG2 coefficient writer. Existing CBG1 images already support
arbitrary native BGR/BGRA color edits; grayscale masks retain their gray/alpha
constraints.

The package requires both image archives and the exact reviewed game EXE as a
read-only fingerprinted input. It copies the executable unchanged and never
executes it. The normal installer delta builder omits unchanged EXE content
from its payload. Both archives retain their complete old opaque bodies and
all unselected members. Source facts, loader fingerprint, bounds and acceptance
limits are documented in CBG_FORMAT_FACTS.md. NumPy from the existing optional
game-assets extra is required only for this new image route; legacy BGI loading
does not acquire that dependency.

Private exact Wonderful Steam base opt-in adds a separate V1 format and alpha-only CBG2 image codec.

The optional Wonderful padded-alpha route writes a single position-bound image and preserves both native duplicate slots.
