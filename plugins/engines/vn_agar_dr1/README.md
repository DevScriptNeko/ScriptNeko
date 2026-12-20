# Danganronpa 1, English text and static artwork

Use the original Windows data from local build 1312478 (413411) for app 413410. Enable `vn_agar`, `vn_agar_dr1` and `profile_danganronpa1_combined`. The added profile requires four pinned WADs, including both keyboard variants. The earlier direct LIN recipe stays independent.

## Script and character coverage

The recipe exposes 51,410 nonblank lines from 1,871 LIN2 files, 2,600 entries from 65 PakText files, and 141 English system strings from the common localization table. Twelve blank LIN rows, 748 blank PakText rows and 16 other system entries remain untouched. System entries use the existing bounded global-strings format. LIN2 and PakText retain their exact UTF-16LE byte lengths, line break structure and native controls. Display names describe the original US edition. Editing the name artwork or profile text does not change those source annotations.

A line has an explicit local speaker in 15,739 cases. Of these, 417 have a following portrait with the same character ID and either no voice or a matching voice. This last group uses the separate 1.2 recipe and preserves all earlier 1.0 and 1.1 labels. Another 12,119 have a matching local sprite and voice ID. The 1.1 recipe uses a separate LIN format and preserves all previous annotations. It can skip animation, music, sound effects, trial camera, screen flash and UI instructions in the same statement. An unknown opcode, a script invocation or a control-flow boundary ends this search. A standalone voice, a sprite alone, or a previous line cannot supply a label. A native anonymous mark stays anonymous. The three-digit values in file names are not cast IDs. The separate earlier command dialect in e10_000_137.lin retains all 17 texts without assigning names.

The ten script banks contain 307 secondary LIN records. Edits are checked against the exact direct files and synchronized to every matching slot. One slot has two indistinguishable sources. Apply exactly the same translation to `e06_000_153.lin` and `e06_007_153.lin` or leave both unchanged. A conflicting replacement fails before output. Native padding stays fixed.

## Images

There are 1,624 direct TGA images, 9,002 in first-level packages and 2,987 at a second package level. The 18 icon frames include direct PNGs, all five Windows icon frames and the four PNG representations inside the ICNS. Two legacy ICNS bitmap representations and their masks are retained unchanged. Indexed images use the existing palette. Keep dimensions, native masks and supported color channels intact. Compositions, animation, 3D model interiors, audio and movies are outside this recipe. The presence of an image does not establish how the game draws it.

## Evidence and references

The script instruction lengths are checked against native boundaries and ordered text references. The 32 English nameplate images were reviewed locally and the first 15 compared with the English profile table. One display label uses a shorter name than its profile. Script identifiers above 22 do not always match image positions. Unverified identifiers have no assigned name.

Reference descriptions were consulted for format facts only. [HyoutaTools LIN](https://github.com/AdmiralCurtiss/HyoutaTools/blob/fe3d23dd0094c20ecee7e078d27e015a1fbf0d32/HyoutaToolsLib/DanganRonpa/Lin/LIN.cs) and its [character ID helper](https://github.com/AdmiralCurtiss/HyoutaTools/blob/fe3d23dd0094c20ecee7e078d27e015a1fbf0d32/HyoutaToolsLib/DanganRonpa/DanganUtil.cs) are covered by the [project MIT license](https://github.com/AdmiralCurtiss/HyoutaTools/blob/fe3d23dd0094c20ecee7e078d27e015a1fbf0d32/LICENSE). [Spiral's DR1 format notes in source](https://github.com/SpiralFramework/Spiral/blob/f43cfdc845deabaecfc1183a16f77370faf8ec60/formats/src/main/kotlin/info/spiralframework/formats/game/hpa/DR1.kt) were checked alongside its [GPLv3 license](https://github.com/SpiralFramework/Spiral/blob/f43cfdc845deabaecfc1183a16f77370faf8ec60/LICENSE). No upstream implementation or game assets are bundled. This extension uses GPL-3.0-only.

Native edits and host exports were tested on disposable local copies. Host tests included all text and a sample of graphics, with unchanged exports compared against all four full source hashes. Runtime rendering and installers remain unverified. Automatic selection was checked in isolation with simulated Steam discovery and the companion version selection patch.
