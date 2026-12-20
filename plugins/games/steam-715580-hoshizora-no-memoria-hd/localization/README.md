# Hoshizora no Memoria HD — native English messages and HZC graphics

Optional disabled profile for the exact Windows build in local library folder
715580 (VNDB v1474). Enable `vn_fvp_plain` 1.3 or later. Choose English as the
project source and import from the original game root. Physical inputs are
pinned by SHA-256; the supplied distribution remains unverified.

The HCB variant exposes 51,458 native message/UI units with 34,497 source actor
links. It follows literal arguments to the pinned native message handlers and
structurally witnessed TextPrint wrappers. Equivalent copies remain linked.
Where the second native copy contains only a prefix, its exact boundary stays
explicit. Independent native copies remain separate. Unrelated resource and
debug literals are not guessed into dialogue. Original name-setting operands
remain source attribution metadata. Twelve empty clear-string operands are
preserved without adding empty translation rows.

Keep protected tokens in their original order:

| Token | Meaning |
| --- | --- |
| `[[~]]`, `[[~1]]`, `[[~2]]` | Original native layout markers in the two copies. |
| `[[~E]]` | End of the second native copy; the following text belongs to the first copy. |
| `[[C000:…]]` | An opaque original punctuation-bearing word; retain the complete token. |
| `[[R000]]`, `[[B000]]`, `[[E000]]` | Ruby reading, base text and end boundaries; translate text between them. |

Targets must use CP932 and fit at most 254 encoded bytes in each native string.
Very short original string windows require an exact encoded byte length.
Exports preserve original flags, branch/function addresses and opaque trailer
bytes. Longer replacements use bounded native push/jump trampolines.

The profile exposes 1,668 loose HZC sources and 1,216 HZC images from four plain
BIN archives, with 9,689 editable frame views. Two original compressed members
fail their native zlib checksums and remain excluded. The image representation
constraints still apply. Export into a separate directory.

Every exposed text unit passed native SDK edit/export and fresh key, text and
actor verification. The existing qualified image proofs remain applicable.
Font behavior, unrelated literal grammars and in-game acceptance remain outside
verified editing. No game was launched and no original resources are bundled.

The optional 1.2 recipe exposes two SHA-pinned desktop cursor images (14 frames). Edits can choose from the original palette while keeping geometry, transparency, hotspots and timing exactly. The two original HZC checksum failures remain excluded.
