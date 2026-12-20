# Compiled display-text format

This private candidate adds `vn_renpy_container:rpyc-display-text` without
changing the existing RPYC adapters. It requires SDK 2.25.1.

## Qualified native data

- Ren'Py 7.4.5.1648 and 7.3.5.606, unlocked RPC2 only.
- Existing editable Say and menu literals retain their native speaker tokens.
- TranslateString values retain their original lookup keys, language IDs and
  location metadata. An empty value uses its lookup text as the editor source;
  a no-op keeps the actual empty native value unchanged.
- SL2 Text, textbutton and label positional literals are editable. Input
  prompts, save-page captions and save-time labels have separate typed roles.
- A screen argument is editable only after local dataflow proves its formal
  parameter is used solely for display or forwarded to another proven display
  parameter. Conditional, opaque and indirect uses are refused.

## Configuration

`variant` selects an exact qualified dialect. `projection` is `all` or
`ui-only`; the latter excludes ordinary story Say fields. Optional
`exclude_keys` contains exact projected field IDs owned by a selected language
branch. Exclusions are bound to the native source projection, not to translated
target text. An unknown exclusion ID is rejected.

English profiles select English story files and include shared UI only where
the selected English string table has no corresponding override. Shared
fallback captions can retain the original game's source language. Foreign
story branches are preserved and are not imported as English.

## Preservation and limits

No Ren'Py import, pickle runtime, reducer, expression evaluation, compilation,
game process or engine DLL is used. A bounded inert graph records native
instructions. Only exclusive, role-qualified Unicode literal instructions can
change. All other instructions, inactive slot data and the source digest stay
unchanged. Formatting tokens remain ordered and exact.

The format reparses the canonical source and fresh output. Altered snapshots,
unknown targets, opaque aliases and aliases of entire UI containers are
rejected. Existing 64 MiB document, 1 MiB literal and symbolic-graph limits
remain in force. Display binding has additional limits of 256 screens, 64
formal parameters per screen and eight million traversal visits.

## Primary facts

Exact installed engine source matches the author's MIT trees after newline
normalization:

- [7.4.5.1648 author tree](https://github.com/renpy/renpy/tree/71d2c7f2d719ad89c29d86dbee0f0dec4ed79a37)
- [7.3.5.606 author tree](https://github.com/renpy/renpy/tree/40cefb1db6b8fb762fb8aea50bcbba99c8f565bf)
- [Screen language reference](https://www.renpy.org/doc/html/screens.html)
- [Translation reference](https://www.renpy.org/doc/html/translation.html)

The stock archive loader selects RPYC and skips archived RPY. PyCode serializes
source rather than executable bytecode; its cache key includes that source.
SL2 prepares its positional arguments from preserved expression source.
TranslateString registers an unchanged old lookup key and a separate new value.

These are format facts, not adopted upstream implementation. Original game
assets are not included. Native font coverage, gameplay, audio/video editing
and rights to redistribute game resources are not certified.
