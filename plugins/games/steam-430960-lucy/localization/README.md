# Lucy: native text and lossless images

Enable `vn_nknoevl` and `vn_nknoevl_extra` 1.1.0. This Windows Steam recipe
requires all six fingerprinted files: Scripts.nkpack, Images.nkpack,
Particles.nkpack, Localizations.xml, Engine.dll and d3dx9_40.dll.

The profile exposes 7,540 dialogue commands, 160 additional scene labels and
28 system fields across two physical XML copies. Fourteen system strings are
mixed Korean/English; both copies are selected. Explicit name-script labels
provide 3,056 actor associations; no identity is inferred from voice filenames.
Commands, placeholders, font names, line order, UTF-8 BOM and CRLF stay native.

All 886 archive images are selected: 570 PNG, 315 JPEG and one CUR. JPEG edits
use lossless opaque PNG under the original member names. Inert inspection
links the ordinary resource buffer to the pinned DirectX in-memory image API,
which supports JPEG and PNG. The two renderer DLLs remain read-only. Original
JPEG metadata and bounded post-EOI bytes stay in an inert PNG ancillary chunk.
CUR RGB edits preserve alpha, hotspot and mask.

The spooled archive variant preserves the ordinary NKNOEVL layout and native
uint32/per-member bounds. It prepares up to 1 GiB on temporary disk instead
of retaining all compressed changes in RAM. The legacy codec keeps its
original 256 MiB aggregate preparation policy.

A normal six-source SDK host imported 44 text documents and 886 images. All
six native no-op outputs were byte-identical. Every 7,728 text field and every
image view was changed, exported and freshly verified with the original actor
associations. The real patch contained only README.txt and an EXE; four game
files changed and the two renderer dependencies had no patch payload.

Audio ID3 metadata, launcher pictures and executable code are outside editable
story artwork. Automatic cursor.lua loading, fonts, gameplay, GPU rendering
and translated layout were not executed or certified. No original game assets
or executable code are distributed. Implementation and profile metadata are
GPL-3.0-only.
