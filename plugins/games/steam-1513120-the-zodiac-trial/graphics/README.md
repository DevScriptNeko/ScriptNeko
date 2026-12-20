# The Zodiac Trial

Optional English-source profile **1.2.0** for a locally verified Windows file
set associated with [Steam app 1513120](https://store.steampowered.com/app/1513120/).
Each selected file must match its SHA-256 pin. Enable
`vn_renpy_container` **1.25.0** and `resource_loose_raster` **1.0.0**.

- **Dialogue** — 32,450 editable English literals in 23 compiled/source pairs.
  23,570 units carry one of 33 authored Ren'Py speaker identifiers. Narration,
  choices and other unattributed units retain their native absence of a speaker.
- **Graphics** — 1,021 PNG/JPEG files. Six JPEG files retain their original
  `.png` extension. JPEG edits require exact native representability.
- **Export** — each changed script retains the original compiled trailer and
  inactive slot and requires its exact unchanged source RPY counterpart.
  Only admitted literal payloads may be edited.

The opted-in Ren'Py 7.4.1.1270 variant recognises the verified Say and Menu
statement-start references. It exposes 8,808 additional literal fields
compared with the previous paired dialect on this source set. The older
configuration remains available for already-created workspaces.

A Windows test on the whole profile imported 23 scripts and 1,021 images.
All 1,067 files matched byte for byte after no-op export. A combined native
export changed only the selected dialogue and image files. A fresh read
confirmed the edit and preserved the speaker. A separate test exercised a
previously unavailable line. Game execution, dynamic text, fonts and resolved
display-name mapping are outside this verification.

New declarative profile contributions are GPL-3.0-only. See LICENSE.

## Native actor names in version 1.3.0

The newer exact-source recipe requires the Ren’Py provider 1.41.0 and is
preferred for automatic detection. It resolves 23,570 speaker fields across
all 33 observed identifiers. The definitions are parsed inertly from the
installed `game/script.rpy`; the verified compiled definitions agree.
The original .rpy files are retained. Only compiled literal changes enter
the native outputs.

The recipe imported 23 dialogue documents and 1,021 images and reproduced all
1,067 files byte for byte without edits. One edit per dialogue document and
one image edit passed the same export and fresh native readback. The earlier
recipe remains available. Screen/UI literals, optional translation tables and
font rendering remain outside the verified scope for this revision.

## Base screens in version 1.4.0

The exact Windows default branch now includes 89 base screen fields.
The full SDK run imported 32,539 text fields and all 1,021 images. It
reopened every edited script and a changed image and preserved all 1,069
files on a no-op. The optional alternate English branch has explicit blank
entries and remains outside this recipe. The earlier recipes remain available.


## Options and puzzle prompts (1.5.0)

A new recipe identity adds twelve live puzzle prompts and the two authored
options fields used for the window title and About copy. The About definition
wins the installed init priorities. The 89 base screen units and all previous
story/speaker keys retain their projection. Original source pairs remain fixed
and the alternate English template is outside this recipe. The installed
usual menu does not expose a direct About link.


## Main-menu notification text (1.6.0)

Two locked gallery/interview hotspot actions contribute their literal
notification messages. The original action call, hotspot geometry, lock
requirements, sibling lookup data and 89 prior screen fields are preserved.


## Default engine interface module (1.7.0)

The exact installed Ren'Py common translation module contributes 300 selected
default-language interface fields, including engine confirmation and accessibility
labels. Two control-only or unsupported engine records remain byte-identical.
Only compiled translation values can change. The original lookup keys, language,
opaque bytecode and matching source module stay fixed. Stock or computed UI text
outside this module and game runtime rendering are outside qualification.
