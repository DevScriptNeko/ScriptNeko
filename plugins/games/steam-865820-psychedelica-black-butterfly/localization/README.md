# Psychedelica of the Black Butterfly

Exact hash-qualified English Windows recipe associated with Steam app 865820. Enable
vn_filename_texture, vn_psychedelica_packed_tex, vn_psychedelica_database and vn_psychedelica_exi.

The recipe exposes 19,465 English dialogue, choice and database UI units, preserving
12,722 explicit native speaker links. All 1,359 shared/English image carriers include
English and debug font atlases. Font .code maps, resource/effect identifiers and opaque
metadata stay unchanged. Other source locales, movies/audio, new glyph mappings and
runtime rendering are outside this English native asset recipe.

All 91 physical sources passed native no-op, edits and fresh SDK-registry reads. A
normal eight-source workspace covers all text and each image family. The largest
Bust1 archive uses a separate qualified compact writer within the original signed
2 GiB limit; metadata and every native ordinal survive. Original files were unchanged.
No game or game code was executed. No original resources are shipped.

## Prepared ending and stock-relative patch (2.1)

Version 2.0 remains the automatic Steam recipe described above. Select 2.1 manually
to capture its original English ending alongside the existing editor assets.

This Windows patch route accepts translated lines in `Data/ENG/Script/Script.pck`
and the menu texture `Data/ENG/Menu/GA_BGM_Parts.tex`. For the ending, upload the prepared fixed-size
AVC file as `scriptneko-psychedelica-ending/ending1.mp4`. The validator checks one
250-sample range in `Data/Movie/end1.movie` and preserves the remaining media bytes and timing.
The compiled route accepts changes only to these three files.

Configure the approved FFmpeg and adjacent FFprobe on the authoring host. Set
`SCRIPTNEKO_TOKYO_BABEL_TRUSTED_FFMPEG` to the absolute path to the pinned
`ffmpeg.exe`. The Windows installer verifies the original game files and can back
them up and restore them. It runs with the original files and the downloaded patch.
