# Milk inside a bag of milk — base dialogue and graphics (partial)


Version **1.2.0** adds the native DIB32 icon to the existing PNG bindings
and requires `vn_renpy_container` **1.27.0** or newer. The complete selected
profile imported 171 images and 379 editable dialogue fields. It preserved
290 native speaker associations across three identifiers. A joint test
changed one named line and the newly admitted icon, recovered both on
fresh native read, and verified the other 281 archive members and all
original files. No-op output was byte-identical for both files.

The combined 1.1.0 profile was qualified on Windows with 2 base RPYC documents (379 editable fields) and 170 PNG images. Both native sources round-tripped byte-for-byte in no-op; one previously protected text field and one PNG were changed and reread, with all other 282 archive members or loose files and original inputs unchanged. Synthetic tests also passed on Linux. Other language branches and the technical RPYMC remain outside this profile; game execution, runtime and fonts were not tested.

## Earlier graphics-only evidence

# Milk inside a bag of milk inside a bag of milk: PNG graphics

Optional, disabled, GPL-3.0-only data-only profile for the exact Steam Windows
app 1392820 source hashes. Enable this profile and the separate
`vn_renpy_container` engine. The profile contains no game assets or code.

It selects 169 PNG images in `game/archive.rpa` and one loose PNG. All 170
passed raster decoding and no-op encoding; the archive passed a byte-identical
no-op and an edited-member rebuild. A full native host import selected 170
images; no-op export preserved both source files, and separate edits to an
archived and a loose PNG were read back through the host. The original game
files were checked unchanged. Different game builds require separate testing.

The earlier graphics-only qualification did not cover dialogue, audio, fonts or full localization. No game
or launcher was executed; behavior of modified files in the game is unverified.
The existing Ren'Py codec documents its source and license review. Local
fingerprints identify inputs only and do not grant asset redistribution rights.

## Complete selected native-host verification

Version 1.2.0 was verified across every asset selected by this exact
recipe: 2 native dialogue documents,
379 editable fields, 290 native actor links,
and 171 images (171 decoded views).
Every one of the 2 pinned source files survived a
byte-identical full no-op. A combined export changed one field in every
writable document (2 documents) and one
native image, then passed a fresh native readback. Original hashes stayed
unchanged. This supersedes earlier sample-only host qualifications above.

Native actor links retain source aliases. They do not establish a display-name
or VNDB identity mapping.
Source branches and formats excluded by the recipe
remain excluded; this proof does not establish generated-text completeness,
game runtime acceptance, or rendered font support. No game was launched.

## English native recipe 2.0

Verified native import, edit, export and fresh read for the selected English story and shared UI. Includes inventoried game images. Original character identifiers are preserved, including unnamed speakers.
Requires SDK 2.25.1 and `vn_renpy_container` 1.33.0.

Installed-game detection prefers the English 2.0 recipe when every file it
requires has the expected checksum. The original 1.2 recipe remains available
for manual import and saved projects.
