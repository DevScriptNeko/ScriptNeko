# DDS/BC3 facts and scope

New DDS source is original GPL-3.0-only; original container/PNG MIT notice remains
verbatim. Full GPL text is included. No game pixels, tables, fonts or upstream
implementation source are included. Primary references are facts-only:

- Microsoft Direct3D block compression: little-endian BC3/DXT5 blocks and palettes,
  exact geometry/padded storage; [official documentation](https://learn.microsoft.com/en-us/windows/win32/direct3d10/d3d10-graphics-programming-guide-resources-block-compression).
- Khronos EXT_texture_compression_s3tc revision1.6: standard block selectors,
  four-color BC3 palette even when RGB endpoints are reversed/equal. Original
  specification/IP notices remain with the specification; no blanket patent or
  game-resource rights clearance is claimed.
- Existing Pillow12.3 publisher commitbb1d8e8ab8d29048624d96e3ee53cecf7c13d13d:
  Image.frombytes explicit decoder API; DdsImagePlugin selects RGBA/bcn/(3,DXT5).
  Its MIT-CMU code remains in the existing core dependency, not copied here.

The exact-palette policy is intentionally narrower than general BC3 encoding.
RGB565 expansion and byte interpolation use exact standard integer arithmetic;
hidden RGB under zero alpha is retained. Representability never quantizes.
Fresh native decode must equal every requested visible RGBA byte.
No shader/normal/gamma/GPU processing, second DDS level, proprietary transform,
key/filter/DRM or dynamic game-loader contract is inferred.
