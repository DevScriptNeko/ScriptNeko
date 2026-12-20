# LUNARiA English scene animations

This optional game profile targets the exact Windows Steam edition of LUNARiA.
Enable it explicitly before creating the project and select the recipe ending in
**English and verified scene animations**.

The project accepts an authored, prepared `files/image/BGMOVIE.PAK` built from the
same stock archive. It requires the original LUCA member identities, the native
MVT headers, and matching stream dimensions and presentation times. The four
previously supported movies and 17 script-referenced animations are eligible.

Animations 701, 703, and 705 carry auxiliary pixels in the same video stream.
The corresponding prepared panels must retain their original pixels on every
frame. For these slots, the server operator sets
`SCRIPTNEKO_LUNARIA_TRUSTED_FFMPEG` to the approved local FFmpeg executable.
The host validates the executable digest before opening a candidate for decoding.

Animation 702 permits a new terminal VP9 keyframe while preserving its preceding
179 packets. Animations 718–721 and 723 permit changes inside their documented
final closed packet groups. Animations 706, 713, 724, and 725 are outside the
editable scope of this recipe.
