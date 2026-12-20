# ShiinaRio / Libra trial — historical record

The 18 October 2026 record covered Libra trial 1.0, ShiinaRio 2.50, explicitly distinct from WillCo/RIO and AdvHD/Will. Its five containers were WARC 1.7; engine/container versions were not conflated. Former packages were later archived/replaced. See [New plugin standard](../development/NEW_GAME_PLUGIN_STANDARD.md) and [rewrite status](../development/game-plugin-rewrite/STATUS.md) for current scope. Complete original: maintainer documentation-history archive.

The complete original is preserved in `reference/documentation-history/2026-10-26/original-documentation.zip` under this document's original path.

## Input, dependencies, and preservation

Five archives totaled 945 369 218 bytes with 1534 physical records: 1482 first-name hits and 52 shadowed later records. Native lookup chose first hits; shadows remained in snapshots/archives. INI selected start.scn in LIBRA_TS.WAR. No saves/preferences/game execution were accessed.

The historical Package API 2 contract explicitly supplied five WAR plus a fingerprinted EXE read only as data, because its resources participated in the transform. Code never searched host disks for EXEs/keys or redistributed those resources. WARC used 32-byte names/56-byte records, maximum index 0xE0000, proved YPK/YH1; absent YLZ was not advertised merely because native methods existed. Static analysis established missing build-ID key initialization; inverse index transforms matched full EOF/zlib/checksums. This historical protection research is not authorization for current bypass or public release.

Package enumeration exposed 1391 confirmed logical members while preserving all 1534 physical records; 91 unknown active records stayed opaque, including valid raw DUMMY.TXT. Six native no-op files matched full SHA-256.

## Text and graphics

Story text lived in TT/TK01…TK05 DSL, not arbitrary compiled-SCN strings: 4025 confirmed text/name fields with separate identity/display. Native bounds were 128-byte base names, 32-byte aliases, 1024-byte text including controls/terminator/wrapping reserve. Ruby used 24-byte records, at most 66 per full display block; a closed native table of 167 allowed reading glyphs was checked independently. CP932 encodability alone did not imply ruby visibility.

Separate fixed-capacity SCN UI exposed 65 confirmed MessageBox fields in 79 spans of four files, preserving every byte outside them. Space padding retained original CP932 capacities/terminators; overflow failed without instruction relocation. FindWindow titles remained technical identity. This was deliberately partial VM/UI coverage alongside complete confirmed TXT story fields.

All 271 physical S25/4314 frames were independently checked, including 219 active assets/4262 views. Seven real image edits included the three largest. Native blending comparisons caught alpha 255 differences between literal/repeated runs; untouched edited-row methods remained preserved. Shared-row fixups/counts, slots, empty headers, geometry, and aliases were modeled rather than flattened. Over a million segments used one immutable 20-byte table/segment instead of Python-object lists. SDK 2.17 budget changes remained separately bounded: 128 MiB images/128 million document pixels, 16 million pixels/32 MiB PNG per frame, 256 MiB retained PNG, 128 MiB pending worker input; S25 work was serialized/reserved.

## Evidence and remaining gates

Normal HTTP host verified all 4090 SQL fields/4262 frames, four text/two image edits, six-file native ZIP against an independent serializer. Invalid story newlines/overflow UI atomically failed without altering prior valid ZIP. Family/SDK regression recorded 269 passes; a final 26-test parser delta repeated all 4025 fields and compared four historical host targets without claiming a full-host rerun. Private closeout: `.artifacts/shiinario-libra-tests/final-stage-proof.json` and its host/closure reports; historical hashes remained unchanged.

GARbro references were pinned to b09ee4570ccb1daf6ac56710ee8934dc0b8baeb0 with MIT notices/digests. Game resources/private reports never shipped. Fonts, Polish rendering, running-game layout, saves, and fresh independent legal/protection review remained separate gates.
