# To the Moon — plain localization resources

This optional provider uses the unencrypted language archive that the Windows
game ships separately. It recognizes a bounded plain ZIP and preserves the
native member order, compression methods, timestamps, comments, central
metadata and contents of unedited members. A no-op copies the archive exactly.

The dialogue codec implements the observed subset of the public Ruby Marshal
4.8 layout as inert bytes. It does not invoke Ruby, instantiate game objects or
execute scripts. It exposes text fragments in event commands 101 and 401 and
associates explicit speaker labels with same-indent message continuations.
Known native inline tags, all unselected data and other language slots remain
in place. Unknown layout or text with unsupported controls remains outside the
editable subset.

Format sources include the [Ruby Marshal specification](https://docs.ruby-lang.org/en/3.2/marshal_rdoc.html)
and the [open-source Freebird engine fork](https://github.com/Ancurio/mkxp-freebird).
These are references, with no source code or original game assets bundled.
The separate RPG Maker XP encrypted base archive is outside this provider.

The optional expanded slot recipes also expose supported choice labels and inventory text. Native choice branches keep their original object references.

Expanded locale exports preserve the raw ZIP records of all untouched entries. Use the exact original plain lang.dat to apply a source-relative patch.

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
