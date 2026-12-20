# Native OneShot format facts

## Qualified edition

Steam application **420530**, Windows installation. The profile pins every
physical source by SHA-256. The complete package additionally requires exact
loader executable, Ruby DLL and `Data/xScripts.rxdata` fingerprints. Source data
is never executed or modified in place.

`Data/Scripts.rxdata` is an empty data array. The actual native loader scripts
are in `Data/xScripts.rxdata`: 111 compressed script records. Inert bounded
Marshal/zlib inspection showed that the relevant installed script line contents
match the pinned official source; physical line endings differ.

## Primary references

Format facts were checked against the official
[mkxp-oneshot repository](https://github.com/elizagamedev/mkxp-oneshot/tree/87819a0f6613befaf295eb0d6a09c19e29931e47),
commit `87819a0f6613befaf295eb0d6a09c19e29931e47`:

- `scripts/i18n_Language.rb`: PO lookup by source CRC32; native actor names and
  item names/descriptions wrapped for deferred translation; font-map selection.
- `scripts/Interpreter_3.rb`: code 101 messages, code 401 continuation lookups,
  document/credits joining and native portrait routing.
- `scripts/Window_Message.rb`: ordered variable, color, pause, line and inline
  portrait controls.
- `scripts/i18n_English.rb`, `Interpreter_1.rb` and `Interpreter_2.rb`: native
  English-language context and event/database behavior.
- `src/filesystem.cpp`, `src/bitmap.cpp`: case-folded path lookup, same-stem
  fallback and `IMG_LoadTyped_RW` image loading.

These upstream files carry GPL notices. Only observable format and loader facts
were used; no upstream implementation was incorporated into the new parser.
Ruby quoted-literal behavior was checked against the
[Ruby 2.5 literal reference](https://docs.ruby-lang.org/en/2.5.0/syntax/literals_rdoc.html).
The independent reader never invokes Ruby or evaluates a literal.

The executable's inert image dispatch table matches the 16 formats in official
[SDL_image 2.0.3 IMG.c](https://github.com/libsdl-org/SDL_image/blob/6c9033993190bbab591d8f890548e9f6871d8789/IMG.c).
All detector/loader addresses point into executable sections. PSD is absent.
That primary source carries the SDL_image zlib license; no implementation was
copied. A source PSD beside the PNG windowskin is preserved as an authoring file,
not treated as a supported native game bitmap.

## Source census

All 279 native data files were parsed as bounded Marshal 4.8 data. The native
translation paths contain 8,486 message values, 235 choice values, 11
continuations and 163 deferred database fields. Common events contribute 398
message values beyond the map files.

The source PO has 7,119 records. Its headers, locale/version labels, name-filter
metadata and marker-only records are not presented as dialogue. Three explicit
editor-message UI records are admitted even without PO reference comments.
Native data adds missing human-language keys. The result has **7,141 physical
text entries / 7,668 editable portrait segments**. Controls and transport markers
remain immutable. A segment with no proven native portrait keeps no speaker.

The complete filesystem image census contains **1,061 PNG +305 BMP** game images
and one layered PSD authoring file. No original game assets are distributed by
this provider.

## Qualification and limits

Qualification checks complete physical-file no-ops, every editable target,
native English output and fresh SDK import, exact source/portrait identities,
real PNG/BMP edits, immutable metadata and source hashes. Every supported image
is independently decoded, edited and freshly decoded with unchanged geometry.

This proves the stated native file contracts. It does not certify playthroughs,
text fit, typography, target font glyphs, translations of executable/OS messages,
or new language-menu entries. Unknown Ruby grammar, code expressions and game
logic remain read-only. No DRM or activation mechanism is bypassed.

## Installed non-English PO slots

The optional desktop profile pins the exact loader, Ruby DLL and
`Data/xScripts.rxdata`, alongside the original font map and eight locale PO
files. Inert inspection of 111 script sources confirmed the full-then-short
lookup of `Languages/<locale>.po` and CRC32 identity. The accompanying
`.loc` files had no consumers in those script sources. The font map lists
English and eight non-English desktop entries. The Traditional Chinese PO
file lacks a corresponding entry in that map.

Only the selected original slot is edited. Ordered controls, source strings,
native portrait operands and nonselected slots remain byte-identical.
Japanese has one duplicated original key; the loader uses the last
assignment, and the earlier row is preserved. Three exact Simplified Chinese
target literals and one Japanese native portrait operand fall outside the
qualified syntax and are preserved. Additional rows whose localized control
structure differs from the source are also preserved.
