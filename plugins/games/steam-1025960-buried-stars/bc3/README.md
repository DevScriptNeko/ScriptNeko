# Buried Stars — one BC3 image (experimental)

Experimental data profile, disabled by default. Requires Plugin API 2,
SDK 2.23.0 and the `vn_unity_container` 1.8.0 plugin. Both that codec plugin
and this data profile must be installed and enabled separately. The required
archive and image codec contracts are version 1.0.0. A later codec plugin is
compatible only if it still supplies those exact contracts and versions. It selects
one 1920×1080 image in a single fully SHA-256-pinned Unity bundle. This narrow
selection does not cover other graphics, dialogue, sound, fonts or other builds;
it is not evidence of useful text in the selected image.

The codec edits only colours already representable by the original BC3 block
palettes. General translated PNGs will frequently be rejected. Dimensions and
mip count cannot change. An original-palette one-pixel sample passed host no-op,
changed rebuild, fresh import and delta round-trip. The sampled game itself was
not launched and loader, dependent metadata, external hashes and runtime
acceptance are **not verified**. The adjacent text `.manifest` may describe
build-time CRC/hash data; its presence alone does not prove runtime validation.
Do not claim a functional game patch without independently confirming the
loader and any additional integrity/dependency contracts.

The tested one-pixel rebuild increased the bundle from 2,080,942 to 4,161,927
bytes because the native rebuild preserves original data and appends changed
data; the associated test delta was 715,078 bytes. These are sample results,
not guaranteed output sizes for other edits.

No game data, asset, script, executable, font or key is distributed here.
Author-supplied content is GPL-3.0-only. Unity and BC3 formats are supported
through the existing separately maintained codec plugin.
