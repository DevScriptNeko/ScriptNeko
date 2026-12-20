# Kanon managed opening profile

Optional exact Steam Windows capture for English dialogue, existing graphics
and the three installed VP9/Vorbis WebM opening files. Enable LUCA and the
generic loose-file archive codec from the Unity provider. The existing
English, Japanese and Chinese profiles are available independently.

The managed route checks an already edited local WebM. The twenty approved
frame windows per carrier cover sampled baked text and lettering. Preserve
the source audio, timing, dimensions and all decoded pixels outside those
windows. Use the offline tool from the ScriptNeko source checkout to list the
approved starts and validate a prepared video before import:

```powershell
$env:PYTHONPATH = 'src'
$env:SCRIPTNEKO_KANON_TRUSTED_FFMPEG = 'C:/tools/ffmpeg/bin/ffmpeg.exe'
$env:SCRIPTNEKO_KANON_TRUSTED_FFPROBE = 'C:/tools/ffmpeg/bin/ffprobe.exe'
python -m tools.prepare_kanon_opening --list
python -m tools.prepare_kanon_opening Kanon_OP_en.webm path/to/original.webm path/to/edited.webm path/to/work
```

The approved Windows FFmpeg SHA-256 is
`1a65d5b0b10d8d9a81d2824a3538046a40ed3607c906b335a166add87613f705`.
The approved Windows FFprobe SHA-256 is
`54b944d6095c4588d7548424d7acd5118390a9d4f01b1c92f841547fc9a7429c`.
The tools must be supplied locally. Set these variables in the environment
used to launch the ScriptNeko host, which revalidates every sealed upload.
Capture the matching original movie files in the project and select the
generated `scriptneko-kanon-opening` folder in the patch creator's additional
files picker. The probe allows the recorded WebM remuxer tags and the one
video default-flag difference in the qualified outputs.

The installer verifies and backs up the original before applying the native
delta. Recipients need neither preparation binary. This is a local Windows
workflow. The full application source archive includes the preparation
script and GPL profile license. The separate installer source component
contains the existing native delta reader and installer, which do not
perform media decoding. No game files or FFmpeg binaries are distributed with
this profile. Playback in the game and its language-selection behavior
remain outside the test.
