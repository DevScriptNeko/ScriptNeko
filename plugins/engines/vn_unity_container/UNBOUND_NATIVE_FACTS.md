# A Space for the Unbound native format facts

Steam application reference: **1201270**. Source admission uses exact local
Windows file hashes, not an assumed match to every store/depot version.
The installed serialized layout is Unity **2020.3.31f1**.

## Editable source scope

- 11,323 English I2 fields expose 14,134 visible literal fragments. Markup,
  substitutions, timing commands, field metadata and other languages are frozen.
- 2,081 initial uGUI/TMP components in 102 SerializedFiles expose another 2,288
  fragments. Script references, Graphic/MaskableGraphic prefixes, FontData and
  suffix extents are independently qualified. Empty labels stay unchanged.
- 12,254 I2 fragments have explicit source SAY-description character labels.
  No identity is inferred from prose, pictures or numerical coincidence.
- All 13,534 positive Texture2D objects expose 13,613 native mip/frame views.
  RGB24 stays opaque; Alpha8 is edited as an opaque grayscale mask. The two
  empty texture objects have no source pixels and remain unchanged.

## One physical owner

The complete recipe has 300 files and 200 logical sources. Existing image
sources remain hash-pinned. `resources.assets` combines English I2, images and
initial UI; `sharedassets0.assets` combines images and initial UI. The writer
applies UI to the child writer's output, preserving its earlier changes.
One hundred UI-only levels use the normal single-file archive API.

Native append writers preserve resource prefixes, object identities, unknown
fields and all unselected objects. Separate bounded variants handle complete
image growth; legacy codec limits and SDK 8 MiB per-read guards are unchanged.
Large replacement streams are read in small chunks. Changed source snapshots,
opaque fields, script identities, aliases or callback mappings are rejected.

## Evidence and limits

Qualification combines whole-gallery normal SDK edits/fresh import, whole-UI
normal SDK edits/fresh import, native edits of every UI-containing file and
all-image/I2/UI mixed edits in both shared physical owners. Native no-op files
are byte-identical. Current recipe, sources and used codec hashes are checked
against these proofs before publication. Private test data are not plugin files.

Select English in game after export; this replaces the English slot. No new
language-menu entry or font is installed. Native data round trips do not certify
gameplay, shader rendering, target glyphs or typography. No game, managed game
assembly or script is executed during format qualification.

## Independent implementation

Native object layouts and localization calls were inspected as inert data from
the pinned installation. Public markup facts were compared with the MIT-licensed
[Fungus source at fd6dd570](https://github.com/snozbot/fungus/tree/fd6dd570c10a73dd57f7385afe8c04fa541fb62c),
including TextTagParser, Flowchart and SayDialog. This is a reference for control
roles, not a claim that the installed game uses exactly that upstream revision.
No implementation was copied from the game or the reference project. The
provider uses independently written GPL-3.0-only ScriptNeko SDK code. Original
game assets, dialogue, fonts and keys are not redistributed.
