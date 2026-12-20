# STEINS;GATE: Linear Bounded Phenogram — SC3 text, PNG and exact-palette DDS

Data-only exact-source recipe, disabled by default. Requires SDK2.22, optional `vn_mages_container` with `vn_mages_container:dds-bc3-palette`1.0.0, and `vn_mages_sc3`1.0.0. The six source fingerprints select the captured resource edition. Local platform/store remain unknown; VNDBv11660 is a factual title association.

## Current scope

- Four source bindings retain the qualified standardPNG graphics unchanged. LAY interpretation remains opaque; no original PNG corpus was reread to generate this combined metadata.
- Exact `USRDIR/script.mpk` retains its explicit SC3 configuration unchanged: 125 native files, 27,071 editable literal runs, 119 native positive text cases. Of these, 11,872 carry one of 89 explicit native speaker labels. Name literals remain opaque, with their original character codes retained. Unitless files retain native no-ops. Commands, expressions, opaque PUA placeholders and original body/trailer bytes remain protected. Unsupported glyphs refuse; no font patching occurs.
- Exact `USRDIR/system.mpk` selects 40 qualified legacyDXT5 DDS textures, 102 editable PNG views. Every selected texture received actual native decode, empty/equal no-ops, a representable selector edit and fresh all-view pixel checks. The fast block decoder is independently bound to the closed80f math proof; the native fullDDS-envelope comparison uses the same PillowBCN backend.
- DDS editing is restricted: changed RGB/alpha must already exist in each original block palette. Nonrepresentable translated images refuse clearly. No arbitrary lossy encoder or general image-translation claim is made. Large native images are tiled into separately identified views; preserve their dimensions. Bitmap textures whose native names contain FONT are ordinary raster scope only; glyph metrics/tables are not interpreted.
- The installed recipe passed a full SDK workspace import of all 778 selected PNG and DDS textures and 125 script documents. A mixed export edited all 27,071 text units and one graphic per selected image archive. A fresh native read verified the text, source speaker labels and five image edits. Unedited exports matched all six source archives byte-for-byte. In-game rendering remains unverified.
- Unselected DAT/LAY, audio/video, unknown objects and original archive body/gaps/trailers remain opaque native passthrough. No keys, protected-resource transform, game executable, API credentials, database or game assets are included.
- The local build contains 58 `KB2j` video files across 720p and 1080p. The installed FFmpeg can inspect the container headers, but its Bink decoder does not open these video streams. The SC3 character map also lacks all 18 Polish diacritics. Native font and video authoring are still open.

Bindings and new profile metadata are GPL-3.0-only; LICENSE is retained verbatim. The explicit functional-map notice remains below under its original terms.

## Explicit functional map provenance

The profile embeds the explicit ordered charset from CommitteeOfZero/sc3tools commit `2945fe1a65e9e69c9c39eabcf729fd3895c4998f`, file `resources/sglbp/charset.utf8`, 8,276 bytes, SHA-256 `b9f9b3ba6747d294ade63c3af8adf5da1e67a8d73e9365a6e5813aeefc416664`. Duplicate encoding uses the documented last-code policy. PUA compound codes remain opaque placeholders; compound labels and font artwork are not bundled. The public repository's MIT terms are retained below. Earlier third-party provenance and any independently creative arrangement are not independently certified; no blanket legal clearance is claimed. A user-supplied explicit local-map route remains available in the generic provider.

Original profile bindings/metadata: GPL-3.0-only; see LICENSE. Referenced functional-map data retains its stated MIT terms:

```text
The MIT License (MIT)

Copyright (c) Committee of Zero

Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated documentation files (the "Software"), to deal in the Software without restriction, including without limitation the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and to permit persons to whom the Software is furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.
```


## Recipe 1.2.0

New projects can upload PNG edits with colors outside the original DXT5
palettes. The codec retains native headers and unchanged 4 × 4 blocks.
When an exact edit cannot fit the original palettes, the changed block is
recompressed using Pillow's DXT5 encoder. This introduces BC3 quantization
within that block. Recipe 1.1.0 remains available for exact-palette editing.
