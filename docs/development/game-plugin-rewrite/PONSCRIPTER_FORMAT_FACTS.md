# Independent Ponscripter format facts

> **Dated research checkpoint — reviewed 27 October 2026.** The investigations, plans, edition fingerprints and test totals below apply to their stated original checkpoint. A format fact or proposed gate is not a current full-game support or runtime acceptance claim. Current implemented scope is defined by the installed plugin code, versioned manifests and corresponding tests. No historical result was rerun by this documentation review.

Reviewed on 22 October 2026 before implementing this subset. No engine or game code was transferred. Structural facts are distinct from protected implementations.

## NSA transport

Primary sources are [SarReader.cpp](https://github.com/sekaiproject/ponscripter-fork/blob/4f887b86be6dc3e232a20a0527d6264924641bdb/src/SarReader.cpp) and [DirectReader.cpp](https://github.com/sekaiproject/ponscripter-fork/blob/4f887b86be6dc3e232a20a0527d6264924641bdb/src/DirectReader.cpp). The directory contains a uint16 BE entry count, uint32 BE data start, NUL-terminated CP932 names, a method byte and three uint32 BE values: data-relative offset, stored size and original size. Method zero can additionally choose a codec by extension.

The initial pilot reads raw members only, preserving other payloads without decoding when another entry changes. NS2/NS3, key tables and custom codecs are excluded. [COPYING](https://github.com/sekaiproject/ponscripter-fork/blob/4f887b86be6dc3e232a20a0527d6264924641bdb/COPYING) and file notices indicate GPL v2 or later; the implementation was not adapted.

## Script dialect

The author's [WH fork](https://github.com/chronotrig/ponscripter-fork-wh/tree/1d50e84c8b863773cf65b1db1ee36f9a7b7d9d2f) confirms the dialect. Its [COPYING](https://github.com/chronotrig/ponscripter-fork-wh/blob/1d50e84c8b863773cf65b1db1ee36f9a7b7d9d2f/COPYING) contains GPL v2, while analyzed file notices allow later versions. [PonscripterLabel.cpp](https://github.com/chronotrig/ponscripter-fork-wh/blob/1d50e84c8b863773cf65b1db1ee36f9a7b7d9d2f/src/PonscripterLabel.cpp) registers bilingual Umineko commands. [Command implementations](https://github.com/chronotrig/ponscripter-fork-wh/blob/1d50e84c8b863773cf65b1db1ee36f9a7b7d9d2f/src/PonscripterLabel_command.cpp) bind `langen` to English, `langjp` to Japanese and `langall` to shared context. These are engine commands, not macros extracted from a game.

[Official syntax](https://github.com/sekaiproject/ponscripter-fork/blob/4f887b86be6dc3e232a20a0527d6264924641bdb/doc/ponscr-syntax.7.xml) and the [WH lexer](https://github.com/chronotrig/ponscripter-fork-wh/blob/1d50e84c8b863773cf65b1db1ee36f9a7b7d9d2f/src/ScriptHandler.cpp) establish that clear `0.utf` is UTF-8 and `^` is the native text marker. Text and commands may alternate; arguments depend on context. The pilot therefore does not extract arbitrary quoted strings, only lines beginning `langen^`.

Markers `^`, controls `@`, `\\`, `_`, trailing `/`, speed/time controls `!sN`, `!sd`, `!wN`, `!dN`, color `#RRGGBB`, hash escapes, `~…~` formatting and variables stay outside translated spans. Their semantics are not executed. Invalid or unknown controls reject the variant.

Public `ScriptParser_command.cpp` permits `textgosub` only in DEFINE and enables the WH lexer mode: `^` separates successive text tokens without guessing alternating command arguments. One local `textgosub` label binding was observed; the pilot requires that explicit variant. It read 67,347 nonempty fragments from 39,814 English lines. No-op preserves exact bytes.

The private aggregate-only `ponscripter-metadata-summary.json` records 12,023,578 strict UTF-8 bytes, 39,814 `langen^` lines and no `langen`/`langjp` macro declarations or labels. Four NSA indices contain 6,421 entries: 5,410 potentially raw and 1,011 method 4. Indices were read without payloads. Reports contain no game text, filename index or keys. Real game execution, graphics/fonts and edition-specific rights remain separate gates.

## Separate plain NBZ/bzip2 gate

Before adding `vn_ponscripter:nsa-nbz`, the same WH commit's `BaseReader.h` → `SarReader.cpp` → `DirectReader.cpp` path was traced. The three files carry Ogapee 2001–2006/GPL-2.0-or-later notices. Only format facts were used; no implementation was ported.

Explicit method `4` consists of a uint32 BE length and one standard libbzip2 stream, excluding key tables. The engine trusts the prefix; the independent stricter variant also requires matching index length. Python `bz2` provides decoding and CRC; the plugin bundles no external library or binary tool.

`plain-nsa-nbz-bzip2-v1` remains separate from raw. Stored and output sizes each have a 256 MiB limit; bzip2 ratio is bounded at 32,768:1, output chunks at a positive 64 KiB, with cancellation checks. Require one stream, exact length, CRC and no trailing or concatenated data. The writer preserves methods, untouched records and payloads, and appends changes after two SHA-256-verified passes.

All 1,011 local entries passed: 814/193/2/2 across the archives. The 354,623,611 stored bytes and 940,128,328 decoded bytes were reduced to counts and digests only. No assets were interpreted or exported, no other-method payloads read and no game files changed. Private evidence is `nsa-nbz-digest-summary.json`. This does not establish support for inner image, scenario or audio formats, or game runtime.
