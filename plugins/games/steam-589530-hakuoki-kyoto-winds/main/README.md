# Hakuoki: Kyoto Winds

Partial, exact-edition Windows profile for [Steam app 589530](https://store.steampowered.com/app/589530/). Enable the DW_PACK and Hakuoki fixed native controls and Hakuoki fixed SYSTEM text providers. ScriptNeko SDK 2.25.1 or newer is required.

- 56,735 native text spans in 95 selected compiled scripts. Fixed `#IT` and `#n` control prefixes preserve attached words. Text export keeps native command tokens, names, instruction positions and unrelated source bytes.
- 678 editable English SYSTEM SMSG fields across the SYSTEM_COMMON and SYSTEM_EN PACs. Native formatting tokens and the other language slots are preserved.
- Version 2.2 adds 11,785 exact source-roster display labels from 54 unique native entries. Runtime name display and complete dialogue-to-character association remain outside qualification.
- 1,338 selected direct image views: 1,335 TIDs and 3 PNGs. Existing BC1/BC3 edits require exact native palette colours. This recipe does not use the experimental arbitrary-colour recompression/gallery path.
- The installed-art inventory contains 11,055 explicit TID/PNG images. Nested CL3 art, untranslated GSTR fallback fields, UF/FU fonts, new glyphs and in-game operation are outside this recipe. No complete-game or gameplay claim is made.

Version 2.1 adds the reviewed SYSTEM tables to the existing physical sources and retains the earlier dialogue and image selection. Native CPK part/member identities are preserved; unrelated resources stay local and are not bundled with this profile. The Kyoto base SYSTEM CPK mismatch, where present, is not repaired or bypassed.

Version 2.2 uses an independent profile ID for automatic detection. Version 2.1 remains available by exact ID and version for existing projects. Enable Hakuoki fixed native controls 1.2.0.

## GAME2 character graphics and one English scene

Select 2.8 manually for the exact stock Steam English GAME2 and STORY_EN archives. This independent recipe covers all 3,329 graphics in GAME2 and the verified 406 scene. Artwork preserves its original native dimensions. The current automatic recipe remains 2.4.

## Cumulative English story and graphics profile

Choose 2.13 manually to edit 95 admitted English story scenes and 11,019 indexed textures across five GAME banks. One installer can carry edits to these banks alongside the STORY archive. Exact original files are required. The automatic profile remains 2.4. The dictionary, companion system text and audio are outside this recipe.
