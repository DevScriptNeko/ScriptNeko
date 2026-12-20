# Lucy: qualified graphics

GPL-3.0-only; data-only version 1.0.0; API 2 / SDK 2.20.0; disabled by default.
Enable the separate `vn_nknoevl` 1.0.0 engine. No original resources are included.
The [official Steam title](https://store.steampowered.com/app/430960/) identifies
this Windows edition; depot/build metadata was not supplied. Exact whole-file
SHA-256 pins protect both `Images.nkpack` and `Particles.nkpack`. Select their folder.

The profile selects **885 qualified images**: 880 JPEG/PNG images from Images
and five from Particles. One cursor remains passthrough. Every selected image
passed full native decode and byte-identical empty/equal no-op. Raster edits
obey the public codec representation: JPEG is lossy; PNG pixel changes are exact
when representable. The original canvas and supported native mode are retained.

Both complete archives passed a byte-identical no-op into SHA sinks. A native
one-pixel PNG edit per source reparsed to exact pixels and rebuilt with all old
file bytes and unselected member records unchanged. Two actual host samples
imported one already qualified PNG per archive with other entries passthrough,
then passed no-op and edited native export/reparse. These bounded samples are
not a claim that all 885 images were imported into one real host workspace.
Original source SHA-256, size, modification time and file identity remained
unchanged. All authorized temporary C copies and host outputs were deleted.

This is a graphics-only profile. TXT/XML/Lua dialogue grammar, particle-system
semantics, audio/video, fonts and runtime rendering/acceptance are unverified.
No game executable was run. Unknown/cursor resources and all other packages
remain unchanged. The engine README records its primary structural reference,
fixed metadata representation, standard compression and bounds. This licence
grants no rights to original assets or translation distribution. VNDB identity
is omitted because it was not independently verified for this exact edition.
