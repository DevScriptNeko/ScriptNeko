# Tokyo Babel

Exact Windows Steam-associated English recipe. Enable `vn_propeller_plain`
1.1.0 or newer. Sources remain pinned to the inspected native archives.

The profile imports 29,968 native MSC text/choice units and 14,421 immediate
native voice-group links. Eight groups use independently matched publisher
cast spellings; other groups retain their native identifiers. Text targets
must use CP932 and preserve native inline markup.

All 6,526 observed MGR image members are covered, with 12,255 native BMP frames
and 12,260 editable views. Ordinary indexed/BGR/BGRA frames retain their native
bit depth. Indexed edits must fit 256 colors. The 3,786 by 4,604 BGRA32 image uses
six spatial PNG tiles without increasing the legacy codec's frame limits.
Tile edits rebuild the original single frame and retain its dimensions,
header, padding, trailer and every unselected pixel.

The full 24-archive filesystem host imported all 99 MSC documents and all 6,526
images. Native no-op matched all 24 original file hashes. A mixed export
changed all 70 text-bearing documents plus the large tiled image; fresh native
reads confirmed text, voice groups and edited pixels. Additional earlier
mixed tests cover indexed, 24-bit and 32-bit ordinary frames. Original game
files remained unchanged, and no game was executed.

In recipe 1.1, audio, video, nested archives, font behavior and runtime acceptance remain
outside qualification. The plugin contains metadata only and no game assets.
Independent code and profiles are GPL-3.0-only.


## Recipe 1.3

The installed-game chooser selects this recipe when all 30 original files
match the Windows Steam edition fingerprints. Previous versions remain
available for projects saved with those recipes.

The 211 graphics duplicated inside `k.mpk` appear only once in the editor.
Saving a graphic updates both native copies without adding a second archive.
An unchanged export retains the original file bytes.

To include an externally prepared movie, add it in the patch creator under
`scriptneko-tokyo-babel/`. The supported filenames are `tbop.mpk`,
`edly.mpk`, `edrg.mpk`, `edsr.mpk`, `edst.mpk`, and `logo.mpk`.
These are MPEG-1 Program Streams with game-specific names. A prepared file
must retain the original length, packet layout, timing and audio.
Only the documented native picture spans can change. The standard installer
includes the verified changes as file deltas and supports backups and restore.

Prepared movies require the approved local Windows FFmpeg and matching
FFprobe. Set `SCRIPTNEKO_TOKYO_BABEL_TRUSTED_FFMPEG` to that FFmpeg executable.
Movie preparation is separate from the dialogue and graphics editors.
The plugin includes no originals, prepared game media or FFmpeg binaries.

## Recipe 1.4

Eight message commands preceded by two same-group native voice clips gain their native speaker identity. Archive pins, graphic rules and prepared movie handling are inherited from recipe 1.3.

## Recipe 1.5

Includes all 922 editable JPEG thumbnails in the nine original ViX catalogs. Catalog edits preserve dimensions and original metadata. The prepared movie workflow remains available.

## Recipe 1.6

Adds guarded edits to four exact-width Windows settings labels and four native 16/32 px icon leaves. Exact unsigned stock is required. Existing scripts, MGR, ViX, and prepared MPEG sources remain available.
