# Favorite View Point native codecs

Optional independently implemented GPL-3.0-only providers for explicit plain
FVP sources. The plugin runs no game or script code.

- **HZC/NVSG:** bounded native zlib pixels with separate frame views and exact
  no-op. BGR, grayscale and binary-index outputs retain their native channel
  constraints. Unknown header flags, TLG and linked forms are refused.
- **BIN:** an explicit flat CP932 name table and bounded file offsets. Export
  preserves member order, the complete name pool, and original payloads,
  appending only selected new bodies. Duplicate, unsafe and overlapping
  names or ranges are refused.
- **HCB:** a closed bytecode grammar and exact profile-pinned native handler
  offsets. The codec selects adjacent equal-text speech pairs with direct
  literal speaker evidence where available. Both source layout marker streams
  remain editable only as protected tokens. Edits append a native push/jump
  trampoline per changed copy and preserve every original branch target and
  opaque trailer byte. No native VM is invoked. Other dialogue grammars remain
  opaque.
- **Hoshizora native HCB:** a separate exact-edition variant covers native
  message operands, witnessed UI arguments, linked prefix copies, opaque
  punctuation-bearing words and ruby text. Original flag expressions and
  control-flow addresses remain unchanged. See `HCB_NATIVE_FACTS.md` for
  independent source facts and the protected-token contract.
- **Hoshizora ANI:** the two qualified indexed 32×32 cursors expose opaque
  palette-color edits. All animation timing, cursor hotspots, masks, palette
  and other nonpixel bytes stay exact. This adapter uses inert RIFF and CUR
  parsing.

Structural HZC facts were reviewed against the MIT-licensed
[GARbro HZC reader](https://github.com/morkt/GARbro/blob/b09ee4570ccb1daf6ac56710ee8934dc0b8baeb0/ArcFormats/Favorite/ImageHZC.cs)
and [multi-frame reader](https://github.com/morkt/GARbro/blob/b09ee4570ccb1daf6ac56710ee8934dc0b8baeb0/ArcFormats/Favorite/ArcHZC.cs).
BIN directory fields were cross-checked with [fvp-tools](https://github.com/vn-tools/fvp-tools/blob/master/bin_archiver)
under its repository's GPL-2.0 terms. HCB instruction framing was reviewed
against the [RFVP opcode descriptions](https://github.com/xmoezzz/rfvp/blob/9f07adef2eb5d559777f9bf59a67b756875cb24f/crates/hcb2lua_decompiler/src/opcode.rs)
at its pinned MPL-2.0 revision. The public akerou decoder was inspected for
historic format observations only. No source code or game assets from those
projects are incorporated. Exact local bytecode and independently built
synthetic fixtures confirm the selected field and opcode boundaries.

This implementation accepts the reviewed plain representation only.
Structural tests do not establish runtime rendering or permissions to
distribute modified original game assets.
