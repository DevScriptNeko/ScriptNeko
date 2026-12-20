# Sucker for Love English and GameMaker texture support

Optional GPL-3.0-only engine, disabled by default. SDK 2.25.0, plugin API 2. Install alongside the exact Steam 1574270 English recipe. No game content is distributed.

## Text

The primary English table is Dialogue_LOC.csv. Each physical row has a stable ordinal, even when two rows have the same translation ID. Only the English span can change. Kept bytes include the BOM, source identifiers, Chinese text, separators, irregular quote boundaries, CRLF endings and two unusual verse-ending semicolons. Retain the same [pause=…] tokens, LNBRK markers and embedded line breaks in order. Never insert an extra field separator. Speaker metadata reflects the original speaker cell. NONE is unlabelled and ??? remains unknown.

The second document is a virtual STRG.bin inside data.win. It represents the actual native string table. The formatter checks the pinned masked bytes and permits exactly 77 verified slots. Each field key ends with the original limit in UTF-8 bytes. Exceeding it fails. Keep existing pause, speed, font and line break tokens. Forty-eight speaker labels are resolved with the original CSV name table. The corresponding records have direct name key references. Changing the English names in the CSV does not rewrite the editor's source-speaker metadata.

## Images and preservation

The 46 native 2zoq atlas pages use a length-delimited BZip2 payload and the GameMaker fioq packet format. A 2048-pixel tile boundary keeps the largest 4096-pixel pages within the editor's frame limit. Change only the requested tiles and preserve dimensions. A separate loose raster maps Secret/logouse.png. The codec preserves all RGBA channels, including colors behind fully transparent pixels. The optional installed Numba accelerator compiles only the provider's numerical image loops. A Python fallback is available.

If the encoded image size changes, the writer regenerates TXTR offsets and lengths with native alignment. The 897 final AUDO pointers shift by one verified delta. The writer checks the immutable leading game chunks, the masked string table, page geometry, relative audio boundaries and the original audio payload digest. It does not interpret or alter executable game logic. Keep a clean source edition, export to a separate destination and discard partial output on any error.

## Sources and license

Format research used the GPL-3.0 [UndertaleModTool repository](https://github.com/UnderminersTeam/UndertaleModTool), including [texture descriptors](https://github.com/UnderminersTeam/UndertaleModTool/blob/master/UndertaleModLib/Models/UndertaleEmbeddedTexture.cs) and [GameMaker-specific packet definitions](https://github.com/UnderminersTeam/UndertaleModTool/blob/master/UndertaleModLib/Util/QoiConverter.cs). The local GPL-3.0-only vn_gamemaker_txtr provider supplied prior evidence about native sound relocation and bytecode-17 references. Standard Python libraries use the [PSF terms](https://github.com/python/cpython/blob/main/LICENSE). [Numba](https://github.com/numba/numba/blob/main/LICENSE) is an optional dependency under BSD terms. The external translation project [SFL-FD-Traduzido-PT-BR](https://github.com/NetoTTT/SFL-FD-Traduzido-PT-BR) was a discovery lead only. No clear reusable license was established and no content from it was used. No third-party code is bundled. No game executable or embedded game code was run.
