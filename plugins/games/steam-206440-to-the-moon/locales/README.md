# To the Moon — editable existing language slots

Data-only profiles for the exact Windows `lang.dat` associated with Steam
app 206440. Enable the optional `vn_moon_locale` provider and choose the
source language matching the existing in-game language slot to edit. An export
updates that slot. Changing the translation language does not add a language
selector entry.

Eleven existing slots expose game dialogue fragments, explicit speaker labels,
and localized PNG/JPEG files. All eleven story tables and all 774 raster
members passed checksum-gated decoding and byte-exact no-op. The Polish slot
has 10,376 editable spans, 8,690 with native speaker labels, and 65 images. A
representative text and image edit in each of the eleven slots passed combined native export, fresh
decode and verification of all unchanged archive entries.

English has a metadata entry and one image but no language-specific story
table in this archive. The RPG Maker XP encrypted base archive, other event
commands, menu metadata, font behavior, and actual game runtime remain outside
qualification. No original game files are included.

## Staged 1.3.0 plain language slot

Select the additional profile with menus and protected parameters for new
projects. Previous profiles keep their original keys. Do not copy translations
by ordinal between revisions. The older parser could expose numeric event and
item arguments as translatable strings. This revision binds each language to
its own control sequence, including empty name resets. Numeric event IDs are
never treated as proof of character identity. One Polish and two Spanish
labels use matching windows in the other ten installed slots as editor
annotations. This does not insert extra name tags into the game.
There are 20 menu fields in most slots and 21 in French, including biography strings.
Font names, sizes, game logic and the protected English base remain outside
the editor. The existing Polish reference counts above apply to older profiles.
