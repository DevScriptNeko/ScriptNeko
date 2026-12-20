# SeaBed: native English scenario and graphics

This data-only profile targets the exact fingerprinted Windows x86 edition.
Enable the current `vn_unity_container` and `vn_kirikiri` providers. The selected
source language is English; other language branches remain unchanged.

The profile selects:

- 19,849 story spans and 492 literal English save/title attributes in 238
  nonempty TextAssets. The remaining scenario/code objects stay unchanged.
- All 3,541 positive game Texture2D objects and 66 native font/mask atlases,
  across 245 bundles and one loose serialized/resource pair.
- Four exact asset layouts: Unity 2019.2.12f1, 2019.2.14f1, 2021.1.7f1,
  and 2022.1.20f1, loaded by the original Unity 2022 player.

BC1/BC3 edits use native lossless RGBA32 storage. RGB24 retains opaque alpha;
Alpha8 font/mask views retain white RGB. Geometry, mips, unrelated native objects,
resource prefixes and original control fields are preserved. Four empty game
texture records and 40 stock Unity textures are not editable game graphics.

The scenario writer has a distinct 128 MiB append budget; the original selected
32 MiB variant remains unchanged. Literal title values use only source-proven
native quoting. Unsupported control or quote combinations are rejected rather
than interpreted or repaired. FBFMacro and the code-only initialization source
remain unchanged.

The full physical closure contains 499 files. Runtime and build manifests are
read-only. Inert inspection proves the original local loader supplies zero CRC
and zero offset; no runtime, integrity setting, or game code is modified.
Private compressed snapshots are accepted only after a complete SHA-256 match
against the freshly inspected physical source.

The native scripts and parser do not provide a qualified dialogue-to-character
field. Names are not inferred from prose, chapter titles or background images.
This limitation remains explicit even when text and graphics qualification is
complete. Gameplay, rendered fonts and translated line layout are not certified
by game execution.

The combined registered SDK host imported all 499 physical files, 238 text
documents and 3,607 images. All 499 native no-op outputs were byte-identical.
It changed all 20,341 literal text targets and 444 images spanning every native
graphics group and observed format. Fresh native import verified every text
target, all 3,888 image views and all read-only files. The complete host test
finished in 1,917.937 seconds; the original source hashes remained unchanged.

Original profile metadata and implementation are GPL-3.0-only. No original game
assets, executable code or fonts are distributed by this profile.

## Direct attribution 1.4

The optional English profile labels 149 fields. This includes 23 fields
from publisher references, 18 from bilingual introductions and 108 from
explicit speech attributions in the same line. A quotation can span several
fields. A short name is not expanded. Nothing is inferred for adjacent lines.
The text test covered all 238 documents. Image selection is unchanged from
1.3. This is partial coverage.
