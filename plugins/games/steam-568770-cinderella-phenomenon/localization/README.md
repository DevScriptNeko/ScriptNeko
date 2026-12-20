# Cinderella Phenomenon: English base dialogue, PNG and ICO

Version 1.2.0 adds the exact `gui/icon.ico` member as six fixed-size DIB32
frames using `vn_renpy_container` 1.18.0. Its complete selected-scope host
passed byte-exact no-op, simultaneous dialogue and ICO frame edits, independent
frame comparison, preservation of all other icon bytes and archive members,
and the ZIP bundler with a synthetic ready-operation boundary. The package
remains disabled. Other ICO encodings are not admitted by this specific rule.

Version 1.1.0 requires SDK 2.24.0 and declares English as the dialogue source locale. Its combined host verified all 53 selected scripts and 721 PNG assets, byte-exact no-op, a simultaneous text/image edit, other archive members and the ZIP bundler. The ZIP test used a synthetic ready-operation boundary; HTTP and authorization were not tested there. The 1.1.0 test did not include the ICO. Archive-contained `.rpy` files are skipped by the stock matching loader in favor of `.rpyc`, while loose files or custom loading behavior may change precedence. Actual game execution, runtime behavior and fonts remain untested.

## Earlier component and bounded-host qualification

This optional GPL-3.0-only, data-only package is disabled by default and requires
SDK **2.20.0** plus the separate optional `vn_renpy_container` engine **1.4.0**.
It has no executable entrypoint or game resources. Enable the engine and this
profile explicitly; a data-only manifest cannot activate dependencies.

The target is [Cinderella Phenomenon on Steam](https://store.steampowered.com/app/568770/),
Windows app 568770, admitted by the exact `game/archive.rpa` SHA in profiles.json.
Local plain runtime constants identify **RenPy 6.99.12.4.2187**. This exact witness
matches the already qualified current RPYC dialect; no engine-family guess or
fallback is used. No VNDB identity is guessed.

The profile selects **21,951 literal units in 53 exact RPYC filenames** and the
separately qualified **721 PNG images**. All 78 packed RPYC files passed the
current parser and byte-identical no-op; the 25 files with no literal projection
remain untouched. Each selected file passed one actual literal edit/reparse,
with stable unit/speaker/order identity, all other units preserved, and no
diagnostics. Only direct, exclusively owned literal fields are editable.

Use normal native-workspace import, translate the selected literal units or edit
fixed-size PNG frames, and export to a new native archive. The profile pins
`vn_renpy_container:rpa3-py2` 1.0.0 with
`rpa-3.0-python2-single-segment-v1`, `vn_renpy_container:rpyc` 1.0.0 with
`rpyc-6.99.12.4.2187-unlocked-literals-v1`, and the PNG raster codec 1.0.0.
Unknown expressions, compiled records, source RPY, control flow, speaker changes,
fonts, audio/video and unselected archive members remain opaque passthrough.
No Python deserializer, game code, decompiler, compilation or lock handling is used.

Graphics-only import is available by selecting only images in the host importer.
All 721 PNGs passed complete raster decode, empty/equal-view no-op and one actual
pixel archive rebuild/reparse. Exact source bytes are pinned in profiles.json.
Private proof is in
`CINDERELLA-DIALOGUE-PROBE.json`;
actual combined text/image host-workspace proof is recorded alongside it.
The current engine README records the existing primary source/license gates.

The copied root LICENSE covers this first-party profile metadata. It grants no
rights to distribute the game's original or modified resources. Game runtime,
font/glyph behavior and complete localization acceptance remain unverified.

### Local script-loading observation (3 November 2026)

The pinned archive contains all 53 selected compiled scripts and their 53 corresponding archived source files. Static review of the supplied Ren'Py runtime shows that its script scan ignores source files inside archives and loads compiled files from archives; loose matching scripts in the configured search paths can take precedence. The inspected copy had no matching loose scripts under `game` or `common`. The archive and loader-file fingerprints were verified in a private test report that contains no game content.

A separate, network-isolated baseline copy was opened before the request to stop launching games; no edited translation was displayed or verified. Full-profile host import/export, in-game behavior after translation, fonts and other editions remain unverified.

## Native character display names

Version 1.3.0 requires RenPy provider 1.31. Its 58 display names
come from unambiguous native literal Character declarations in 1
members of the exact pinned script container. Native member SHA-256 provenance
is stored with each mapping. Dynamic names, conflicting declarations and
external identity mappings are not inferred. Unresolved roles retain aliases.
Speaker labels are UI metadata only; native RPYC exports keep original actor
identifiers. Game code and declaration expressions are never executed.

## Complete selected native-host verification

Version 1.3.0 was verified across every asset selected by this exact
recipe: 53 native dialogue documents,
21,951 editable fields, 15,441 native actor links,
and 722 images (727 decoded views).
Every one of the 1 pinned source files survived a
byte-identical full no-op. A combined export changed one field in every
writable document (53 documents) and one
native image, then passed a fresh native readback. Original hashes stayed
unchanged. This supersedes earlier sample-only host qualifications above.

Native literal character names resolve 8,623 actor-linked lines.
Unresolved roles retain source aliases. No external identity is inferred.
Source branches and formats excluded by the recipe
remain excluded; this proof does not establish generated-text completeness,
game runtime acceptance, or rendered font support. No game was launched.

## Static interface and configurable role labels (1.4.0)

Provider 1.35.0 brings the existing static display-text adapter to the exact
unlocked 6.99.12.4 dialect used here. The profile adds interface labels,
prompts, credits, gallery and music-room text without changing the identity
or order of the 21,951 previously projected units. The edition inventory has
78 archived source/compiled pairs. The profile writes the compiled files the
archived loader consumes.

Five additional native Character declarations resolve to player-configurable
expressions. The UI displays the source expressions with an alias suffix where
several declarations share the same visible expression. This preserves the
distinction between the game's independently defined roles. The player's
runtime-selected name is evaluated by Ren'Py only.

The mixed native test changed and freshly read back all 665 interface fields
and one story field in every original dialogue document, together with a PNG.
The profile qualifies fixed native UI text. Generated strings, other rendering
paths and translated glyph coverage remain outside its qualified scope.

## Tagged display, ATL and title literals (1.5.0)

Version 1.5.0 requires RenPy provider 1.37.0 and opts into the exact legacy
rendered-literal projection for eight fingerprinted archive paths. It
adds 126 fixed visible text fields: 117 from explicit-tag show statements,
eight from direct ATL child displayables and one from the native game
title declaration. Only direct literal arguments of the qualified Text
trees are edited. The paired show name and expression remain equal; the
independent image tag, display options, timing, controls and archive layout
retain their native semantics.

The resulting profile has 69 dialogue and interface documents with
22,742 units, and 722 graphics with 727 views. The package keeps its partial
coverage status. Runtime-evaluated display strings, translated glyph coverage
and visual rendering have separate requirements.

## Save-slot caption (1.6.0)

This edition selects the empty-slot caption passed to Ren'Py's static
`FileTime` call in the save/load screen. The caption has a single text
consumer. Slot selection, date/time directives, the UI path and the
remaining 1.5.0 field identities are preserved. The profile reports
22,743 selected text fields. The exact native host imported all 69 text
documents and 722 images (727 views). A mixed export changed the caption,
an existing interface label and one PNG pixel. Fresh native readback confirmed
both fields and pixel bytes. The archive no-op was byte-identical.
Enable a Ren'Py provider release containing the explicit save-caption opt-in.
