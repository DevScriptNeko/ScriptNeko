# Exact7.4.1 inert INT scalar records

The private exact `rpyc-7.4.1.1270-unlocked-literals-v1` route also records
opcode73 (`I`) as one inert integer/boolean node. This is independently
implemented scalar parsing, never Python pickle execution or name resolution.
The private package1.6.1 successor retains format/package codec IDs and their
versions; all other dialects and default graph parsing keep their old strict
opcode behavior. The old private1.6.0 source/proofs remain unchanged.

Official CPythonv3.14.0 author declarations at commit
`ebf955df7a89ed0c7968f79faec1de49f61ed7cb` identify INT as a newline-terminated
decimal scalar with special00/01 boolean spellings. The pickletools declaration
explains that genuine integer spellings do not have leading zeroes. Public
reference files and the PSF2 licence/history/notices are pinned privately; no
CPython implementation is vendored or copied into this provider.

This deliberately narrow grammar admits an optional ASCII sign and canonical
decimal digits, exact `00`/`01` booleans, LF terminator within40 token bytes and
the same signed128-bit numeric range as the existing up-to16-byte LONG records.
Whitespace, CR, numeric bases, extra suffixes, other leading-zero forms,
non-ASCII, absent LF and overflow refuse. All existing node/edge/op/stack/memo,
literal, stream-size and cancellation bounds remain unchanged. No INT source
instruction is rewritten during text editing.

The first observed opcode73 in each retained epilogue/gallery/screens file was
a16-digit positive51-bit integer. That observation does not establish the roles
of those scalars or acceptance of the rest of the file. Every later opcode must
still pass the closed inert grammar; opaque code/state and aliases remain opaque.

Changed text still requires literal-exclusive fields, unchanged source-digest
trailer, inactive-slot bytes, opaque instructions, source RPY and stable unit
identity, with fresh parse and canonical literal-render comparison. The RPY
counterpart is mandatory and is never evaluated. New contribution GPL-3.0-only;
the original independent MIT notice and other upstream notices are retained.
