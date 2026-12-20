# NeXAS native codecs

The independent engine package supports the exact Baldr Sky Windows Steam recipe. The native PAC format contains a contiguous data range followed by a length-delimited, Huffman-coded index. A fixed byte complement is part of the documented on-disk index encoding. Stored data is either plain or standard zlib. The implementation requires no game executable, title-specific secret, activation or network service. The writer preserves the original tag, raw label fields, member order, unchanged stored bytes and storage mode. It uses an inert bitstream parser and a bounded Huffman tree.

Separate archive adapters retain native storage3 (every member is zlib-compressed, including equal-length representations) and storage4 (plain or zlib according to the native length fields). The original storage4 configuration still rejects storage3. The exact Dive1 graphics container passed its own native pixel-edit and byte-exact no-op proof.

The literal scenario adapter parses the fixed-width instruction table, a counted zero-terminated string table, a properties table and fixed-size constant rows. It admits only qualified static literal arguments of the observed message calls. The editor exposes the body and carries the explicit name argument as metadata when present. The writer changes only the selected string spans, retains the original CP932 encoding and control sequence, and preserves the rest of the native script.

The separate protected-control adapter supports the same native operand/table grammar with ordered native control packets, ruby boundaries and recipe-witnessed voice suffixes. It preserves the exact ESC-plus-space packet and unknown opaque mode words without assigning guessed semantics. The legacy adapter remains available under its original identifier. See `CONTROLLED_TEXT_FACTS.md` for the source references and write contract.

The image adapter uses the SDK's standard PNG/BMP reader and writer. A separate adapter accepts only the observed bitmap convention in which the size field counts zero padding after the pixel rows. The native header and padding are restored byte for byte.

Format facts were verified against locally installed inputs and independent published implementations. This package contains no original game assets, binaries, keys or third-party implementation code. Publisher permissions and distribution rights for translated game content are a separate question from format interoperability.

- [zbspac PAC format documentation](https://github.com/uyjulian/zbspac/blob/master/PackageFormat.txt)
- [GARbro NeXAS PAC implementation](https://github.com/morkt/GARbro/blob/master/ArcFormats/Nexas/ArcPAC.cs)
- [NeXAS_DX binary format research](https://github.com/Karaik/NeXAS_DX)
- [Official Steam edition listing](https://store.steampowered.com/app/741140)

The optional Baldr data profile names the admitted Config.pac tables and literal columns. FIL byte planes have a verified unsigned little-endian width/height header and single intensity byte per pixel. Both adapters validate original dimensions and layout before accepting edits.
