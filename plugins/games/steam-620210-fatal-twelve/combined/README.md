# Fatal Twelve — Japanese scenario and graphics subset

The admitted source locale is Japanese (`ja`). Aggregate local script-category
census and exact source/member overlap establish this; an earlier byte-test
transport context did not identify the text language. This legacy 29-member
subset keeps 44 fields protected and omits another 29-field native member.
For new projects, use `profile_fatal_twelve_graphics`, the qualified
30-document Japanese recipe with 18,213 editable fields.


Enable `vn_renpy_container` 1.7.0 and this profile separately. Later provider versions must expose the codec versions and explicit variants pinned in `profiles.json`. The four required archive names and exact SHA-256 fingerprints are listed there. Other builds need separate qualification. Distribution is unknown.

This profile combines two previously qualified subsets: 3,134 PNG/JPEG images from three archives, and 18,140 editable literals from 29 compiled scenario files in the fourth archive. Another 44 compiled units remain opaque. No other game content or complete-game support is claimed.

The graphics subset contains 3,133 PNG files and one JPEG. PNG edits preserve native dimensions. The JPEG encoder accepts only edits that are exactly representable; other JPEG edits are refused.

All selected scenario files passed empty and equal render checks and a complete host import/no-op; one scenario member passed a generated edit, fresh import, preservation of the other members and delta reconstruction. The image subset has prior full-corpus decode/no-op and representative archive-edit checks. The combined four-source host flow is tested using owned synthetic data. All four source fingerprints were verified together on the same local installation. No game was launched.

No game assets, dialogue, executable, fonts or keys are included. Other images, text files, audio, code, unsupported syntax and runtime/font behavior remain outside this profile. The standalone graphics and dialogue profiles remain independently available.

## Complete selected native-host verification

Version 1.0.0 was verified across every asset selected by this exact
recipe: 29 native dialogue documents,
18,140 editable fields, 7,352 native actor links,
and 3,134 images (3,140 decoded views).
Every one of the 4 pinned source files survived a
byte-identical full no-op. A combined export changed one field in every
writable document (29 documents) and one
native image, then passed a fresh native readback. Original hashes stayed
unchanged. This supersedes earlier sample-only host qualifications above.

Native actor links retain source aliases. They do not establish a display-name
or VNDB identity mapping.
Source branches and formats excluded by the recipe
remain excluded; this proof does not establish generated-text completeness,
game runtime acceptance, or rendered font support. No game was launched.
