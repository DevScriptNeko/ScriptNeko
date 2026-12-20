# Primary format facts and independent implementation

The original ScriptNeko code in this package is GPL-3.0-only. It reuses the
project's own independently written PCK and GST2 source. Packaging changes only
two imports to package-relative imports and adds registration. No external
implementation, game asset, runtime, key or resource table is distributed.

Primary Godot revision: `fe0e8e55752b0c2e64997025717b491703e0f8ad`.
Godot source is MIT; its [license](https://github.com/godotengine/godot/blob/fe0e8e55752b0c2e64997025717b491703e0f8ad/LICENSE.txt)
and source facts were checked in the project's retained source-identity review.
This attribution does not claim that MIT grants rights to game resources.

* [Ordinary pack reader](https://github.com/godotengine/godot/blob/fe0e8e55752b0c2e64997025717b491703e0f8ad/core/io/file_access_pack.cpp):
  the editor16 header carries the PCK/version labels, flags, data base, sixteen
  reserved words and directory count. Each record carries a padded UTF8 name,
  relative64 offset/size, MD5 and flags. Zero-flag plain resource access uses
  base plus relative offset. Encrypted and embedded routes are separate.
* [Editor exporter](https://github.com/godotengine/godot/blob/fe0e8e55752b0c2e64997025717b491703e0f8ad/editor/export/editor_export_platform.cpp):
  names are padded to four bytes and the header to sixteen bytes; bodies are
  copied consecutively. Per-member body alignment must not be invented. The
  independent append writer preserves the old body and updates typed fields.
* [PCKPacker](https://github.com/godotengine/godot/blob/fe0e8e55752b0c2e64997025717b491703e0f8ad/core/io/pck_packer.cpp):
  MD5 is stored content metadata; other configured alignment/encryption routes
  do not establish another accepted layout.
* [CompressedTexture2D loader](https://github.com/godotengine/godot/blob/fe0e8e55752b0c2e64997025717b491703e0f8ad/scene/resources/texture.cpp),
  `load_image_from_file`: framing stores PNG/WebP levels. The first decoded
  native surface determines actual channel format; a descriptor alone does not
  authorize rewriting RGB as RGBA. Later levels do not justify guessing how an
  unknown mip chain was generated.
* [PNG loader](https://github.com/godotengine/godot/blob/fe0e8e55752b0c2e64997025717b491703e0f8ad/drivers/png/png_driver_common.cpp)
  and [WebP loader](https://github.com/godotengine/godot/blob/fe0e8e55752b0c2e64997025717b491703e0f8ad/modules/webp/webp_common.cpp):
  actual native alpha/channel flags matter even when decoded pixels appear
  opaque. RGB PNG with tRNS can still represent an alpha surface.
* [W3C PNG recommendation](https://www.w3.org/TR/2025/REC-png-3-20250624/):
  framing, checksums, native color2/6, transparency and filter facts.

The color-box policy is a positively checked ScriptNeko representability
contract, not a claim that every game used that filter. The independent-mip
policy preserves all unselected levels and rejects a changed mode. Unknown
metadata, unsupported formats and layouts remain explicitly refused. No DRM,
activation or protection bypass is implemented. Primary source licenses and
independent code do not settle all game-specific distribution/modding rights;
those require a separate review before public release of a game patch.

## Loader-first channel policy

At the pinned Godot revision above, texture.cpp lines 640–647 choose the
first decoded actual format and convert later levels to it; lines 661–684
use that format. The non-STREAM branch forces the size limit to zero before
loading. A descriptor 5 alone therefore does not force global RGBA storage.
This distinct conservative implementation admits a first-RGB chain only
when the conversion would lose no alpha. Historical old-box opacity follows
by constant-255 alpha induction, independently of native storage uniformity.
STREAM rejection, strict descriptor-4 RGB and per-level preservation are
explicit plugin-domain limits. No native unknown channel data is guessed.


## Until Then optimized translation tables

The exact Godot 4.1 lookup identity comprises the slot, bucket seed and the
stored key hash. The writer appends replacement UTF-8 values and preserves
the original compressed blobs, locale metadata and lookup fields.
The Smaz dictionary is wire data from the pinned Godot source, distributed
under BSD-3-Clause. See `SMAZ-LICENSE.md` and the provenance in
`smaz_wire_dictionary.py`. The Python decoder is independent.
