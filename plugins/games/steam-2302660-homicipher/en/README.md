# Homicipher · Windows Steam 2302660

## Profile 1.2.0

Select **Homicipher - English dialogue, display names, controls and artwork** for the pinned Windows Steam package. The previous recipe remains available. The ScriptNeko providers are `resource_homicipher_en` and `vn_tyrano_electron`. The icon codec uses the bundled ICNS helpers in `vn_nknoevl_extra`.

The English projection covers 2,313 editable fields across 253 files. There are 1,913 scene fragments, 358 interface and credit fragments, 40 default strings and two mode labels. Dynamic expressions keep each variable reference in place. The 26 name defaults include the player name. Use short names to fit the original controls. Entered names and puzzle solutions remain under player control.

The 1,780 speaker links use the same local `sf.Cxx` keys as the editable defaults. A continuation retains its slot, a clear removes it and conditional paths must agree before the slot can continue. Anonymous displays, title cards, input prompts and narration retain no speaker. The dictionary, puzzle glyph IDs, encoded words and choice routing are protected.

The archive exposes 1,896 graphics with 1,911 editable frames and tiles. Preserve original image dimensions and icon alpha. Changed JPEG pixels are stored as opaque PNG under the original member path for the Electron 7.1.2 loader. The configuration GIF uses the existing PNG promotion codec. The ICO mask, ICNS metadata and mirror sizes are retained. The source archive is byte-identical on no-op export. Runtime layout, fonts and playback in the game have not been tested.

The adapter uses the existing ScriptNeko host, [Electron ASAR format documentation](https://github.com/electron/asar#format) and [TyranoScript project](https://github.com/ShikemokuMK/tyranoscript) as references. It reads inert text arguments, never runs game scripts, and contains no exported game assets.

## Earlier profile 1.1.0

Partial import profile for [Homicipher](https://store.steampowered.com/app/2302660/) ([VNDB](https://vndb.org/v51437)). Enable the dedicated English resource provider and the Tyrano/Electron provider. Select the local resources/app.asar matching the pinned SHA-256. Use English as the source language.

The profile covers 242 scenario files. It exposes English text arguments and quoted literal spans inside a restricted concatenation grammar. Variable references remain unchanged. The 1,913 text fields include 153 expression fragments and punctuation, so this is not a count of complete speeches. Native speaker slots are stored as IDs. Their displayed names may depend on the player's choices. Puzzle words, in-game symbol mappings and JavaScript are not translation targets.

The image selection covers 1,541 JPEGs, one 4×4 GIF button and 352 PNGs, including one PNG with a GIF extension. Preserve image dimensions. JPEG replacements require exact pixel roundtrips and may be refused. An edited GIF button is stored as a PNG under the original path using the Chromium image loader. The original GIF is embedded for reversible native re-import. ICO/ICNS resources, launcher and fonts are outside scope. Profile matching does not certify playback, layout, font coverage or successful game launch.

This data-only profile contains no game assets or engine source. The qualified local runtime declares Electron 7.1.2 and the ordinary packed archive has no integrity entries. No entitlement, fuse or executable is altered. Do not distribute original or rebuilt game archives. No publisher permission for public translation distribution was verified.

Original ScriptNeko profile data is licensed under GPL-3.0-only. See LICENSE.
