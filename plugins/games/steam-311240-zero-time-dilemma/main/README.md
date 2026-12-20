# Zero Escape: Zero Time Dilemma

For the Steam Windows edition choose the manual **English, graphics and source role IDs** recipe (1.9.0) with vn_zero_escape_cfsi 1.9.0. Select the original 00000000.cfsi.

The archive contains 14,169 English subtitle entries, 916 interface fields and four fallback texts. Script records identify 13,400 speakers by name and 140 by numeric RTZ slot only. The numeric labels are not identities. The remaining 247 zero slots and 382 lines without a confirmed actor route stay blank. Five minigame scripts provide 175 of the names. The map 40 minigame 02 trigger has not been tested in play.

Graphics include 3,089 images and 19 bitmap fonts. Preserve dimensions, font metrics and block palettes. The native round trip does not verify game rendering. The earlier automatic selection is unchanged.

## Original recipe

Enable this profile and the plain CFSI format provider. Import the exact Windows
`00000000.cfsi` associated with [Steam app 311240](https://store.steampowered.com/app/311240/) and select English. Export
targets the same English subtitle slot and selected graphics in that archive.

This profile covers 35 English subtitle tables with 14,169 editable text
entries. For 7,424 entries the original event scripts associate the subtitle ID
with an actor slot, which is resolved to a unique native character asset name.
The displayed names use the native labels. The remaining entries have no
qualified named actor link.

The archive contains 3,087 DDS textures and two PNGs. DDS edits retain the
dimensions, header and pixel format. Large textures are presented as tiles. DXT1 and DXT5 edits must fit their original
block palettes. Reduced-depth textures also require exactly representable
colors. Lower mip levels are regenerated in the original encoding when a
four-level texture is edited. Models, audio, non-subtitle databases, font
coverage and in-game operation are outside the verification.

Format references are the original authors’ [CFSI archive analysis](https://github.com/morgana-x/ZeroEscape_CFSI_Lib),
[subtitle table analysis](https://github.com/morgana-x/ZeroEscape_ZTD_BIN_Extract),
and [RTZ disassembler](https://github.com/enler/RTZParser). The provider
implements the observed structures independently. All game assets and speaker
associations are read from the user’s local copy.

The 1.1.0 recipe adds 916 English interface and help values from the embedded GNU catalog. It retains lookup keys, metadata, hash table and original controller symbols. Five source databases remain preserved. Saved projects can still use the original recipe.
