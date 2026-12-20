# Psychedelica of the Black Butterfly: qualified graphics

GPL-3.0-only; data-only version 1.0.0; API 2 / SDK 2.20.0; disabled by default.
Enable the separate `vn_filename_texture` 1.0.0 engine. No assets or code bundled.
The [official Steam title](https://store.steampowered.com/app/865820/) identifies
the Windows edition; depot/build metadata was not supplied. Every selected
native source file has an exact whole-file SHA-256 pin. Select the game folder.

The profile exposes **1319 qualified full-sheet images**:
78 loose common/English UI sheets and 1241 sheets in plain
PCK archives. 19 unsupported/ambiguous candidates remain unchanged.
Other language variants, script/audio containers and Exi archives with unsafe
unqualified native naming variants are outside the selection. A source with no
safe editable sheet is omitted. All duplicate native-name slots remain
passthrough; no native first/last lookup precedence is inferred.

Every selected sheet passed complete native decode and byte-identical
empty/equal no-op. Representative pixel edits reparsed to exact pixels while
retaining geometry, format/version and all Parts/Anime bytes. Parts records
are eight float32 values rather than native absolute-offset tables. Changed
pixel storage uses the documented plain BGRA representation; size may grow.
PCK no-op was byte exact; append-only rebuilds retained every old payload body
byte and all unselected records, names and ordering. The source-file signatures,
full SHA-256, sizes, modification times and identities remained unchanged.

Bounded actual host samples imported one qualified English UI or packed sheet,
then verified no-op and pixel-edited native export. These samples do not claim
a single host workspace was populated with all 1319 sheets.
All user-authorized C copies and temporary host outputs were deleted. No game
executable was run or modified.

This is graphics-only. It supplies no STSC dialogue semantics, font mappings,
animation/compositing interpretation or runtime certification. Only strict
LE20 BGRA Texture mode with the documented compression/layout is selected;
small/sigless, unknown or malformed variants remain excluded. The editor shows
the whole atlas, preserving its frame records. Any ordinal-prefixed public path
is a logical projection; native names are not renamed. The engine README records
exact primary sources, licensing/function gates and byte/allocation limits.
This licence grants no original asset or translation-distribution rights.
VNDB identity is omitted because it was not independently verified.
