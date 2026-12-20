# RPY source-only editing gate (2026-10-22)

> **Dated research checkpoint — reviewed 27 October 2026.** The investigations, plans, edition fingerprints and test totals below apply to their stated original checkpoint. A format fact or proposed gate is not a current full-game support or runtime acceptance claim. Current implemented scope is defined by the installed plugin code, versioned manifests and corresponding tests. No historical result was rerun by this documentation review.

This gate qualifies a narrow independent source editor, not a playable-game
translation. RPY is already plain UTF-8 text. This work does not read RPYC,
deserialize an AST, compile sources, execute game/runtime code, remove compiled
files or reinterpret host output as a runtime overlay. Original game source is
never a public fixture or artifact.

## Primary source and license

The exact historical primary is official Ren'Py release `8.0.3.22090809`.
The annotated tag object is `84b491a7cc8664ad23ce9c4f9054e1dfa73637e8`;
its dereferenced commit is `23e313d5e0376c9a1b13ae6beb7861368f8acc5b`, confirmed
with `git ls-remote` against the official repository. Read the individual MIT
headers by Tom Rothamel before implementing facts, without copying its code:

- [parser.py](https://github.com/renpy/renpy/blob/23e313d5e0376c9a1b13ae6beb7861368f8acc5b/renpy/parser.py):
  `Lexer.string` lines 767–819 handles ordinary quotes, optional raw spelling,
  whitespace normalization and backslash escapes. In this release Unicode
  whitespace is collapsed **before** decoding escapes. Later source at
  [`f5c622…`, lexer.py](https://github.com/renpy/renpy/blob/f5c62227489ba60939432f0a33dd7eceb6d83b54/renpy/lexer.py)
  lines 883–935 differs by collapsing only ASCII spaces/newlines. Therefore
  the editor selects the explicit historical dialect; it does not silently
  assume every Ren'Py version has identical string semantics.
- [script.py](https://github.com/renpy/renpy/blob/23e313d5e0376c9a1b13ae6beb7861368f8acc5b/renpy/script.py):
  `scan_script_files` lines 235–253 ignores archived RPY/RPYM; `load_file`
  lines 555–560 refuses archived source. `load_appropriate_file` lines 663–677
  loads only the compiled file for an archive entry. The disk branch is
  separate. Its existence does not authorize or qualify manufacturing a
  loose runtime overlay.

Additional primary descriptions are the official
[say statements](https://www.renpy.org/doc/html/dialogue.html),
[menus](https://www.renpy.org/doc/html/menus.html),
[translation](https://www.renpy.org/doc/html/translation.html) and
[text controls](https://www.renpy.org/doc/html/text.html) documentation.
Translation blocks can include non-dialogue statements; a quoted string alone
is insufficient to classify arbitrary Python, screen, ATL or custom blocks.
Engine MIT licensing gives no rights to redistribute game content.

## Local runtime witness and source layout

The read-only source witness is Slay the Princess build `1989271/20449401`.
Loose runtime `renpy/__init__.py` declares 7.5.3 for Python 2 and 8.0.3 for
Python 3; the generated version witness `renpy/vc_version.py` declares
`22090809`. The checked parser, script loader and initializer each have their
own MIT header; the three-line generated version witness has no license header
and is not incorporated. Local `script.py` lines 251–255 skips archived RPY,
and lines 708–724 select the compiled file when `dir is None`. Local
`parser.py` lines 819–874 confirms the historical Unicode-whitespace rule.
The files were read as bounded source text, never imported/executed. Hashes,
sizes and exact paths are in the private source-proof report. Local source
and the public tag need not be byte-identical for these explicit branch facts.

The RPA index contains 1002 RPY and 1003 RPYC. Plain source layout is 137 native
RPY (77 under `scripts/`, 56 under `staging/`, four root files) and 865
localization RPY across 12 languages. Polish already has 72 RPY. The only
55 loose RPY are engine `renpy/common` files, not game dialogue sources.
The source probe selects only 77 native `scripts/` and 72 Polish RPY;
other languages, native staging, native root scripts and every RPYC remain unread.

Initial structural counts are **candidates, not editable-unit certification**:

| Selected group | Files | Bytes | Physical lines | Simple identifier + literal | Standalone literal candidates | old/new pairs |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Native scripts | 77 | 5010278 | 77620 | 12040 | 1594 | — |
| Polish localization | 72 | 6294678 | 123125 | 11493 | 12 | 2682 |

Triple strings, unknown commands, control metadata and multiline/Python blocks
also occur. A regex count is not enough to expose those as editable dialogue.

## Independent implementation policy

`vn_renpy_container:rpy` version 1.0.0 uses variant
`rpy-8.0.3-source-literals-v1` plus an explicit simple character allowlist.
It edits single-line ordinary literals in confirmed script/menu/translation
contexts. Unknown blocks and multiline logical statements stay opaque. Only
unambiguous paired `new` literals are exposed in translation-string blocks;
their `old` anchors remain untouched. Blank templates are not synthesized.

The editor preserves exact lexical tag/interpolation/escaped-delimiter tokens,
without interpreting control semantics. Its writer escapes target whitespace
after accounting for the historical normalization order. It edits only literal
interiors and retains physical line count, so growth and intentional empty
targets preserve later keys. Empty targets retain existing control tokens;
blank/control-only literals are omitted from extraction. The original raw
source is canonically reparsed before using any derived span.

Synthetic tests use only owned data. Private no-op/edit proofs operate in RAM
through the independent RPA reader with guards restricted to the index and
the selected RPY extents; they output only counts/digests. They are source-file
proofs, not archive rebuild or game/runtime acceptance proofs. No Slay game
profile is justified by these facts.

## Source-only qualification result

The private guarded source proof used `characters:[]`, deliberately avoiding
any unqualified game-specific speaker identifiers. All 149 selected files
(11304956 B) passed both empty and equal-projection byte-identical no-op.
The adapter exposed 178 native units in 33 files and 2236 Polish units in
67 files, with 211 and 458 unsupported/blank literal diagnostics respectively.
Unknown statements and entire opaque blocks are retained without pretending
that these diagnostics count every excluded game string.

Each of the 100 nonempty files passed an owned growing Unicode/newline edit
and an intentional empty target in RAM. Reparse retained all later keys and
unselected units; raw bytes before/after the selected literal were identical,
and physical line counts did not change. This does not count every dialogue
line or certify a game's executed output. The source archive's identity,
size and mtime stayed unchanged. No original prose was printed or persisted.

Repro commands (repository virtual environment):

```powershell
.venv/Scripts/python.exe -m unittest discover -s tests -p test_rewrite_rpy.py -q
.venv/Scripts/python.exe -m unittest discover -s tests -p test_rewrite_renpy_container.py -q
.venv/Scripts/python.exe -m ruff check plugins/engines/vn_renpy_container tests/test_rewrite_rpy.py
```

Private scripts/reports are under
`.artifacts/game-plugin-rewrite-gry2-20261022/rpy-structure-census.*` and
`rpy-source-proof.*`; they contain structural metadata, code identifiers and
digests only. They are not distributed plugin assets. Independent review
reproduced and closed an escaped-surrogate diagnostic bug; the 16 source
tests now cover it, snapshot forgery, controls, unknown contexts, literal
injection, stable empty keys, historical whitespace and the public SDK harness.
