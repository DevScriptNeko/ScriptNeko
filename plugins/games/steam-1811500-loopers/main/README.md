# LOOPERS

This profile pins the English Windows sources from [Steam app 1811500](https://store.steampowered.com/app/1811500/). The [VNDB release](https://vndb.org/r91840) links to v29445. Enable the optional LUCA engine provider and this profile.

The profile reads 5,834 English messages in all 17 chapters and assigns 4,319 speaker labels using the original voice IDs, channel masks and localized voice roster. Shared voices and unvoiced messages retain their original ambiguity. Text can change length. The writer relocates native local branches and the separate chapter bookmark table while preserving the script's control markers, untranslated language fields and original voice data.

The graphics profile covers 2,043 CZ textures with 2,079 PNG views. The writer preserves native crop data, texture geometry, resource IDs and archive metadata. Indexed images require colors and transparency representable by their native palette mode.

The verification covers offline import, native export and reimport. Native gameplay remains unverified. Movies, fonts, audio, debug scenarios and non-English story sources are outside this profile.

Version 1.1.0 adds the 17 English chapter titles. It attributes 14 additional rows using original name or collective markers and refines 119 generic voice roles to original authored display labels. Explicit named voice labels remain available. The original chapter markers, alternate-language title rows and older project recipes are preserved. Requires LUCA provider 1.10.0.

Version 1.2.0 adds `FONT.PAK` and `FONT_ZC.PAK` from the exact listed Windows build. You can edit the existing 114 unique indexed glyph atlases within each native palette. One identical atlas mirror in `FONT.PAK` receives the same edit atomically. Character maps, font metrics and atlas sizes remain fixed. Movies remain outside the image recipe. Requires LUCA provider 1.11.0.


## Prepared background movies

Recipe 1.3.0 captures the original `files/image/BGMOVIE.PAK`. To include a
prepared archive in an installer, add it under **Additional files** and
set its destination to `files/image/BGMOVIE.PAK`. Keep the original path
when importing the game. The installer uses a delta against the captured
original, and the same native restore mechanism covers the archive.
The profile accepts local edits to the two existing WebM streams in each
MVT member after checking their container timing and the rebuilt archive.
Prepare those streams in an external video editor.
