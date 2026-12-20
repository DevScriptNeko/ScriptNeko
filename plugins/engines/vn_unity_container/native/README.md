# Qualified native Crunch helper

The active helper hash below records a private qualification artifact; the
public source checkout does not include that DLL.

This technically verified helper uses Windows x86-64 **/MD exact-only** code.
It adds no runtime DLL files. Its runtime dependencies resolve to the already
bundled CPython `vcruntime140.dll` / `vcruntime140_1.dll` and Windows 10/11 UCRT.
It does not require `MSVCP140.dll`.

Upstream: https://github.com/Unity-Technologies/crunch/tree/8708900eca8ec609d279270e72936258f81ddfb7

- Upstream license: ZLIB, retained in `CRUNCH-LICENSE.txt`.
- Embedded component declarations and notices: `THIRD_PARTY_NOTICES.txt`.
- Original ScriptNeko C ABI and exact-block extension: GPL-3.0-only.
- Source files: `tools/native_crunch_bridge.cpp`, `tools/scriptneko_crunch_blocks.inl`.
- Build recipe: `tools/build_native_crunch.py --crt dynamic --exact-only`.
- Curated public corresponding-source archive SHA-256:
  `0701b1dd76d254698ad0cea4a19efee1deab9966487305afdd724d0f2f5ed32b`.
- Original pinned upstream archive SHA-256:
  `9b6d3b6464aa3071316d165241b0abfd142f07ba9b6254250063431a66b0e586`.
- Active helper SHA-256:
  `ebbbf4a33fa0e940b9ebc0b6e4ab47871cd3c2fae107fdd5e43d994db4fa20ae`.

The exact helper accepts native CRN, verifies checksums and bounded dimensions,
and transcodes BC1/BC3 mip levels. Its original extension imports native block
endpoints and selectors into exact codebooks, then calls upstream entropy
packing without quantization. Fresh transcode verifies every resulting block.
The optional lossy RGBA compressor is deliberately omitted. Application image
editing uses the existing palette-preserving BC writers and exact CRN packing.

The exact-only build changes the maximum single dimension in inc/crnlib.h
from 4096 to 8192. The bridge still limits total mip pixels to 32 Mi and the
payload to 128 MiB. All 426 test textures passed exact block round trips.
419 matched the previous helper byte for byte and seven required the new
limit. All 426 matched the independent decoder in development tests.

Earlier qualification compared identical input with the previous MT helper: all 525
real CRN payloads produced identical repacked CRN bytes, block data, checksums,
mips and user data. Three actual image decode/partial-encode comparisons also
produced identical bytes. Own BC1/BC3 synthetic tests cover untouched mips.
Bundled Python with a minimal PATH loaded the two runtime DLLs from the
bundled CPython directory and UCRT from Windows System32.

This is functional and provenance evidence, **not public binary release
approval**. Microsoft runtime redistribution, corresponding-source packaging,
the full application license audit, native security review and a Linux helper
build remain separate release checks. The project stays GPL-3.0-only; no new
license exception is introduced.

Primary guidance reviewed:

- https://learn.microsoft.com/en-us/cpp/windows/redistributing-visual-cpp-files
- https://learn.microsoft.com/en-us/visualstudio/releases/2022/redistribution
- https://visualstudio.microsoft.com/license-terms/vs2022-ga-community/
- https://www.gnu.org/licenses/gpl-faq.en.html#WindowsRuntimeAndGPL
