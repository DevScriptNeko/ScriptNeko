# Katawa Shoujo: verified packed PNG/JPEG subset

> Documentation review: 27 October 2026. The manifest and versioned local
> codec/profile definitions describe the installed contract. SDK versions
> named below are package minimums or the historical qualification baseline.
> Earlier local-file counts, timings and test results retain their original
> recorded scope; this review did not rerun games or native asset checks.
> File compatibility does not establish runtime behavior or redistribution rights.

This data-only SDK 2.20 recipe pins `vn_renpy_container:rpa3-py2` and
`vn_renpy_container:raster`, both version 1.0.0. It has no entrypoint, copied
engine implementation or bundled game assets. Distribution is unverified;
the exact Windows source fingerprints identify local build `3068301/22296932`.

The two sources are `game/data.rpa` (1641 images) and `game/lang-pl.rpa`
(5 images), together 1156 PNG and 490 JPEG. Every selected native image passed
full public SDK decoding, byte-exact empty replacement and equal-view
replacement in RAM. Both original archives were SHA-256 hashed before and
after verification and their file metadata remained unchanged. Font members
and nonimage members were not selected for decoding. Opaque archive hashing,
copying and verification do not interpret the other members.

The RenPy 6.16.5.525 loader was checked at primary upstream commit
`4967862763b6e78e4fd76f529fa609a4bc8d7041`: the standard RPA-3.0 header,
public offset/size field representation, zlib index and Python2 protocol2
dictionary are container-format facts. Our codec uses a bounded data-only
parser; it does not execute pickle constructors, import game Python or run
the game. Source references and the archiver's missing historical LICENSE.txt
cross-reference are recorded in `docs/development/game-plugin-rewrite/GRY3_SOURCE_GATES.md`.
Upstream code is not adopted or relicensed by this profile.

Changes retain each native canvas and frame identity. PNG editing follows
the public SDK native reconstruction and metadata rules. JPEG changes require
opaque alpha and exact pixel representability; nonrepresentable targets are
refused. Owned synthetic PNG and JPEG pixel changes passed in RAM. A small
current-host proof imported all five images from the smaller source, exported
an exact archive no-op, changed one PNG pixel, verified every archive member
and restored the output exactly through the host delta format. Temporary
workspace/native outputs were removed after verification. This is a host
pipeline check, not a game runtime certification or a proof that arbitrary
JPEG edits are representable.

RPYC bytecode, dialogue translation, fonts, audio, video, other language
archives, loose engine UI, animation and complete runtime support are excluded.
The profile selects PNG/JPG extensions only inside the two exact fingerprinted
sources; unknown builds fail the source fingerprints. No game installation
was modified and no executable was run. No original pixel or dialogue output
is included in the package. Private reports contain format aggregates,
fingerprints, dimensions and booleans only, under
`.artifacts/game-plugin-rewrite-gry3-20261022/inventory-first/`.

The owned recipe and tests use MIT (LICENSE), separate from rights in game
contents or dependencies. Compatibility fingerprints grant no redistribution
rights. The optional VNDB identifier is omitted because this task did not
verify a primary canonical identity link.
