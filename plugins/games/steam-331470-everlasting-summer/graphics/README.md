# Everlasting Summer — Russian base dialogue and graphics (partial)

This disabled profile requires SDK 2.24 or later and admits Russian as the source language when importing dialogue. It selects 13 base scenario RPYC files with 24,142 editable fields and 1,537 PNG/JPEG images. Fifteen other inspected base/auxiliary RPYC files contain no projected fields and are outside the profile. Other language branches are not mixed with the Russian base.

The prior 1.1.0 exact-source selection passed a full Windows host import and byte-identical no-op; one previously protected field and one PNG edit were rebuilt and reread, with 1,919 other archive members or loose files and all original inputs unchanged. A separate private `ru → pl` host sample passed. Version 1.2.0 preserves the same native sources and rules and adds source-locale admission. Runtime behavior, dynamic text and fonts are unverified; JPEG edits may be refused.

## Earlier graphics-only evidence

# Everlasting Summer: PNG and JPEG graphics

Optional, disabled, GPL-3.0-only data-only profile for the exact Steam Windows
app 331470 source hashes. Enable this profile and the separate
`vn_renpy_container` engine. The profile contains no game assets or code.

It selects 1,535 PNG/JPEG images in `game/archive.rpa` and two loose JPEGs.
All 1,537 passed raster decoding and no-op encoding; the archive passed a
byte-identical no-op and an edited-member rebuild. A full native host import
selected 1,537 images, no-op export preserved all source files, and an archived
PNG edit was read back through the host. The original game files were checked
unchanged. PNG edits retain geometry; JPEG replacements can be refused when
pixels are not exactly representable. Edited JPEG behavior is not validated.
Different game builds require separate testing.

The earlier graphics-only qualification did not cover dialogue, audio, fonts or full localization. No game
or launcher was executed; behavior of modified files in the game is unverified.
The existing Ren'Py codec documents its source and license review. Local
fingerprints identify inputs only and do not grant asset redistribution rights.

## Complete selected native-host verification

Version 1.2.0 was verified across every asset selected by this exact
recipe: 13 native dialogue documents,
24,142 editable fields, 11,821 native actor links,
and 1,537 images (1,537 decoded views).
Every one of the 16 pinned source files survived a
byte-identical full no-op. A combined export changed one field in every
writable document (13 documents) and one
native image, then passed a fresh native readback. Original hashes stayed
unchanged. This supersedes earlier sample-only host qualifications above.

Native actor links retain source aliases. They do not establish a display-name
or VNDB identity mapping.
Source branches and formats excluded by the recipe
remain excluded; this proof does not establish generated-text completeness,
game runtime acceptance, or rendered font support. No game was launched.

The authored-speaker recipe reads locale names from the two exact installed local declarations and copies those inputs unchanged on export.

The four Zhenya side-story roles follow the original scene's dynamic character initialization. The English edition also pins and preserves that original declaration script.


This optional edition adds the qualified interface tables and screens. The nested licensing record, names, graphics and previous recipes remain intact. The opening video remains outside this profile.

The optional guarded opening accepts `scriptneko-everlasting/opening.ogv` from the patch creator. Capture the original loose OGV in the project first. A separately prepared Theora edit must preserve the exact original Vorbis stream, three Ogg stream identities, original frame clocks and Skeleton seek times.
