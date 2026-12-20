# Plain Ponscripter caret literals and Narcissu qualification

SPDX-License-Identifier: GPL-3.0-only

Reviewed 28 October 2026, before implementation. This independent extension
uses format facts, with no copied or translated external implementation.

Primary references are the engine authors' `sekaiproject/ponscripter-fork`,
commit `4f887b86be6dc3e232a20a0527d6264924641bdb`:

- [ScriptHandler.cpp](https://github.com/sekaiproject/ponscripter-fork/blob/4f887b86be6dc3e232a20a0527d6264924641bdb/src/ScriptHandler.cpp)
  declares `0.utf` as unencoded UTF-8. Its token reader distinguishes caret
  text, substitutions and formatting blocks. The textgosub setting affects
  caret continuation and click handling. The file header credits Ogapee,
  2001–2007, GPL-2.0-or-later; the repository
  [COPYING](https://github.com/sekaiproject/ponscripter-fork/blob/4f887b86be6dc3e232a20a0527d6264924641bdb/COPYING)
  supplies GPL version 2. No loader, decoding transform, key table or engine
  object is incorporated or called.
- [ponscr-syntax.7.xml](https://github.com/sekaiproject/ponscripter-fork/blob/4f887b86be6dc3e232a20a0527d6264924641bdb/doc/ponscr-syntax.7.xml)
  documents line-based command/text contexts, caret literals, click/page controls,
  terminal slash, speed commands, colours and tilde formatting. Command string
  arguments are context-sensitive. The adapter therefore selects only explicit
  caret text lines in configured label intervals. It retains controls, spacing
  and all other bytes and omits menu/command arguments. The documentation has
  no separate per-file license header; it is used only as a facts reference.
- [PonscripterLabel_text.cpp](https://github.com/sekaiproject/ponscripter-fork/blob/4f887b86be6dc3e232a20a0527d6264924641bdb/src/PonscripterLabel_text.cpp)
  confirms that click and page controls participate in textgosub handling.
  Its Ogapee 2001–2007 header states GPL-2.0-or-later. The script's callback is
  preserved rather than interpreted or executed.

The admitted input is already plain text. Reading it does not remove a content
transform or change an access check. Standard NSA raw and explicit method-4
NBZ/bzip2 use the existing separately reviewed codecs; key tables, SPB, LZSS and
unknown encodings remain outside this implementation. Standard raster handling
delegates to the public host SDK; it introduces no external image decoder.

The local edition selects English notes and the separately labelled Agilis or
gp32 branches. Label intervals are explicit configuration and the profile pins
the entire source SHA-256; no language guess or branching evaluation is used.
Japanese text, command arguments, menu labels, speaker inference and fonts are
not exposed as translated dialogue. Formatting bodies and substitutions remain
opaque. Replacements cannot introduce control syntax or physical newlines.

The new adapter and this note are GPL-3.0-only, with terms in
`GPL-3.0.md`. Existing independently licensed plugin files retain their
MIT notices. The original engine/game is not bundled and neither license grants
rights to game content or publication of a translation. Tests use owned generated
fixtures. Local verification records contain counts and hashes only; no game is
launched or modified and runtime/font/layout acceptance remains unverified.
