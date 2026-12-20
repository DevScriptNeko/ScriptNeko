# GameMaker fixed-prefix PNG codec

Disabled by default. This independent implementation supports two separately
pinned FORM/TXTR PNG variants: GEN8 bytecode 17 with 12-byte descriptors and
GEN8 bytecode 15 with 8-byte descriptors. Native source data remain local. It
does not decode code, licence information, or protected resources.

The PNG replacement must fit its original fixed-size prefix; incompatible or oversized edits fail. When a fast PNG encoding does not fit, the image codec retries with stronger bounded compression, retaining native metadata and verifying the requested pixels. This improves representability but cannot guarantee that every edit fits. Descriptor fields and all opaque bytes are preserved. Field semantics and game runtime compatibility remain unverified. A game-specific exact-fingerprint profile is required. No game assets are distributed here.

An existing `snPD` chunk has ambiguous ownership. Such a source can be read and copied unchanged, but editing it is refused rather than dropping the chunk. This also limits repeated editing of outputs that contain padding.

The host must keep each output stream exclusively owned for the duration of
the operation and discard a partial output if an error or cancellation occurs.
The write-only SDK stream cannot detect another holder changing bytes already
written while preserving the stream's apparent length and position.

## Separate native atlas growth variant

`form-txtr8-native-growth` uses the exact
`red-strings-gm15-txtr8-append-final-audo-relocate-v1` configuration variant.
It appends changed PNG payloads within TXTR and relocates the final AUDO chunk
and its checked absolute entry pointers. Audio payloads and texture identities
remain unchanged. It rejects other chunk layouts and does not modify CODE.
The paired `growing-rgba-png` codec uses
`gamemaker-native-rgba8-png-growth-v1`; reviewed images are bounded to 2048
pixels per axis. Existing fixed-prefix variants retain their original limits.

The installed Red Strings Club corpus passed fresh pixel verification for all
11 atlases after arbitrary RGBA edits and growth, with all 260 audio payloads
preserved byte for byte. This component result does not establish a complete
game profile: script cache lifecycle and whole-project SDK integration have
separate qualification gates. The `loose` and `raster` aliases expose standard
SDK single-file and raster primitives for independently qualified loose art.

## Birth ME Code VNgen dialogue

The exact supported GameMaker bytecode 17 FORM has ordinary CODE, FUNC and
STRG chunks. String use is traced through native function-reference chains to
the public VNgen text create/replace signatures, with an explicit string
operand for the speaker where one exists. A candidate string must be used
exclusively by a validated dialogue operand. Replacements fit the original
UTF-8 string windows, with no relocation or bytecode changes.

Technical references are the pinned GPL-3.0 [UndertaleModTool bytecode model](https://github.com/UnderminersTeam/UndertaleModTool/blob/f43e12c445c37d50dc6244caa12ccab232983f3f/UndertaleModLib/Models/UndertaleCode.cs)
and the VNgen vendor [text and character documentation](https://docs.xgasoft.com/vngen/getting-started/first/first-scene/).
The implementation is independent and contains no vendor or game source,
assets, executable tools or DRM handling.
