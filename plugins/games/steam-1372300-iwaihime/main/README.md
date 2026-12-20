# Iwaihime

This profile is disabled by default. Enable the CRI Iwaihime engine and this recipe, then select the matching Windows Steam installation (App ID 1372300). English, Japanese, Simplified Chinese and Traditional Chinese are selectable source languages. Export replaces the selected game's language slot and preserves the three other slots.

Each language exposes 20,297 native message records with 10,451 direct character assignments. The profile includes 2,210 full-resolution textures and 2,210 thumbnails, plus 1,883 system and locale-specific BC3 textures, retaining their original geometry and native formats. An image and its same-ID thumbnail can be edited independently. BC3 edits require exact representability with the original palette of each affected block.

Version 1.2 adds 103 nested BC3 images, four RGB565 window graphics and one 8,192-slot glyph atlas shown as eight editable tiles. All 115 new views were edited together and recovered by a fresh native read. The atlas retains the original slot order, geometry and 16 gray levels. It does not extend the character table or change the selected font.

Version 1.3 adds 88 displayed text and history fields per language. All four language slots passed native replacement and fresh readback. Replacement values for these additions may occupy at most 500 bytes in the selected native encoding. Existing fields, authored character links and other language slots remain intact.

Version 1.4 adds two dialogue fields whose native window commands carry explicit speaker labels. It keeps those labels read-only. Both editable fields passed export and fresh native readback in all four languages, bringing the total to 20,387 fields and 10,453 authored character links per language.

Use the English or Chinese source slot when the target text needs glyphs that CP932 cannot encode. Rendering those glyphs in the game may require font work. Additional script operands, launcher resources, motion assets and in-game execution remain outside the verified scope. The profile ships only source fingerprints and codec configuration.

Version 1.5 adds 22 Windows launcher text fields and two 256px icon views. Launcher translations fit in the original resource allocations. The original icon transparency and mask, embedded fonts, and all executable code remain intact.

Version 1.6 accepts the eight exact installed loose movies as optional prepared ASF replacements. Capture the corresponding stock movie source and upload `scriptneko-iwaihime/<name>.drt` when building the patch. Two additional executable-referenced file names are outside this installation. Original WMA Pro audio and native timing must match.

## Indexed dialogue and static graphics

Choose the manual 1.7 profile together with vn_cri_iwaihime 1.6 for this exact Windows build. It reads 20,387 text fields, including all 20,305 numbered message occurrences and 27 unnumbered occurrences. Two repeated references share their native key. It includes 27 alternate-window and 30 history fields. Explicit name commands attach 10,477 speakers, including two names from special-window labels.

The profile uses the same ten sources as version 1.5. Stock images include two launcher icons, the original glyph atlas and 6,410 textures. Editing keeps existing native encoding and palette restrictions. The two speaker labels are read-only. Fifteen potential chapter labels and 313 additional table rows have no verified numbered message, window or history path. They are retained unchanged. This qualification concerns static files and does not guarantee in-game display. The separate 1.6 profile remains available for prepared movies.
