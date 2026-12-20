# Loose raster resources

This disabled GPL-3.0-only resource plugin registers two existing public SDK
primitives. It is reusable across exact-edition profiles without claiming that
an unrelated engine understands the game. It includes no game assets, external
executable, downloaded runtime, key material or new dependency.

| Codec | Version | Exact configuration |
| --- | --- | --- |
| `resource_loose_raster:single-file` | `1.0.0` | `member_name`: the original relative file name |
| `resource_loose_raster:raster` | `1.0.0` | `format`: exactly `png`, `jpeg`, `bmp` or `webp` |

The host owns source hashes, safe relative paths, bounded streams, immutable
originals, import/export, permissions and patch deltas. Each profile must bind
every physical input to SHA-256 and select the observed native format. This
plugin does not infer compatibility from a file suffix or unpack a directory.

Native geometry, alpha and supported image metadata are preserved through the
SDK. Unchanged and equal-frame output retains original bytes. JPEG, palette and
mask edits that cannot be represented exactly are refused. Spatial atlas views
remain part of one native image. Animated images and arbitrary proprietary
textures need separate providers; renaming an output extension is unsupported.

All underlying code is available in this repository's public SDK and
`src/scriptneko/game_assets/{single_file,raster}.py`; no third-party game parser
has been copied. The host's existing image-library provenance and license
notices still apply. Profile source/edition and native/runtime qualification
remain separate from the provider registration. No redistribution rights in
game material or blanket legal guarantee follow from technical compatibility.
