# Hoshizora HCB native operand contract

The additive codec is an independent GPL-3.0-only implementation for the exact
locally pinned Hoshizora HD source. It does not invoke a native VM or game.
The earlier paired-only codec keeps its original guards and identifier.

## Primary GitHub references

Only protocol facts were used; no upstream implementation or executable is
incorporated. Reference source was downloaded privately for inspection.

| Reference | Pinned revision | License/reuse boundary |
| --- | --- | --- |
| [rfvp](https://github.com/xmoezzz/rfvp/tree/9f07adef2eb5d559777f9bf59a67b756875cb24f) | `9f07adef2eb5d559777f9bf59a67b756875cb24f` | Its actual `LICENSE` declares MPL-2.0; format facts only. |
| [fvp-tools compiler](https://github.com/vn-tools/fvp-tools/blob/db104a629211f9e9ea62a15f071f6633037c3f14/hcb_compiler) | `db104a629211f9e9ea62a15f071f6633037c3f14` | GPL-2.0 repository metadata; no implementation reused. |
| [FVP-Yuki HCB](https://github.com/ArisuMika520/FVP-Yuki/blob/8862a46c81c684db2e1bb4851546b369c4b3a655/src/hcb.cpp) | `8862a46c81c684db2e1bb4851546b369c4b3a655` | GPL-3.0 license file; no implementation reused. |
| [akerou/fvp README](https://github.com/akerou/fvp/tree/b879cff93bb523ea576e4aacd23978a05eef2d1e) | `b879cff93bb523ea576e4aacd23978a05eef2d1e` | No declared license; README/metadata observations only, no source incorporated. |

The reviewed opcode/parser facts establish the one-byte string length including
terminator, little-endian native addresses, function/call boundaries, explicit
stack argument expressions and the trailer's syscall table. The original
trailer contains 148 named syscalls and no custom syscalls; parsing consumes it
exactly. `TextPrint` has a slot argument followed by string content. The two
additional wrapper bodies are qualified by complete immutable body hashes and
explicit parameter-to-TextPrint instructions, without interpreting their prose.
The rfvp text tokenizer independently describes `[reading|base]` ruby framing.

Upstream full-string exporters and content/voice heuristics do not establish
semantic dialogue ownership and are not used for selecting ScriptNeko units.
The compiler's broad address-relocation approach is also not reused. The new
writer preserves original addresses and appends only bounded native string
push/jump sequences.

## Complete native message census

The source has 1,346,881 instructions and 107,334 string literals. The pinned
message handlers receive 51,336 first-copy and 51,327 second-copy literal
operands. Their relationship is obtained from native adjacency and literal
values, not inferred from dialogue content. Non-nil and negative flag
expressions remain byte exact.

The projection has 51,458 units: 51,336 first-message units, 35 independent
second-copy units and 87 nonblank structurally witnessed UI strings. Native
pairs account for two physical literals in one unit. Twelve empty clear-string
calls remain unchanged without producing empty rows. Source name-setting
literals supply attribution metadata; unrelated resource/debug operands remain
outside text selection.

There are 3,783 strict-prefix boundaries. The protected `[[~E]]` token records
where the second native copy ends. It does not guess why the game uses a
shorter copy. Layout markers and opaque punctuation-bearing native words retain
their original ordered tokens. Ruby delimiters use separate protected tokens,
allowing the reading and base text to be edited while preserving grammar.

## Write and verification boundaries

- Each native target remains CP932 and at most 254 encoded bytes.
- Opaque words, copy cutoffs and ruby/layout tokens cannot be inserted, removed
  or reordered. New unqualified control syntax is refused.
- Original native flags, source string windows, branch/function addresses and
  complete opaque trailer remain preserved.
- Short windows allow only exact-length native replacement. Longer windows
  use independently bounded append-only push/jump trampolines.
- Fresh parsing must reproduce every unit key, target and source actor label.
- Native source actors are attributed only by the existing direct name-function
  witness. No actor is inferred from sentence content.

The all-target SDK proof changed and freshly verified all 51,458 units. Exact
no-op output and unchanged original SHA-256 were checked. Separate owned tests
exercise prefix boundaries, negative flags, opaque words, ruby text, native
branch entries, strict snapshots, encoding limits and short windows.

No original assets appear in tests or public plugin data. These results qualify
native format rebuilding, not game execution or redistribution rights. The two
original checksum-invalid HZC members remain excluded; their checksums are never
cleared or bypassed.
