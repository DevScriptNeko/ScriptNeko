# Baldr Sky text adapters

## English source roles, 1.15

For Steam app 741140 enable `profile_baldr_sky`, `vn_nexas`, `vn_nexas_baldr_fnt` and `vn_nexas_baldr_rows`. Select **Baldr Sky (English, physical artwork and mascot roles)** manually with the eleven matching PACs. Use English as the source language. Automatic detection still selects 1.8 for prepared edits to the eight movies. The two workflows have different scope. The 1.15 profile covers ordinary PAC export. No installer or game playback was tested for this profile.

The 89,449 English fields include 54,451 script speaker labels and 400 additional mascot aliases taken directly from voice tags. Seven aliases match literal cast names. The eighth stays as Sizeru, separate from Shizel. The other 584 mascot fields have no such cue. Neither proximity nor a numeric voice ID assigns a speaker. Preserve the leading voice tokens, keep control tokens in order and use CP932-compatible text.

Physical artwork comprises 14,121 rasters, 26 FIL planes and 25 font opacity banks. Keep the original frame sizes and font restrictions. The original 1,445 SPM layouts remain intact. Across 16 installed PACs there is no file for 526 referenced names. Eighty rectangles already exceed the image bounds or have inverted endpoints. Those exceptions affect 73 standing-character rectangles outside the known standing table, five inverted rectangles and two interface rectangles. Alternative runtime paths are unverified. No missing asset is invented or replaced by an inferred alias.

## Extended English text and physical graphics, 1.14

For Steam app 741140 enable vn_nexas, vn_nexas_baldr_fnt and vn_nexas_baldr_rows with profile_baldr_sky. Manually choose the extended physical art and text recipe for the 11 pinned PACs. The nine earlier options keep their previous identities. Automatic detection still prefers the 1.8 option with movie support.

The extension provides 86,034 script fields, 3,328 configuration strings and 87 MEK descriptions. The script retains 54,451 original names from source operands. The 1,206 additional English literals include 778 fields of function 13, 41 notices of function 21, 131 screen captions of function 71, 185 option or result labels of function 168 and 71 prompts of function 455. They have no verified literal name argument. An audio ID does not supply a speaker name. Independent copies in separate string slots remain independently editable. Keep translations consistent where the same source repeats.

The script layout key hashes the native instruction table and its two count words. The new route table binds literal slot numbers on the pinned build. It never uses translated content, line spelling or guessed aliases to choose a speaker. Two exceptional literals share a short nonnumeric mode prefix. The prefix is retained verbatim without assigning a meaning. Its suffix is editable including one previously hidden line of punctuation. Another 83 invocations have no visible text. The English recipe leaves other locales, unsupported calls, internal keys and control-only content unchanged.

Keep all [[NX...]] tokens in their original order. This includes @n, the full mascot audio lead-in and reviewed table punctuation. Keep CP932 encodability and native byte limits. The three new system fields are the missing-file warning and two configuration previews. The other 13 additional table fields retain protected punctuation. MEK descriptions require unchanged byte length.

Image rules provide 14,121 source rasters including six tiled large images, 26 FIL planes and all 25 audited font opacity banks. The 127 opacity pages retain font metrics and per-bank restrictions. SPM layouts remain intact. Missing label mappings are unresolved and no aliases are substituted. Each physical archive was tested independently. The recipe does not claim movie editing, a compiled installer, automatic selection of this new option or runtime verification.

The new adapter is distributed under GPL-3.0-only. It uses existing ScriptNeko codecs. The review consulted public format descriptions and did not copy upstream implementations or include game assets.
