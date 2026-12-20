# Shining Song Starnova: base text and graphics (partial)

Optional, disabled, GPL-3.0-only data-only profile for the exact Steam Windows
app 675240 source hashes. Enable this profile and the separate
`vn_renpy_container` engine. It selects eight loose compiled base scripts with
36,745 direct editable fields in addition to graphics. The remaining three
loose scripts have no projected fields. The original archived RPY scripts are
not read as executable code. The profile contains no game assets or code.

It selects 3,978 images (3,851 PNG and 127 JPEG) from two RPA archives. All
passed raster decoding and no-op encoding; each selected archive passed a
byte-identical no-op and an edited-member rebuild. A full native host import
selected all 3,978 images, no-op export preserved all sources, and an archived
PNG edit was read back through the host. Original game files were checked
unchanged. Different builds require separate testing.

PNG edits retain geometry. JPEG replacements can be refused when pixels are
not exactly representable; edited JPEG behavior has not been validated. This
profile does not establish support for dynamic text, audio, fonts or complete
localization. Synthetic combined host tests passed on Windows and Linux. A
full Windows host imported all eight script documents and 3,978 graphics,
preserved all ten source files byte-for-byte in no-op, and simultaneously
rebuilt a dialogue in the large `common.rpyc` and one PNG. It reread both
edits and verified all other 3,997 native members or loose files and the
original game inputs unchanged. No game or launcher
was executed; behavior of modified files in the game is unverified. The existing
Ren'Py codec documents its source and license review. Fingerprints identify
inputs only and grant no redistribution rights.

## Complete selected native-host verification

Version 1.1.0 was verified across every asset selected by this exact
recipe: 8 native dialogue documents,
36,745 editable fields, 24,573 native actor links,
and 3,978 images (4,009 decoded views).
Every one of the 10 pinned source files survived a
byte-identical full no-op. A combined export changed one field in every
writable document (8 documents) and one
native image, then passed a fresh native readback. Original hashes stayed
unchanged. This supersedes earlier sample-only host qualifications above.

Native actor links retain source aliases. They do not establish a display-name
or VNDB identity mapping.
Source branches and formats excluded by the recipe
remain excluded; this proof does not establish generated-text completeness,
game runtime acceptance, or rendered font support. No game was launched.

## Source character names in version 1.2.0

This exact Steam Windows English recipe derives display labels locally from the
pinned compiled `game/init.rpyc` declarations. It resolves 24,488 actor links
and preserves 85 intentionally nameless source associations. The declaration
file remains byte-identical after export. The earlier recipe remains available
for existing workspaces. The 36,745 selected text fields and 3,978 raster images
remain available. Screen configuration, movies and game rendering are outside
this recipe.

## Native screen labels in version 1.3.0

The next exact recipe adds 37 editable labels from the pinned installed screen
script. All previous actor, story and raster projections remain available.
The opening and closing video variants contain titles or credits baked into
their frames and have no separate subtitle track. The publisher logo sequence,
option data outside admitted screen literals and game rendering are also outside
this recipe. Earlier workspace recipes remain registered.

## Progress caption in version 1.4.0

The new exact recipe adds the gallery completion caption as the 38th screen
field. It retains the completion interpolation and the literal percent sign.
The three prior recipes stay registered for existing workspaces. Opening and
ending video titles are composited into the frames and remain outside this profile.
