# Amnesia: Memories — prepared MPEG-1 pictures

Enable this optional plugin and select its recipe manually. Import both `movie/df.mpeg` and `movie/if.mpeg`.

In the patch installer’s additional-files drawer, select a folder named `scriptneko-prepared-amnesia` with
`df.m1v`, `if.m1v`, or both. Supply video you have the right to use. Each donor is one video-only MPEG-1
intra picture at 1920×1080, 30000/1001 fps, with the matching sequence fields and at most 64 KiB.
The encoded slices must also fit the exact stock picture extent. The option uses a separately available
approved offline FFmpeg executable set by `SCRIPTNEKO_AMNESIA_TRUSTED_FFMPEG`.

The edit rebuilds the first picture of the final group. Later predicted frames in that group can change.
The installer retains untouched frames, native timing, and audio. Seven other films and all PF8 contents
are outside the recipe. Keep both original game files for patch verification.
