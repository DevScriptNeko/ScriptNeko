# The Great Ace Attorney Chronicles, Steam 1158850, build 11420760

The isolated candidate adds `vn_gaa_chronicles` and `profile_gaa_chronicles:en-11420760` version 1.0.0. Enable the existing `vn_mt_gmd` provider too. The prior loose GMD recipe is unchanged. This edition preserves all 121 of its loose files, including Japanese companion files. New archive coverage targets English and shared data. The profile uses 1,902 sources for 1,912 pinned files.

## Direct speaker bindings

The GO and BB chapter packages read the localized name slots from their own msg_title_eng archives. The name tables remain read-only dependencies, so each translated page retains a stable identity and a verified speaker projection. The tables have respectively 82 and 106 slots. No game names, dialogue payloads or image pixels are bundled. The page key includes the section and original PAGE index. The editor keeps leading/trailing script controls outside the translated field and validates all internal control tokens in order.

* Of 67,066 visible scenario pages, 65,468 receive the name stored in the localized slot. This includes 337 intentionally obscured display names. Another 1,292 commands address empty name slots.
* 65,839 pages have an E041 operand pair. Another 921 have the matching pair on E260 (398), E521 (460) or E541 (63). Every alternate pair also occurs on E041 within that same game. No name is inferred from adjacent speakers or depicted character models.
* The remaining 306 pages include 111 headings with E042 and 195 notifications marked by E103, E105 or E111. The profile leaves them unlabelled.
* A further 7,103 units cover menus, UI, captions and the earlier loose GMD selection. The two title name tables are intentionally excluded from edits.

## Texture scope and limitations

All 4,820 English and shared flat TEX files (1,373 loose, 3,447 in ARC files) were expanded and decoded to raw pixel channels. All mip levels are separate views. Five 4096-square surfaces are tiled. The 7,992 levels yield 8,002 PNG views. The technical six-face DefaultCube_CM texture, Japanese-only archive resources, game code, fonts as typefaces and videos are outside this scope.

The editor exposes storage channels. It does not simulate the game's rendering shaders. For example, a 0x2A BC7 source may need a YCbCr shader for its on-screen appearance. BC1 uses exact selectors from the original palette of each block. BC7 edits require representable two-color blocks or reusable source blocks. Other blocks are retained. The renderer and translated font glyphs were not tested.

## Reproduction

The following checks run from the project root using the local Steam files. The mixed host exports and image trials use isolated temporary folders on Z:. The additional scan compares file and member signatures and looks for readable strings in GUI layouts and timelines. Two apparent phrases were surrounded by interface property and sequence identifiers. No separate unbound English dialogue archive or supported image signature was found. This is static evidence and does not establish runtime reachability.

```powershell
.venv/Scripts/python -B -X utf8 staging/coverage_next/ace1158850/checks.py
.venv/Scripts/python -B -X utf8 staging/coverage_next/ace1158850/surfaces.py
.venv/Scripts/python -B -X utf8 staging/coverage_next/ace1158850/additional.py
.venv/Scripts/python -B -X utf8 staging/coverage_next/ace1158850/mixed.py
.venv/Scripts/python -B -X utf8 staging/coverage_next/ace1158850/images.py
```

The staged evidence files are bindings.json, surfaces.json, additional.json, text.json and images.json. The combined host test edited and reopened all 74,169 text fields and one texture in the same export. A no-op reproduced all 140 files byte for byte. The independent image run edited 13 textures spanning all five storage tags and verified 39 frames after a fresh import. The build script regenerates only the separate provider and profile in this staging folder.

## Format references and licensing

Reviewed the [Kuriimu2 GPLv3 license](https://github.com/FanTranslatorsInternational/Kuriimu2/blob/6babcdc3562975f445f258f0b7f1d9bd8e5e2a83/LICENSE.md), [MT texture fields and PC format table](https://github.com/FanTranslatorsInternational/Kuriimu2/blob/6babcdc3562975f445f258f0b7f1d9bd8e5e2a83/plugins/Capcom/plugin_mt_framework/Images/MtTexSupport.cs), [MT texture reader](https://github.com/FanTranslatorsInternational/Kuriimu2/blob/6babcdc3562975f445f258f0b7f1d9bd8e5e2a83/plugins/Capcom/plugin_mt_framework/Images/MtTex.cs), [ARC archive layout](https://github.com/FanTranslatorsInternational/Kuriimu2/blob/6babcdc3562975f445f258f0b7f1d9bd8e5e2a83/plugins/Capcom/plugin_mt_framework/Archives/MtArc.cs) and [GMDv2 layout](https://github.com/FanTranslatorsInternational/Kuriimu2/blob/6babcdc3562975f445f258f0b7f1d9bd8e5e2a83/plugins/Capcom/plugin_mt_framework/Texts/Gmdv2.cs). No external implementation was copied or run. The local ScriptNeko ARC and GMD modules retain their MIT license in LICENSE-MIT. The local ScriptNeko BC7 module and new implementation are GPL-3.0-only. The short extended ARC size variant was accepted only after checking contiguous 25-bit expanded lengths, bounded standard zlib streams and complete native texture extents.
