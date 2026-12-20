# MAMIYA: native English story/UI and lossless graphics

This optional data-only profile requires SDK **2.25.0** and the separate
`vn_tyrano_electron` provider **1.5.0 or later**. Enable both for the exact Steam
Windows app **1394930** edition. Source-language admission is **English**.

The inseparable source consists of `resources/app.asar`, `MAMIYA.exe` and
`version`, each pinned by SHA-256. The executable and version are read-only;
a different or missing runtime is rejected. This package contains none of them.

## Editable scope

| Content | Qualified scope |
| --- | --- |
| English text | 34,955 values in 145 files |
| Story literals | 34,766 |
| Native speaker links | 22,410 |
| UI and choices | 189 explicit-English ptext/glink/dialog text fields |
| Static PNG | 1,807 |
| JPEG | 751, with lossless PNG promotion at original member paths |
| APNG | 21 animations, 223 native patch rectangles |
| GIF displayed views | 2 images / 7 views, lossless PNG/APNG promotion |
| All images / views | 2,581 / 2,788 |

Select dialogue, images or both in the importer. Export creates new native files;
installed sources are never changed. The shared patcher can distribute native
changes through its ordinary host workflow. Unchanged runtime outputs do not
require modified executable payloads.

Only explicit English branches are exposed. Story controls, destinations, other
languages, dynamic expressions and opaque code remain immutable. Native malformed
per-line token tails are preserved without repair. UI text uses the original
engine's spacing and quoting rules; users edit normal logical spaces.

JPEG edits are stored as lossless PNG bytes under the original `.jpg` path.
The exact qualified Chromium loader selects the decoder from body signatures.
Untouched JPEGs remain byte exact; geometry, opaque alpha and supported color
metadata are retained. No generic JPEG guard is weakened. APNG views remain
native patch rectangles with original timing, positions, disposal, blend and
loop controls, rather than flattened animation composites.

## Read-only boundaries

The empty terminal duplicate `else` in `002_chapter/02_df.ks` has a separately
qualified native control contract and remains byte-preserved. Both native GIFs
are editable displayed views: geometry, timing, infinite loop and original
GIF/XMP metadata are retained through PNG/APNG bodies. Unselected displayed
frames stay exact. Launcher ICO/ICNS files remain read-only. Macro/plugin code,
unselected attributes, dynamic expressions and text outside explicit English
branches are not guessed or rewritten.

All 373 native KS files and the complete image inventory were inspected. Every
selected text target and all JPEGs passed native export and fresh SDK import.
The newly included framework PNG/JPEG/APNG images passed mixed text/image export;
original APNG patches have separate complete native proofs. Runtime files,
unselected archive members and installed sources remained exact. The game and
runtime were not launched. GPU behavior, fonts, gameplay and complete-localization
acceptance remain separate checks.

See [native contract facts](../../../engines/vn_tyrano_electron/MAMIYA_NATIVE_FACTS.md) for the
pinned primary Chromium references, archive gates and detailed limits. Original
profile metadata is GPL-3.0-only; that license grants no right to distribute the
game's original or modified resources.
