# Silky variable-directory ARC, indexed MES and AKB rectangles

Original GPL-3.0-only implementation for a narrow Windows Steam variant. For local, legally obtained inputs only. The optional profile lives in profile_nanairo_en. The image adapter requires NumPy and the SDK raster dependencies. Numba may accelerate the bounded decompressor. A pure Python LZSS implementation works without Numba.

## Format boundaries

* ARC retains the original directory byte length, opaque name fields, record order and every unmodified payload byte. Records have a one-byte name length and three big-endian size/position words. Only contiguous data streams with expected boundaries are accepted. Names are never deciphered. Modified compressed streams use legal literal-only LZSS groups, which can increase output size. The original source is required.
* MES reads only an indexed record with its exact message number and one qualified printable text opcode. Offsets and all nonliteral bytes stay unchanged. Unsupported records are not scanned for guesses. The format does not expose bytecode, protected strings or executable functions.
* AKB preserves the 32-byte image header, rectangle origin and canvas. It edits stored pixels only, with bounded row reconstruction and a fresh pixel check. No support for overlays, unknown flags or empty payloads. Alpha cannot be added to RGB rectangles.
* Local validation is separate from runtime acceptance, renderer fidelity and public release permission. Only ordinary container framing and compression were implemented. No switch to disable protection or modify executables is provided.

## Review references

[Silky container coverage](https://github.com/kenkyuuka/tamago) and [AKB layout](https://github.com/morkt/GARbro/blob/master/ArcFormats/Silky/ImageAKB.cs) describe format facts under MIT terms. [MES tooling documentation](https://github.com/TesterTesterov/mesScriptAsseAndDisassembler) helps distinguish unrelated variants. No third-party implementation, game code, assets or keys were copied. [Polish copyright law](https://eli.gov.pl/eli/DU/1994/83/ogl) and [Directive 2009/24/EC](https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:32009L0024) do not by themselves establish permission for public translation distribution. Review the applicable rights and game licence first.
