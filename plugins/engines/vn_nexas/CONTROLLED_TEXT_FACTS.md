# Baldr Sky protected native text

This independent GPL-3.0-only variant uses the existing closed Steam NeXAS
instruction, string, property and constant-table grammar. It changes selected
literal string bytes only. No instructions, string IDs, counts, properties or
constant rows are rewritten. The literal adapter is a separate provider with
its own unchanged identifier and guards.

## Primary source facts

Reference code was inspected privately for format facts. No upstream
implementation, executable or original game resources are incorporated.

| Reference | Revision | Reviewed license and scope |
| --- | --- | --- |
| [NeXAS_DX](https://github.com/Karaik/NeXAS_DX/tree/d2b5a9f53c86cc36ec17c27baf8f187454b409b9) | `d2b5a9f53c86cc36ec17c27baf8f187454b409b9` | Actual MIT license. Parser/generator/opcode/control enum facts only; its newer pre-instruction/two-property framing does not qualify this Steam schema by itself. Game asset directories were not downloaded. |
| [zbspac](https://github.com/uyjulian/zbspac/tree/2ed683d6ea480d81e1aad160b6248c2295b682e0) | `2ed683d6ea480d81e1aad160b6248c2295b682e0` | Actual BSD-2-Clause license. Baldr native script table and bounded string rebuild observations; no implementation reused. |
| [Luna NeXAS text filter](https://github.com/hillya51/LunaTranslator/blob/84677faeaa1e61bd7dd00b820090e9d2fe6c5142/src/NativeImpl/LunaHook/LunaHook/engine32/NeXAS.cpp) | `84677faeaa1e61bd7dd00b820090e9d2fe6c5142` | Actual GPL-3.0 license text. Only native text-markup facts were used. No hook, executable modification or engine execution is involved. |

The independent published NeXAS filter identifies `@rBASE@READING@` ruby framing
and fixed-width voice/formatting command prefixes. The implementation uses a
bounded state machine and opaque ordered packets; it does not import a filter
or use content/voice-number heuristics to infer dialogue ownership.

## Native census and immutable fields

All 215 script members were inspected. All 84,911 calls to the qualified native
message signatures have static literal argument shapes. Control/empty fields
are classified separately from shared references or dynamic arguments.
The protected projection has 84,827 editable units with 54,450 direct
native actor links. Eighty-four control-only or opaque-only operands remain
unchanged, including one unresolved mode-word packet. Its meaning is not named.

All 730 observed message-field ESC bytes are followed by ASCII space. The exact two-byte
packet is retained as an opaque token in 651 units. No meaning is inferred and
other unsupported raw control-byte shapes remain outside editing. Ruby text
occurs in 428 projected units; its native delimiters stay protected while the
base and reading text can change.

The two native voice directories independently contain 382 and 133 suffixed
audio identifiers. Their 515 unique eight-digit-plus-`a`/`b`/`c` witnesses are
bounded recipe metadata. This avoids deciding whether a suffix is part of a
voice identifier by inspecting the following translation character. Original
audio files are never bundled or modified.

## Protected-token contract

- `[[NXC…:…]]` retains a complete native control/opaque-word packet.
- `[[NXS…:1B20]]` retains the exact native ESC-plus-space bytes.
- `[[NXB…]]`, `[[NXR…]]`, `[[NXE…]]` retain ruby base/reading/end boundaries.
- Every original token must remain byte exact and in order; new control syntax
  is refused. Translation text is encoded back to CP932 within the native field
  limit. Opaque mode words remain immutable.
- Source string IDs, actor operands and all unselected string fields remain
  unchanged. Ambiguous/shared references are not enabled by this variant.
- A freshly parsed native output must reproduce every key, target and source
  actor. No native game execution is used for validation.

The complete native SDK host changed all 84,827 units and reopened all 215
documents. Exact no-op, original source SHA-256, instruction/string-count tables,
properties, constant rows, native member order/labels/storage modes and 103,085
unselected string fields were checked. The complete folder contains 16 PAC
sources. The existing 14,120-image qualification uses unchanged image sources
and codec bindings. The separate single-BMP Dive1 container adds one native
raster using storage3; its full native no-op, edited RGBA pixels, resource label,
header and always-zlib storage mode were verified independently.

The pinned MIT [GARbro PAC reader](https://github.com/morkt/GARbro/blob/b09ee4570ccb1daf6ac56710ee8934dc0b8baeb0/ArcFormats/Nexas/ArcPAC.cs)
distinguishes storage3 (always zlib) from storage4 (zlib or plain). The separate
storage3 adapter preserves that distinction without broadening the storage4
guard. Audio and opaque non-raster members remain unchanged.

These are native-format rebuilding proofs. Native font rendering, gameplay,
other editions and the unresolved opaque mode payload are not claimed verified.
