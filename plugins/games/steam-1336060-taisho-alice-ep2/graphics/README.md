# TAISHO x ALICE episode 2: qualified graphics

GPL-3.0-only; data-only version 1.0.0; API 2 / SDK 2.20.0; disabled by default.
Enable the separate `vn_pjadv` 1.0.0 engine as well. The package contains
configuration, names and fingerprints, with no code or original assets.

The title is identified by its [official Steam page](https://store.steampowered.com/app/1336060/).
This profile pins the exact observed Windows `graphic.dat` and `archivesyse.dat`
SHA-256 values. Depot/build metadata was not supplied. A different source
fails fingerprint validation. Select the folder containing those files.

The selection covers **1640 qualified native images**: 1553
from the common graphics archive and 87 from English UI.
Every selected native image decoded and passed byte-exact empty/equal no-op.
The profile explicitly excludes 31 candidates, including 6
ambiguous duplicate-native-name slots. It does not
change the game's runtime UI-language selection; Japanese/Chinese UI archives
are outside this profile.

Both complete archives passed a byte-identical no-op into SHA-256 sinks.
Representative one-pixel native EPA edits were reparsed for exact pixels,
then rebuilt into PAC2 using an append-only writer. Entire original payload
bodies retained their SHA-256; unselected member states and ordering were exact.
Full original source SHA-256, size, modification time and file identity remained
unchanged. Qualification used one user-authorized temporary C archive copy at a
time; all such copies were deleted. No game executable was run or modified.

Supported EPA images have mode1, zero reserved fields, BGR24/BGRA32 planar
channels and bounded ordinary compression. New native output uses literal runs,
keeps the exact original header and canvas and may be larger. BGR24 refuses
alpha changes. Indexed/paletted, 16-bit, offset-mode2, malformed or trailing
variants remain excluded. Any separately selected standard raster is delegated
to the public host raster codec and obeys its native representability limits.

Only a source that needs it uses the explicit PAC2 ordinal-collision variant.
Such records have distinct public paths such as
`__pac2_member_001113/original.EPA`; this is not a filesystem rename. Native
names, name-table bytes and directory order remain unchanged. Native lookup
precedence is unverified, so all duplicate-name slots stay passthrough and are
not editable. Unique records retain their original public names.

This is a **graphics-only** profile. It supplies no dialogue parser, scenario
or textdata transformation, animation/BNM/DEF semantics, audio/video editing,
font handling, compositing interpretation or game-runtime certification.
The engine's `FORMAT_FACTS.md` records pinned primary sources, their per-file
licenses and the compression/function gate. No XOR reversal or key extraction
is implemented. Runtime rendering and acceptance require a separate check.

Owned synthetic tests cover malformed inputs, snapshots, callbacks, dimensions,
backreferences, no-op/edit/rebuild and the host graphics workflow. The package's
license grants no rights to original game assets or a translation. VNDB identity
is omitted because it was not independently verified for this exact title.
