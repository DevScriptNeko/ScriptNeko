# Hoshizora no Memoria HD — loose HZC graphics subset

Optional, disabled, GPL-3.0-only data profile. Enable the separate
`vn_fvp_plain` 1.0.0 plugin first. Plugin API 2 and SDK 2.20.0 or newer are
required. This profile imports **graphics only**: it contains no dialogue rules
and is not a complete localization profile for the game.

For the supplied Windows files under Steam App ID 715580, all 1,668 selected
loose `graph` and `graph_bs` sources are pinned by SHA-256. They provide 8,473
separate frame views. The filename in the virtual single-file container has a
synthetic `.hzc` suffix so that the gallery retains the complete source name,
including dots. Every source passed full decoding and exact native no-op. The
full named profile passed application-host import and no-op export with all
source hashes equal, plus an edited/reimported example for each of the five
image types, preservation of untouched output hashes and original source hashes.
The last test used host `workspace.py` SHA-256
`0d24e3c500f8c7a331bf299796e7a5441baf245bfe2a31ee06775cb9acbb1f8b`.

Grayscale images accept only opaque grayscale edits, and binary-index images
accept only opaque black or white. Other restrictions are described by the
engine plugin. Images stored in BIN archives, HCB dialogue, other media, actual
rendering and game runtime are not qualified by this profile. These tests do not
establish acceptance of every possible edit or all visual resources. The local
distribution/build has not been independently verified; modified files or other
editions require a separately qualified profile.

This data-only package contains no game images, scripts, executables, fonts or
keys and does not grant permission to distribute game assets. The optional
VNDB identifier `v1474` identifies the title, not the exact local edition.
