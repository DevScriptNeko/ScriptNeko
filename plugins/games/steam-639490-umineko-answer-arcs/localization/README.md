# Umineko Answer Arcs: English dialogue and qualified graphics

This disabled GPL-3.0-only package contains five inert text files, no executable
code or game resources. Enable `vn_ponscripter` version1.4.0 or compatible and
this profile, then supply the exact five original source files. Full SHA-256
fingerprints bind this local edition; another build needs separate qualification.
The local `steam_appid.txt` agrees with the official [Answer Arcs Steam
record](https://store.steampowered.com/app/639490/). Depot/build and VNDB release
identity are unverified. Store labels do not grant resource-distribution rights.

## Included native resources

- `0.utf`: **60,640 English prose spans**, using the explicit
  `umineko-wh-en-literal-hash-v1` configuration. LF/CRLF bytes and every
  unselected command/control/other-language span are preserved.
- Four plain NSA files: **8,404 native PNG/JPEG/BMP images** and
  **8,579 spatial views**, using explicit method0 raw or method4 NBZ/bzip2.
  Two exactly selected BMPs use the separate `bmp-counted-tail2` variant, keeping
  the extra opaque2 bytes and original header intact. The two extensionless
  `_ds_store` entries remain opaque passthrough. No custom filter,
  key table, SPB/LZSS or guessed image variant is introduced.

## Qualification and limits

Every selected image passed full public decode and actual empty/equal native
no-ops. The complete script passed empty/equal no-ops and longer Unicode,
shorter and empty prose edits; reparsing preserved keys and all other bytes.
Each archive passed native byte-exact no-op and representative edited-member
reparse with unchanged records and original payload-body preservation. Some
JPEG/palette/mask pixel changes are refused when exact native representation
is impossible; native geometry stays fixed.

The complete filesystem host proof imported **all 60,640 English prose spans
and all 8,404 qualified images / 8,579 views**. All five native sources exported
byte-for-byte unchanged without edits. A combined edited export replaced every
prose span and changed native pixels through both image codec families; fresh
native parsing recovered every target and selected pixel. Changes stayed within
the selected native sources. All original source SHA-256 values remained
unchanged. No game executable was run. This qualifies the import/export pipeline,
not the running game's font, layout or rendering behavior.

Native character names are **not qualified**. The reviewed NVL-style script does
not provide an established speaker field for these prose slots. Visible sprites,
quoted text and story knowledge are not treated as a source actor association.

For full-gallery import, use `vn_ponscripter` 1.7.0 or later with SDK 2.25. The
ordered batch API keeps source-body and directory integrity checks while avoiding
repeated directory parsing for each image. The data recipe selects both unusual
counted-tail BMP members exactly once, excluding them from the generic BMP rule.

Arbitrary command/menu/UI strings, speaker semantics, fonts/layout, audio/video
and acceptance by the running game remain outside this profile. Source and
license facts are in the engine's README and `WH_LITERAL_HASH_FORMAT_FACTS.md`.
This independent format support does not certify publication rights in the
game or translation and is not a blanket legal guarantee.
