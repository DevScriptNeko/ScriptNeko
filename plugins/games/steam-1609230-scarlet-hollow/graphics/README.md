# Scarlet Hollow: exact-source graphics profile

This optional, disabled data-only recipe selects **7,488 native images** from the
supplied Windows Steam edition's `game/archive.rpa`. Install/enable the separate
`vn_renpy_container` **1.4.0** engine. Plugin API 2 and SDK **2.20.0** are required.

The source fingerprint is
`1dd82e3806b3be15cd209ad5ba955ea03a996519b69f8966d379b2a86205531c`
(5,636,446,156 bytes). It identifies the qualified local depot 1609232/build 25889443;
it does not establish support for another build. The Steam app is
[Scarlet Hollow, 1609230](https://store.steampowered.com/app/1609230/).

| Public contract | Exact configuration |
| --- | --- |
| `vn_renpy_container:rpa3` 1.0.1 | `{"variant":"rpa-3.0-single-segment-data-v1"}` |
| `vn_renpy_container:raster` 1.0.0 | `{"format":"png"}` or `{"format":"jpeg"}` |

All selected images passed full native decoding and exact empty/equal-view no-op.
Six native image shapes passed representative changed native rebuild/reparse;
unselected records/order and the complete original RPA body remained exact.
A normal public-host sample covered one actual 200x200 PNG, no-op and edited RPA
export, fresh native reparse, source pin preservation and the shared stream-delta
roundtrip. This is a bounded host proof, not a whole-gallery import or runtime test.
The original source's full SHA/size/mtime/file identity matched before and after.

The PNG at `images/_episode 3/teens/alexis/rosalina room/alexis wh neutral talk.png`
exceeds the existing 64M-pixel atlas limit and is explicitly excluded. Native
dimensions/frame IDs remain fixed. JPEG targets must be exactly representable;
an arbitrary edit can be refused. Keep large-gallery workspace disk requirements
in mind: the archive alone is about 5.64 GB before view/output copies.

**Graphics only.** All 199 archived RPY and 208 RPYC files remain opaque and unselected.
The pinned RenPy 8.0.3 loader ignores archived RPY source, and RPYC8 is unsupported;
this recipe makes no source-only dialogue claim. Loose images, fonts, audio/video,
scenario/runtime behavior and complete localization are outside its scope.
No game process, decompiler, executable deserializer, keys or provider calls are used.

The five inert files contain original metadata/documentation under GPL-3.0-only;
`LICENSE` is the repository GPL text. No game resources or third-party implementation
are distributed. The separate engine retains its own license and notices.
Steam identity is supported by the linked publisher/store page, not depot-name
guessing. A fingerprint and this recipe's license grant no game-resource rights.
