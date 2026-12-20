# AI: THE SOMNIUM FILES — nirvanA Initiative: RGBA32 opt-in

Separate disabled data-only recipes for the reviewed local Windows edition
associated with Steam app ID **1449200**. Requires SDK 2.25.0,
`vn_nosleep_msgpack` 0.6.0 and `vn_unity_container` 1.14.0.
Enable this profile package for exact new image colours. The normal native-assets
profile retains its original BC format contracts. Enable one of these profile
packages for automatic recognition.

The four source locales retain the normal profile's qualified dialogue and
native actor-link routes: English (31,644 units), Japanese (31,229), Simplified
Chinese (31,032), and Traditional Chinese (31,040). This variant changes only
the image route. It includes the same 6,324 LDR images: 5,377 in native bundles
and 947 in loose serialized/resource groups. The 210 HDR textures remain opaque.

Changed BC1/BC3/BC7 textures use exact RGBA32 mip chains, preserving dimensions,
mip count, names and opaque metadata. New payloads append; original resource
and bundle payloads remain intact. Unchanged textures retain their original
format and bytes. Alpha8 masks retain mask semantics and RGB24 retains its
native alpha restriction. No global codec size or layout limit is relaxed.

All graphics form one 554-file native closure, including exact read-only
`UnityPlayer.dll` and catalog fingerprints. Both files are copied unchanged
locally; unchanged read-only dependencies must not become installer payload.
This profile does not execute the game or modify its executable.

The reviewed catalog uses local loads with zero graphics CRC values. Other
players, catalogs and source editions require separate qualification. Runtime
game rendering, fonts and custom shader compatibility remain unverified.

See `vn_unity_container/RGBA_PROMOTION_FACTS.md` for field contracts, bounds,
evidence scope, and primary references for the independent implementation.
