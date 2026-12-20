# The 25th Ward • Windows Steam 697650

Use the main profile for English or Japanese. Select the Windows installation folder that contains `The25thWard_Data`. Keep your originals, and export into a separate directory.

The automatic choice stays at version 2.4.0 for compatibility with the patch installer. For additional literal speaker labels, select **The 25th Ward — original speaker tags and delimited messages** manually. This 2.10.0 recipe needs Unity container engine 1.75.38 or later. Use native export for this recipe. The stock 2.9.0 installer only handles its own limited set of edits.

## Dialogue and speaker labels

The 22 bilingual message tables expose 10,188 English and 10,185 Japanese rows before chat splitting. Version 2.10.0 keeps all original nonempty character fields and reads labels from 87 additional chat rows. Two of these contain 16 newly separated messages, including nine signed with a slash. A slash is the literal source label. It does not establish a real identity.

Keep embedded commands and line breaks in place. The editor preserves the surrounding labels, message delimiters and the other language. Original blank actors remain blank when only a position, direction arrow, quoted email or neighboring character is available.

## Graphics and video

Texture edits keep their dimensions, pixel formats and storage layout. Some block-compressed edits can only use colors representable by their original storage formats. Use the separate scene cubemap recipe for its two additional cubemaps.

The default recipe captures the video sidecar for reversible patches. Prepared video files use names from `scriptneko-ward-mp4/2255.mp4` through `scriptneko-ward-mp4/2258.mp4`. Configure a trusted local probe with `SCRIPTNEKO_WARD_TRUSTED_FFPROBE`. Keep the original H.264 presentation clock and AAC packets.

Tests verify native files on disk. They do not confirm display or gameplay. No game files are bundled.
