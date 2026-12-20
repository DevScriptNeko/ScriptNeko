# GNOSIA for Windows

Enable `vn_unity_container`, `vn_gnosia_tables` and `profile_gnosia_tables`.
Select English and the local artwork profile (1.2). It targets Steam app
1608290, depot 1608291, build 20264817. The optional older graphics-only
plugin can stay disabled. Earlier English profiles remain available manually.

## Text and roles

Edit the 9,544 English fields in the 22 language tables. Keep numbered
braces, percent tokens and backslash escapes in order. A vertical bar splits
speech in the game and is rejected. Japanese and Chinese cells stay intact.

430 rows have a fixed name. Bracketed labels describe template owners,
runtime slots or masked roles. They do not identify a fixed speaker.
Use the scene for context before choosing a name. The engine guide lists
the label categories. Compiled strings and font replacement are outside
this profile.

## Artwork

Keep all 25 source files together. The paired player files provide 28 images.
The 17 local art bundles add 997 textures, including interface art for three
languages. Preserve dimensions. Edit Alpha8 masks in opaque grayscale. BC1
and BC3 edits must use each block’s existing palette. Check individual mip
levels and tiles. Unity defaults and a zero-size placeholder remain untouched.

Export the entire set together. The exporter updates bundle lengths and
nonzero CRCs, both catalogue copies and their cache marker. It leaves sound
bundles and the persistent Unity cache untouched. Offline file verification
does not establish the running game's cache selection or glyph coverage.
