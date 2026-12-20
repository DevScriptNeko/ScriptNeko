# A Sky Full of Stars — graphics subset

Optional, disabled, GPL-3.0-only data profile. Enable the separate
`vn_advhd_plain` engine version 1.1.0. Plugin API 2 and SDK 2.20 or later are
required. This is a graphics profile: **it does not import dialogue and is not a
complete game-localization profile**.

This exact Windows edition, Steam app 745960 / supplied depot 745961, build
6187244, selects 1,164 image documents in nine archives: 848 ordinary PNG files
and 316 qualified PNAP containers. They yield 9,870 editable views, including
8,998 nonempty PNAP layers. These are the identified PNG/PNA/MOS members in the
examined archive directories; they are not proof that every visual resource or
unexamined data format has been covered. Every archive is pinned by full SHA-256.
Modified or different editions require separate qualification.

The PNAP codec treats layers as premultiplied RGBA8. Edits to translucent pixels
must survive exact conversion back to native values or they are rejected. Empty
layers and native metadata are retained; unqualified variants fail closed. The
game's actual composition and alpha behavior have not been verified by running
it. Other resources, particularly WS2 scripts, remain opaque.

All selected PNAP containers and layers passed decode and byte-identical no-op
encoding. The complete selection passed the normal filesystem host import and
an unchanged export of all nine archives, with each SHA-256 equal to its source.
One PNAP layer in each of the seven archives containing PNAP was modified,
exported and read again; original archive bodies remained intact and all source
file hashes remained unchanged. These samples do not prove every possible image
edit, loader behavior, fonts or game-runtime compatibility.

This package contains descriptors and notices only. It does not include game
resources, scripts, binaries or keys and does not grant permission to distribute
game assets. Title attribution: [A Sky Full of Stars on Steam](https://store.steampowered.com/app/745960/).
