# Steam Prison (English)

This profile targets the English scenario in the Windows Steam edition, App ID 977460. Enable `vn_renpy_container`, `vn_prison` and `profile_steam_prison_en`. Select **English** as the source language. Choose the installation directory containing the `game` folder. SHA-256 checks identify the matching `game/base.rpa` and `game/images.rpa`.

## What you can edit

- 812 translated scenario files with 43,242 nonempty dialogue or narration fragments and 354 options in 124 choice statements.
- 29,882 lines carry one of 64 explicit speaker labels. The original role stays attached during editing. No label is inferred on the remaining 13,360 lines.
- All 2,687 PNG and 40 indexed BMP files in the image archive, including language-specific variants. Keep the original dimensions. Indexed bitmaps must keep their palette.

Keep interpolation markers and text tags intact. Use plain text in each option, without double quotes, backslashes or line breaks. An empty, unlabelled source instruction is retained unchanged.

## Limits

Only the English scenario is selected. Other locales, untranslated test records, missing-translation markers, separate interface strings, custom BF_Movie streams, video archives, voices, fonts and executable resources are outside this profile. No game files are included. Keep your original installation and export to a separate directory. Format round trips do not check runtime layout or font coverage.
