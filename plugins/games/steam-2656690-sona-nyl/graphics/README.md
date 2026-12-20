# Sona-Nyl of the Violet Shadows Refrain

Optional profile **1.2.0** for the exact Windows source set associated with
Steam app 2656690. Enable `vn_renpy_container` **1.28.0** or newer. The profile
requires SHA-256 pinned `game/scenario.rpa` and `game/images.rpa`.

- **Dialogue** — 25,892 editable statements across 140 compiled members.
  The adjacent name marker and line break associate 7,586 lines with 28
  native character names. Other lines retain their native absence of a
  confirmed speaker.
- **Caret boundaries** — 9,733 additional lines are editable. Each literal
  caret stays in the same order and retains its surrounding nonempty text
  boundaries. The older plain-only variant remains available for existing
  projects. Unqualified angle forms and a tab-containing line stay untouched.
- **Graphics** — 2,676 native PNG members with their original geometry.
- **Export** — changes both duplicate text fields together. The speaker
  marker, other compiled instructions, inactive slot and provenance
  trailer remain intact.

Windows RAM-disk tests imported the whole selected profile and verified
byte-identical no-op output for both archives. A combined export changed one
attributed caret-delimited line and one PNG. Fresh reads recovered both edits
and the same character name. The original archive payload prefixes and source
files stayed byte-identical. Separately, one actual edit per positive scenario
document confirmed that only its two selected fields changed.

Fonts, runtime behavior, generated text, and other script roles remain outside
this verification. No original game content is included. See LICENSE.


Version 1.3 adds 25 fields in the window options, standard screens, save/load, newspaper and bonus-story screens. Its native RenPy UI codec requires SDK 2.25.1 or later. The previous 1.2 recipe is preserved.

Version 1.4 adds 84 individually editable encyclopedia body fields. The game derives link IDs from entry names, so names, category keys and links remain unchanged. Every edited body retains its native text controls and line breaks.

Version 1.5 adds dialogue with native pause or continuation instructions. Existing controls remain in their original order with the same spacing and terminal behaviour.

Version 1.6 adds 106 source speaker links through a literal native timing instruction in the exact scenario archive. An ordinary mixed export verified a newly attributed dialogue and PNG. Enable Ren'Py provider 1.93.0 or newer. Prior recipes remain available for manual selection and for existing projects.

Version 1.7 optionally accepts separately edited VP9/Opus WebM opening and credits. Use the two reserved relative paths scriptneko-sona/mov/0001.webm and scriptneko-sona/mov/0003.webm in the patch creator. The host requires its pinned local FFmpeg and FFprobe when a prepared clip is supplied. The native copy preserves original Opus packets, trim, decoded audio and video frame timing. An unchanged clip remains byte-identical. The verified preparation uses lossy VP9 video encoding. Earlier profiles remain available for manual selection and existing projects.
