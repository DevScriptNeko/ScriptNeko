# Root Letter prepared movies

Optional profile for the exact English Windows Steam installation of Root Letter. It uses the normal Unity dialogue and texture codecs and captures 37 original loose WMV files as passthrough sources. The stock Root Letter 1.8 profile remains available.

Enable this profile explicitly and capture the original WMV files you intend to replace along with both original `resources.assets` files. Prepare the corresponding ASF/WMV2 replacements locally. Use the custom-file upload in the patch wizard with the prefix `prepared-root-letter-wmv/` followed by the exact original basename shown in your captured project. Chapter 1 and the opening and ending examples use these paths.

- `prepared-root-letter-wmv/001_chapter.wmv`
- `prepared-root-letter-wmv/OP_MOVIE_1.wmv`
- `prepared-root-letter-wmv/ed_true.wmv`

The host verifies native stream headers, playback duration, timestamps, full audio packet data and decoded frames outside the approved keyframe intervals. Files with populated ASF extensions must keep their stock language, stream and metadata objects byte-for-byte. Each of the 21 chapter cards accepts its full confirmed title window. The other sixteen files accept their individually confirmed groups. The registry records each exact frame interval. For RT scene 002, it accepts two disjoint independently proven groups. WMV2 compression is lossy within the edited groups.

Optional release validation requires locally installed FFmpeg and FFprobe configured by the administrator with `SCRIPTNEKO_ROOT_LETTER_TRUSTED_FFMPEG` and `SCRIPTNEKO_ROOT_LETTER_TRUSTED_FFPROBE`. The host accepts only the pinned tested binaries. Normal project import and exports require neither tool. The patch contains native deltas with the original and replacement fingerprints, and the installer refuses a mismatched original.

The profile package contains source metadata and license only. It does not include movies, FFmpeg or FFprobe.

- [Microsoft ASF file structure](https://learn.microsoft.com/en-us/windows/win32/medfound/asf-file-structure)
- [FFprobe packet documentation](https://ffmpeg.org/ffprobe.html)
- [FFmpeg framehash format](https://ffmpeg.org/ffmpeg-formats.html#framehash)
