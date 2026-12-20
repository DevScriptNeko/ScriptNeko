# Local HyPack 300 support

Enable the **HyPack local English tables and art** engine and the matching game profile in ScriptNeko. The engine is opt-in and uses Plugin API 2 and SDK 2.25.0. Select English as the source language. Use the exact source directory and export to a separate destination. Keep the originals for future imports. Existing profiles remain independent.

## Storage

The supported archives have a clear HyPack 0x300 directory with 48-byte records, native alignment, per-member CRC16 and an archive CRC16. The decoder accepts only method 0 and method 2 selected records and rejects other storage methods, unqualified layouts, names and extents. It requires a stock profile SHA-256 for the initial library selection. The checksums cover stored bytes. Decompression uses no key, executable, game library or network access.

Method 2 is a block stream. Each block specifies the stored length, including the header, and the original size of up to 8,192 bytes. It represents the Burrows–Wheeler last column and rotation index through move-to-front ranks. The optional entropy stage uses a 31-bit arithmetic interval with a 12-bit quasistatic model and an end marker. The implementation uses binary search over cumulative masses and a stable sort to reverse the rotation order.

When bytes change, the writer appends a native method-zero record payload and a new directory, then updates offsets, lengths and both CRCs. It retains all unrelated records, the complete previous data area and original compressed bytes. Archive sizes increase. An equal or empty edit preserves the entire file. This is format-level support. Runtime loading, Steam behavior, character coverage and layout inside the game were not tested.

For BMPs the raster adapter accepts the witnessed 8-bit BI_RGB size convention with two trailing bytes. It adjusts the size only for the underlying SDK raster view and restores the original header and trailing bytes on export. Preserve the original image dimensions and native palette when editing indexed BMPs.

## English scenarios

Version 1.1.0 adds Symphonic Rain SR10 support alongside Nurse Love Addiction SA10 and the English song tables. The formats have separate identifiers and check their native signatures. Each scenario binds a length-prefixed UTF-8 table to literal print and choice records. SR10 accepts one to four consecutive choice IDs followed by zero padding. The writer adjusts the text section size, total size and native alignment while keeping all preceding control sections and layout-only fields intact.

An explicit bracketed label opens a local speaker context. Recognized newline, wait and in-line event sequences can continue it. Other commands and choices end it. SR10 preserves consecutive simultaneous labels. A fingerprint over the immutable sections and original label positions selects a compact speaker identifier sequence for the supported SR10 scripts. This keeps speaker context stable even when every display name is translated. The plugin does not assign identity from unlabelled quotations.

## Research and license

The implementation is independent GPL-3.0-only project code. [GARbro's HyPack dispatch](https://github.com/morkt/GARbro/blob/master/ArcFormats/Hypatia/ArcKogado.cs) has an MIT notice and identifies the two compression choices. Method 1 is Mariel, a literal and backward-reference compressor. It is absent from both observed installations and remains unsupported. A distinct transformation mode is outside this plugin and was not present. The [Cocotte format reference](https://github.com/morkt/GARbro/blob/master/ArcFormats/KogadoCocotte.cs) carries a GPLv2 notice. Only format facts and indispensable wire parameters were considered. The external implementation is neither imported nor bundled. The independent Python decoder uses ordinary arithmetic, stable sorting, the standard library and the public ScriptNeko SDK. The [SymphonicRain-ENX project](https://github.com/masagrator/SymphonicRain-ENX) identifies related script formats on a different platform. The repository lists no license at its root. No code, patches or assets from that project were used. SR10 support was derived by comparing the local unencrypted data records with this project’s existing SA10 parser.

Only metadata and small original-speaker identifiers accompany the provider. No scenario text, lyrics, artwork, audio, or video files are shipped.
