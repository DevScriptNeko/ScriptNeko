# Hakuoki: Edo Blossoms

Partial, exact-edition Windows profile for [Steam app 733340](https://store.steampowered.com/app/733340/). Enable the DW_PACK and Hakuoki fixed native controls and Hakuoki fixed SYSTEM text providers. ScriptNeko SDK 2.25.1 or newer is required.

- 63,224 native text spans in 56 selected compiled scripts. Fixed `#IT` and `#n` control prefixes preserve attached words. Text export keeps native command tokens, names, instruction positions and unrelated source bytes.
- 686 editable English SYSTEM SMSG fields across the SYSTEM and SYSTEM_LANG PACs. Native formatting tokens and the other language slots are preserved.
- Version 2.2 exposes native English display labels for 12,290 text spans. Those labels are verified for the ordinary dialogue path. The remaining 50,934 spans have an empty speaker field. Labels are preserved as written in the game data. Neither stable character identities nor runtime behaviour in other modes are asserted.
- 2,064 selected direct image views: 2,060 TIDs and 4 PNGs. Existing BC1/BC3 edits require exact native palette colours. This recipe does not use the experimental arbitrary-colour recompression/gallery path.
- The installed-art inventory contains 19,813 explicit TID/PNG images. Nested CL3 art, UF/FU fonts, new glyphs and in-game operation are outside this recipe. The installed Steam English startup selects SYSTEM_LANG; the separate default SYSTEM contains seven unused GSTR tables for that path.

Version 2.2 retains the SYSTEM and graphics rules and physical source hashes from version 2.1. Native CPK part/member identities are preserved. The provider admission index contains only hashes, byte counts and numeric pointer cells. It contains no dialogue, display labels, game assets or binaries.

This profile retains its existing profile ID and replaces the installed recipe in place; do not install a second copy with the same ID. Existing legacy format/provider contracts remain available for pinned workspaces.
