# Kanon native images and font atlases

This contract applies to the locally inspected Steam 2850310 files. No game
was launched. Original files and fonts are not included in the plugin or tests.

## Complete inventory

The read-only census covers all 31 PAK files, not only the selected recipe.
Nine image archives contain 1,700 CZ images. Eleven separate font archives
contain 143 indexed CZ2 atlases. Three font-information archives contain no
CZ images. Font metrics and all other opaque archive members remain unchanged.

## EVENTCG auxiliary metadata

EVENTCG contains 143 CZ4 layers, including 98 entries whose uint16 descriptor
4 is nonzero. Its precise meaning is unresolved and is deliberately not named.
The additive `kanon-cg-immutable-aux-xxh64-v1` contract preserves every byte
of that array, the native image headers, dimensions, crop data and the acyclic
descriptor-1 source-link graph. Only directory offsets, payload lengths and
the independently qualified raw XXH64 checksums can change.

Primary format evidence reviewed without copying or executing upstream code:

- [lbee-utils PAK writer](https://github.com/G2-Games/lbee-utils/blob/69a238702a83690a4da53fb8611206b496fdd150/luca_pak/src/lib.rs)
  preserves unknown archive metadata when replacing member payloads.
- [Kanon restoration helper](https://github.com/Danar435/kanon-restoration/blob/f8984e8fe73a8094c1cbf82b02a79d0946a90490/helper.py)
  handles native CZ layers and their stored placement. It supplies no reliable
  semantic name for descriptor 4.
- [Author discussion of source-layer links](https://github.com/G2-Games/lbee-utils/issues/10)
  identifies descriptor-1 underlay references; these are retained unchanged.

The native all-143 host proof verifies exact no-op output, edits, fresh checksum
validation, unchanged geometry and all preserved descriptor arrays. Native
gameplay remains unverified.

## Indexed CZ2 font atlases

The separate font variant fixes the original 18-byte header, width, height,
indexed depth and atlas geometry. A 256-entry RGBA palette precedes an explicit
compressed-chunk directory. The compressed tokens are LSB-first: a flag selects
a 15-bit or 18-bit code. The independent bounded decoder validates dictionary
references, expanded byte counts, chunk extents and terminal padding. The writer
uses literal tokens with independent bounded chunks; it does not depend on an
upstream encoder. All 143 native palettes have constant RGB with indexed alpha
coverage. The full palette stays unchanged; edits must retain its RGB color and
use representable alpha values. Font metrics and resource identifiers are not
rewritten.

Primary facts were reviewed at lbee-utils commit
`69a238702a83690a4da53fb8611206b496fdd150`, specifically
[CZ2](https://github.com/G2-Games/lbee-utils/blob/69a238702a83690a4da53fb8611206b496fdd150/cz/src/formats/cz2.rs),
[compression](https://github.com/G2-Games/lbee-utils/blob/69a238702a83690a4da53fb8611206b496fdd150/cz/src/compression.rs)
and [bit framing](https://github.com/G2-Games/lbee-utils/blob/69a238702a83690a4da53fb8611206b496fdd150/cz/src/binio.rs).
The upstream `cz` crate declares GPL-3.0-or-later licensing. Only format facts were used; no
upstream implementation, executable or original font assets were incorporated.
The independent ScriptNeko code is GPL-3.0-only. This is a technical format
qualification, not a blanket legal assurance for distributing modified fonts.

## Durable evidence

The private qualification folder contains hashes and aggregate results only:

- `2850310-all-pak-metadata.json`: complete native archive/header inventory.
- `2850310-all-143-immutable-cg-host.json`: EVENTCG native SDK round trip.
- `2850310-all-143-cg-whole-pixels.json`: complete edited RGBA canvas equality.
- `2850310-all-143-font-host.json`: all font atlas native edits and fresh reads.
- `2850310-all-143-font-native-palettes.json`: all native font palettes and headers unchanged.
- `2850310-final-22-source-sdk-noop.json`: exact final recipe bindings and no-op.
- `2850310-final-all-31-original-hashes.json`: complete original PAK hash audit.

Original game resources remain on the user's machine. Unknown formats and
unqualified variants remain outside editing.
