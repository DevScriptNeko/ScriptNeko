# Death Mark native image and font codecs

Contains ScriptNeko codecs for exact local EXGr and EXF1 files. Use the matching game profile.

## Optional EN/JA glyph masks

Version 1.3 adds a separate manual profile for four exact Steam Windows
font files under the game's `resource/` directory. It exposes three
existing glyphs per font. Keep the PNG dimensions and white RGB channels
unchanged and edit only alpha. The exported patch requires the exact
original fonts and preserves their character maps, metrics and other
glyphs.

The graphics profile 1.2 remains the automatically detected option.
The original fonts have no independent rasters for the 18 Polish
diacritics. Adding or reassigning characters is outside this profile.
