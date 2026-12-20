# No Sleep For Kaname Date

Optional exact Windows Steam recipes for English, Japanese, Simplified Chinese
and Traditional Chinese. Enable the MessagePack and Unity container providers.
This data package contains no game resources.

## Native coverage

Each locale exposes **16,439 native text units in 127 files**. **13,220 units**
have explicit native actor labels. Compiled PsyncA v47 Talk references and the
installation's own CharaId metadata supply these labels; ambiguous or dynamic
references stay unassigned. Bracketed markup, substitutions, escapes, private-use
controller glyphs and line breaks retain their original ordered controls.

The shared gallery contains **5,574 standard Texture2D objects**, including
inline and streamed data, root assets, streaming-mipmap flags, multiple CABs and
three large native bundles. The full installation inventory checked all 1,744
native SerializedFile/UnityFS sources, rather than only the original recipe.
Recipe 1.1 preserves the HDR textures and 29 zero-size placeholders. Recipe 1.2 adds the HDR exchange below.

The builtin-assets bundle, catalogue, fingerprint and settings form one
inseparable source package. Editing its six engine textures recalculates the
actual native CRC and catalogue fingerprint, while preserving unrelated fields
and keeping CRC checks active. Loader settings and compiled actor inputs remain
unchanged. Format provenance is documented in the Unity provider's
`NOSLEEP_CATALOG_FACTS.md`.


### HDR DDS exchange

Recipe 1.2 adds 153 HDR textures in 92 exact Steam bundles. In a source checkout,
use the bundled Python environment to export DDS files to a new directory
outside the game installation:

```text
python -m tools.export_nosleep_dds /path/to/NoSleep /path/to/HDR-export
```

Use `--bundle bundle-name.bundle` to export one exact bundle. Keep the original
dimensions, DDS format, and mip chain. Select the `scriptneko-hdr` folder in the
patch creator's additional-files picker after editing. Select the same native
bundles during project import so the installer can verify and back up their
originals. Unedited DDS files add no changes to the patch. Existing PNG and
dialogue edits can be included in the same release. HDR DDS exchange runs
outside the browser graphics editor.

### Prepared video

Recipe 1.3 adds capture for thirteen exact UnityFS video carriers while retaining
the HDR DDS workflow. Prepared AVC attachments contain one or more independently
coded, qualified 30-frame groups. A local pinned FFmpeg decoder verifies the
donor group. Stock sample extents, unedited payloads and the physical UnityFS
layout stay byte-identical. The patch installer checks and backs up the captured
original carrier. This external preparation workflow does not appear in the image editor.


From the ScriptNeko source checkout, list the approved carriers and start frames:

```text
python -m tools.prepare_nosleep_avc --list
```

Extract a stock group from your own exact bundle into an existing working directory:

```text
python -m tools.prepare_nosleep_avc mv_grandFinale_en_en work --stock-file original.bundle --first-frame 1710
```

Edit that one-second group locally. Encode a video-only donor at 1920x1080,
30 fps, 4:2:0, H.264 Main level 4.1, one IDR with repeated SPS/PPS and no
B frames. The FFmpeg options for this workflow are
`-c:v libx264 -threads:v 3 -pix_fmt yuv420p -profile:v main -level:v 4.1
-crf 18 -x264-params keyint=30:min-keyint=30:scenecut=0:bframes=0:aud=1:repeat-headers=1
-video_track_timescale 30000`. Supply `-r 30` before the raw H.264 input.
Select the exact approved local FFprobe to package the MP4 donor:

```text
python -m tools.prepare_nosleep_avc mv_grandFinale_en_en work --ffprobe C:/tools/ffmpeg/bin/ffprobe.exe --group 1710 edited.mp4
```

Include the original carrier during project import. Select the generated
`scriptneko-nosleep-avc` folder under Additional files in the patch creator.
Set `SCRIPTNEKO_NOSLEEP_TRUSTED_FFMPEG` to the approved local decoder path in
the Windows host environment before starting ScriptNeko. Both external tools
are optional local dependencies and are excluded from the ScriptNeko source
and application bundles. The tool displays precise errors if they differ from
the qualified hashes. This workflow has been exercised on Windows.

## Validation

The English complete-gallery filesystem host imported all 5,574 images and
16,439 text units, edited every text unit, changed pixels across all six native
formats and all three large bundles, and freshly recovered text, actors and
pixels. Its baseline no-op retained all 639 physical inputs byte-for-byte.
The catalogue-aware native host separately edited all six builtin textures and
verified all four related files, including active CRC and fingerprint checks.
The final recipe assigns its 642 physical files to unique source owners.

Each other locale passed all 127 native text documents through complete target
replacement and fresh native import, preserving all 13,220 actor labels and
unchanged original hashes. The shared image gallery is qualified once, rather
than repeating the same image data for every locale.

Native byte structure and original files are preserved. These checks qualify
file import/export, not running-game behavior, font coverage, all graphical
asset classes or another game edition. Legacy provider variants remain separate.
