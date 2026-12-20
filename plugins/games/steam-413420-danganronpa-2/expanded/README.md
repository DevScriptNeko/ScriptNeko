# Danganronpa 2: Goodbye Despair

Steam app 413420, English Windows edition, archive set 1312489. Enable
`vn_agar`, `vn_agar_dr2` and `profile_danganronpa2_expanded`. Select the
folder containing all four original WAD files. The picker prefers this profile
over the English 1.5.0 profile only when all four source fingerprints match
in the same directory. Existing projects keep their original codec IDs.

## What is editable

* 54,974 LIN text fields, 4,588 PAK text fields, 153 menu strings and
  3,176 additional interface fields. The editor preserves the command stream,
  placeholders, field capacity and duplicate script banks. The capacity is
  measured in UTF-16 code units. Shorten text when it does not fit.
* Speaker labels come from explicit instructions, matching portrait and voice
  references or validated debate records tied to the command stream. Unknown
  actors may display as numbers. Ambiguous lines stay unnamed.
* 26,659 TGA frames and 20 PNG and icon views. Keep dimensions, native
  palettes and RLE runs. A single-colour palette may allow no visible change.
  A layered model or animated sequence cannot be rebuilt as a flattened PNG.
* 28 local IVF previews paired with Ogg audio. The player needs FFmpeg and
  the common WAD. Movie preview and subtitles do not rewrite IVF files.
  Keep the original English profile available for its separate patch workflow.

## Checks and boundaries

The host reimported edits to all 62,891 fields and 75 sample image views.
All four untouched exports matched the original hashes. All 595 duplicated
scripts were rechecked. Additional per-format tests cover the nested image
collection, including six unusual TGA slots. Runtime rendering was not tested.
No game executable, original dialogue, artwork or redistribution rights are
included.

The codec is an independent implementation. Format references include
[Spiral formats](https://github.com/SpiralFramework/Spiral/blob/master/Formats.md),
[DR2 command metadata](https://github.com/SpiralFramework/Spiral/blob/master/formats/src/main/kotlin/info/spiralframework/formats/game/hpa/DR2.kt),
[debate data research](https://github.com/BitesizeBird/Danganronpa-Modding/tree/master/Nonstop%20Debate%20DAT%20converters)
and [Pillow ICNS](https://github.com/python-pillow/Pillow/blob/main/src/PIL/IcnsImagePlugin.py).
The local verification tools are in `staging/coverage_next/dr2_final`,
`dr2_special`, `dr2_scope` and `dr2_movies` in the development checkout.
