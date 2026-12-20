# HuneX HFA: independently implemented outer archive

> Documentation review: 27 October 2026. The manifest and versioned local
> codec/profile definitions describe the installed contract. SDK versions
> named below are package minimums or the historical qualification baseline.
> Earlier local-file counts, timings and test results retain their original
> recorded scope; this review did not rerun games or native asset checks.
> File compatibility does not establish runtime behavior or redistribution rights.

Scope: explicit `hfa-1.0-opaque-v1`, UTF-8 directory names. HFA has a 12-byte
identifier, a little-endian 32-bit record count and 128-byte records: 96-byte
name, relative 32-bit offset, 32-bit length, 24 opaque bytes. Offsets are relative
to the end of the complete directory. Names, order, opaque bytes, gaps and old
payload extents are retained. Edits append; only selected offset/length fields
change. Empty or identical replacement mappings are byte-exact.

Facts reviewed **before implementation**, 2026-10-22:

- DaNike's own [format notes, outer archives section](https://forums.nrvnqsr.com/showthread.php/9708-Mahoutsukai-no-Yoru-HD-PC-file-format-deciphering).
- Alyinghood's [original HFA gist](https://gist.github.com/Alyinghood/71b6685ab0afa6d9dfb5edc220da0bc8),
  revision `8023aa5beb3571392c26f024d29e2f036141562d`,
  with explicit `SPDX-License-Identifier: MIT`. No code or prose copied.

The transport reuses ScriptNeko's own independently written fixed-directory
implementation; it imports no private plugin code or upstream unpacker.
This has no decryption, key recovery, EXE hooks, activation or access-control
logic. Member bytes are opaque: MZP, CBG, CTD, LENZU and other inner formats are
**not** decoded or rewritten. Unknown inner formats are not inferred from an
extension. There is no complete Witch on the Holy Night game profile yet.
Do not use this result to claim that modified scenarios or fonts work in game.

Oversize/truncated/overlapping members and unsafe portable names fail closed.
Streams are bounded and the host supplies immutable sources, progress and
cancellation. Originals are never changed by this plugin. Published tests use
synthetic bytes; game assets are absent. Own code/tests: MIT (LICENSE).
