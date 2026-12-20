# Propeller plain MPK, MSC and MGR

The exact Tokyo Babel Steam-associated edition stores its MPK terminal
directory in a fixed 0x58 byte representation. The same value occurs across
all examined archives and encodes the known zero filename padding. It is
ordinary layout serialization with no secret, authentication or access
decision. Plain MSC is separately recognized by its native zero header.
Other payload representations are outside this codec.

The engine codec is an independent GPL-3.0-only implementation. Format
references were the pinned MIT GARbro [directory](https://github.com/morkt/GARbro/blob/b09ee4570ccb1daf6ac56710ee8934dc0b8baeb0/ArcFormats/Propeller/ArcMPK.cs)
and [image container](https://github.com/morkt/GARbro/blob/b09ee4570ccb1daf6ac56710ee8934dc0b8baeb0/ArcFormats/Propeller/ArcMGR.cs)
descriptions, and the pinned GPL-3.0 [MSC tool](https://github.com/TesterTesterov/mscScriptTool/blob/aeb117dcadc3713f62bc748cb82a2c0279ea70a7/mscScript.py)
for factual command and label field layouts. No third-party source or assets
are incorporated.

MSC keeps native branch label IDs stable and relocates the two offset tables
at instruction boundaries. Character links use an immediate native voice
command and preserve its group. The [publisher cast](https://www.mangagamer.org/tokyobabel/)
supplies display spellings for matching groups. Other groups retain their
native identifiers. MGR supports native indexed and true-color BMP frames,
including straight alpha in BGRA. Edited frames keep dimensions, bit depth,
scanline padding and opaque trailer bytes. Indexed edits must fit 256 colors.

## Large BGRA32 frames

The separate `vn_propeller_plain:mgr-large-bgra32` codec exposes spatial PNG
tiles up to 2,048 pixels per side. It admits ordinary 32-bit, positive-height
BMP frames up to 8,192 pixels per side and 32 million pixels per frame, while
retaining the original 128 MiB native-container and aggregate image budgets.
The legacy MGR variant keeps its original limits and behavior.

Tile edits rebuild the same native BMP frame and MGR frame directory. Native
frame count, dimensions, BGRA channels, header fields, padding, trailer bytes
and untouched compressed neighboring frames remain unchanged. The native
Tokyo Babel 3,786 by 4,604 image passed exact no-op, arbitrary RGBA pixel edit,
comparison of all other BMP bytes, and a mixed text/image filesystem host
export with fresh native reads. Complete-gallery qualification is recorded
separately; game execution and font coverage are not implied.


## Tokyo Babel media and mirrored graphics

`vn_propeller_plain:mpeg-loose` retains exact raw MPEG carriers as captured
sources. The patch creator independently verifies a prepared movie before
the release builder computes its delta.

`vn_propeller_plain:tokyo-mirrored-compact-mpk` projects the 211 unique
graphics of the pinned `k.mpk` once. Export updates both physical copies of a
changed graphic. The original member order, names and the nested zero-byte
marker are preserved. The compact rebuild recalculates both terminal offset
tables and leaves all unchanged image member bytes intact. The generic MPK
codec and historic recipes retain their original representations.
