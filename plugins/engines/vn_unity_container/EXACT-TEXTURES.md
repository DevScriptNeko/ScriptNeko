# Exact stream-preserving mixed textures

The additive package selects only `5.5.0f3` and `2019.4.36f1` Windows player layouts. All previously public provider modules, IDs and variants remain unchanged. New image and mixed-package wire versions are **1.1.0** in provider package **1.5.0**; SDK2.22 or later is required.

| Image codec | Explicit variant |
| --- | --- |
| `vn_unity_container:texture2d-raw-explicit` | `texture2d-raw-two-labels-normalized-zero12-v1` |
| `vn_unity_container:texture2d-bc1-explicit-palette` | `texture2d-bc1-two-labels-normalized-zero12-palette-v1` |
| `vn_unity_container:texture2d-bc3-explicit-palette` | `texture2d-bc3-two-labels-normalized-zero12-palette-v1` |

Every configuration also requires the exact `unity_version`. The image API uses a **private normalized inline envelope** with an exact12-zero suffix. It is not blindly written as a native streamed object. Existing actual inline textures retain their observed12-zero suffix. Native source layout and game runtime are separate claims.

The package codec is `vn_unity_container:serialized-mixed-textures`, variant `serialized-mixed-raw-bc1-bc3-two-labels-ress-append-v1`. Supply one exact `asset_file`, `resource_files` and optional aliases selecting only those supplied files. One `GamePackage` owns each complete assets/resS group. Disjoint `raw/`, `bc1/`, `bc3/` virtual member prefixes select the image family without duplicate physical inputs.

Changed streamed textures stay streamed. Their original native descriptors retain every byte except the documented32-bit resource offset. Exact changed mip/pixel bytes are appended to the same resource sidecar at a bounded four-byte boundary, with zero padding. The original resource prefix and all old/overlapping payloads remain byte-exact. Changed descriptors are appended by the existing SerializedFile writer; unknown objects and prior body bytes survive. Empty/equal export returns the original complete group exactly.

Raw channels and independent mip/tile dimensions are retained. BC1/BC3 editing changes only selectors from existing block palettes, preserving endpoints and unselected/padding pixels. New colors or alpha outside the original palette refuse explicitly; there is no lossy compressor. Zero placeholders, unknown formats and other player labels remain opaque.

The implementation uses original GPL additions and the existing bundled Pillow decoder. Prior license notices remain intact; no external implementation, game code, keys, resources or fonts are supplied. External manifests, game-specific integrity checks, GPU rounding and game-runtime acceptance require separate qualification.
