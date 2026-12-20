# CRI Iwaihime native codecs

This engine plugin implements the exact local Steam game formats declared by its separate profile. It reads clear ITOC-based CPK archives, keyless CRILAYLA and LZSS compression, XTX textures, and indexed language records. It requires the ScriptNeko game-assets dependencies for NumPy-based texture tiling. Numba accelerates CRILAYLA decoding when available.

## Format notes

- CPK 7.14 uses 2,048-byte entry alignment in this profile. The qualified background archives use the clear ITOC DataH table with ascending 16-bit IDs and 32-bit sizes. The physical file ends at the last payload, while the header includes its nominal final padding. Rebuilding updates the original size cells and copies untouched payloads byte for byte.
- Full-size surfaces use CRILAYLA. The raw prefix holds the original XTX wrapper. The texture can be ARGB8888 or BC3. The thumbnail archive stores native BC3 XTX directly. Full-size and thumbnail images have corresponding native IDs and remain independently editable. BC3 edits must reproduce the chosen pixels exactly with the original block palettes.
- The localized message files use a bounded LZSS stream with the uncompressed size as the first little-endian word. The decoded streams contain three indexed, NUL-terminated text tables. The script's bounded chapter directory supplies exact message references and optional preceding speaker-name references. The writer preserves the script, inactive language slots, unselected records, and the opaque terminal bytes.
- The system archive projects only independently bounded BC3 slots from qualified LZSS banks. Changing a slot retains the directory and every unrelated byte within that bank. Font images, opaque bank records, video, audio and alternate opcode layouts remain outside the verified scope. Game runtime and handling of translated glyphs are outside the verified scope.

## References

- [CRIWARE CPK loading](https://game.criware.jp/manual/unity_plugin_en/latest/contents/fs4u_keys_fileload_cpk.html)
- [CriPakTools CPK and clear UTF layout](https://github.com/esperknight/CriPakTools/blob/master/CriPakTools/CPK.cs)
- [cpktools CRILAYLA format observations](https://github.com/kamikat/cpktools/blob/master/cpk/crilayla.py)
- [GalgameReverse published Iwaihime LZSS observations](https://github.com/YuriSizuku/GalgameReverse/blob/master/project/criware/src/iwaihime_sn.c)
- [arc_unpacker XTX format observations](https://github.com/vn-tools/arc_unpacker/blob/master/src/dec/cri/xtx_image_decoder.cc)
- [Microsoft block compression formats](https://learn.microsoft.com/en-us/windows/win32/direct3d10/d3d10-graphics-programming-guide-resources-block-compression)

The implementation uses original code and does not package game resources, authentication material, or tools that modify the executable. Test fixtures shipped in this repository are synthetic.
