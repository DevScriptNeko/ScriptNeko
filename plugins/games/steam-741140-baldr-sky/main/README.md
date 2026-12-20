# Baldr Sky

## English source roles, 1.15

For Steam app 741140 enable `profile_baldr_sky`, `vn_nexas`, `vn_nexas_baldr_fnt` and `vn_nexas_baldr_rows`. Select **Baldr Sky (English, physical artwork and mascot roles)** manually with the eleven matching PACs. Use English as the source language. Automatic detection still selects 1.8 for prepared edits to the eight movies. The two workflows have different scope. The 1.15 profile covers ordinary PAC export. No installer or game playback was tested for this profile.

The 89,449 English fields include 54,451 script speaker labels and 400 additional mascot aliases taken directly from voice tags. Seven aliases match literal cast names. The eighth stays as Sizeru, separate from Shizel. The other 584 mascot fields have no such cue. Neither proximity nor a numeric voice ID assigns a speaker. Preserve the leading voice tokens, keep control tokens in order and use CP932-compatible text.

Physical artwork comprises 14,121 rasters, 26 FIL planes and 25 font opacity banks. Keep the original frame sizes and font restrictions. The original 1,445 SPM layouts remain intact. Across 16 installed PACs there is no file for 526 referenced names. Eighty rectangles already exceed the image bounds or have inverted endpoints. Those exceptions affect 73 standing-character rectangles outside the known standing table, five inverted rectangles and two interface rectangles. Alternative runtime paths are unverified. No missing asset is invented or replaced by an inferred alias.

## Earlier profile options

The earlier profile targets ten SHA-256-pinned archives of the Windows Steam release (app 741140), including the separate Dive1 graphics container. Enable `vn_nexas` 1.3 or later alongside the profile and select English as the source language. This Steam release combines Dive1 and Dive2, which have separate VNDB records (v1306 and v1913). The recipe uses the Steam edition identity.

It imports 215 script documents with 84,827 editable units. The 54,450 units with a native name operand carry the game's original name. Attribution comes from explicit source call arguments.

The protected-control variant retains native voice, formatting, ruby and opaque control packets. Keep every `[[NX…]]` token unchanged and in order. Text between ruby base/reading boundary tokens is editable. The exact native ESC-plus-space packet remains opaque; its meaning is not guessed. Voice suffix classification uses 515 witnessed native audio identifiers and does not depend on the language or first character of a translation. No original audio is included.

Dialogue targets must round-trip through CP932 and fit the bounded native string field. The original instruction table, string IDs/counts, properties and 68-byte constant rows remain unchanged. Eighty-four control-only or opaque-only operands stay byte-preserved, including an unresolved mode-word packet. Unknown contexts, nonliteral operands and shared string references remain outside the editable set. This boundary is why the profile retains its partial label.

It also imports 14,121 native raster assets, including PNG payloads under BMP labels, six large images displayed in editable tiles and the Dive1 standard BMP stored with always-zlib PAC3 compression. Native archive methods, labels, order and unchanged packed members are preserved. The separate padded-BMP adapter retains its original header and qualified all-zero padding. The nine scenario and raster archives passed byte-identical export without changes. All 84,827 scenario units and 14,121 raster assets passed mixed SDK edits and fresh native verification. Native font rendering, gameplay and other editions remain unverified.

Revision 1.3 adds 3,312 locally verified literal fields in 11 Config.pac tables and 26 native FIL grayscale planes in System.pac. The Config table columns are selectively admitted; resource keys and control-marked strings remain unchanged. The extra mascot lines carry no source speaker field. FIL edits preserve dimensions, opacity and gray-only pixels.

Revision 1.4 adds 87 literal descriptions from 88 MEK members in a pinned Dat.pac. A description edit must preserve its original byte length in CP932. The existing 1.3 recipe remains available for previously created workspaces.

Revision 1.5 captures the exact Steam Opening2 MPEG-1 Program Stream. The existing patch workflow accepts a locally prepared fixed-length replacement only in the ten native picture slots at frames 1492–1501. Program Stream, PES, audio, source files and older recipes are preserved. Movie editing is external. No in-game playback was tested.

Revision 1.6 captures both Windows Steam openings. The first opening accepts a prepared fixed-length edit in the 19 original picture slots at frames 1002–1020, including the crossing B-picture dependencies. All other Program Stream bytes and its audio are preserved. The 1.5 Opening2 slots are unchanged.

The staged 1.7 recipe captures all eight movies, each with one verified picture window. The six large endings are captured as opaque game source baselines. They do not create archive members. Other movie windows and in-game playback remain outside the verification scope.

Recipe 1.8 qualifies 32 exact prepared picture ranges in eight movies. Preparation remains external. Native packet headers, audio, clocks and pictures outside these intervals are retained. Earlier recipes retain their existing ranges.

## Optional English scenario and system10 masks

Select *Baldr Sky - One English scenario and 36 system10 masks* manually and
provide the pinned `Script.pac` and `System.pac` from the exact same Steam
installation. Enable `vn_nexas` and `vn_nexas_baldr_fnt` alongside this profile.
The ordinary native export covers one scenario with source speaker operands and
36 coverage masks. Keep native dialogue tokens and glyph dimensions unchanged.
The automatic 1.8 recipe and all earlier options stay available. Prepared movie
editing and the stock-only compiled installer have their own profile bindings.
The tests did not execute the game.


## Extended English text and physical graphics, 1.14

For Steam app 741140 enable vn_nexas, vn_nexas_baldr_fnt and vn_nexas_baldr_rows with profile_baldr_sky. Manually choose the extended physical art and text recipe for the 11 pinned PACs. The nine earlier options keep their previous identities. Automatic detection still prefers the 1.8 option with movie support.

The extension provides 86,034 script fields, 3,328 configuration strings and 87 MEK descriptions. The script retains 54,451 original names from source operands. The 1,206 additional English literals include 778 fields of function 13, 41 notices of function 21, 131 screen captions of function 71, 185 option or result labels of function 168 and 71 prompts of function 455. They have no verified literal name argument. An audio ID does not supply a speaker name. Independent copies in separate string slots remain independently editable. Keep translations consistent where the same source repeats.

The script layout key hashes the native instruction table and its two count words. The new route table binds literal slot numbers on the pinned build. It never uses translated content, line spelling or guessed aliases to choose a speaker. Two exceptional literals share a short nonnumeric mode prefix. The prefix is retained verbatim without assigning a meaning. Its suffix is editable including one previously hidden line of punctuation. Another 83 invocations have no visible text. The English recipe leaves other locales, unsupported calls, internal keys and control-only content unchanged.

Keep all [[NX...]] tokens in their original order. This includes @n, the full mascot audio lead-in and reviewed table punctuation. Keep CP932 encodability and native byte limits. The three new system fields are the missing-file warning and two configuration previews. The other 13 additional table fields retain protected punctuation. MEK descriptions require unchanged byte length.

Image rules provide 14,121 source rasters including six tiled large images, 26 FIL planes and all 25 audited font opacity banks. The 127 opacity pages retain font metrics and per-bank restrictions. SPM layouts remain intact. Missing label mappings are unresolved and no aliases are substituted. Each physical archive was tested independently. The recipe does not claim movie editing, a compiled installer, automatic selection of this new option or runtime verification.

The script adapter is separately licensed. See its README for details.

## Which Baldr Sky profile to choose

The library selects 1.8 automatically for its verified movie ranges. For physical artwork and the additional mascot voice aliases, choose 1.15 manually. Existing projects using 1.14 can retain that recipe. Both use the same eleven PAC files. Only 1.8 requires all eight movie files. Keep the two workflows separate. The 1.14 recipe does not qualify 1.8 movie edits or a compiled installer.

The 1.14 test changed 89,449 fields across three text archives and reread 54,451 original speaker labels. A separate complete physical asset check covered 14,121 raster members, 26 FIL planes and 25 font banks. Another test combined all text changes with 1,084 PNG edits in seven archives and preserved all 1,445 SPM layouts. Across 44 layouts, 526 distinct referenced names have no physical counterpart among all 16 installed PACs. No alias is inferred. Avoid adding replacement files for these names. Space and sizing behavior in the game remain unverified.

All 2,350 physical character sprites resolve from the installed standing-character table. Its 2,764 rows refer to 674 of 699 layouts. The remaining 25 contain all 73 standing-character rectangle exceptions. These layouts remain unchanged. Other selection mechanisms cannot be ruled out.
