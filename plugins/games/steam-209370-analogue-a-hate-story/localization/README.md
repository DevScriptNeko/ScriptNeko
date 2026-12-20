# Analogue: A Hate Story

This optional profile supports the fingerprinted English source set of the
Windows game associated with [Steam App ID 209370](https://store.steampowered.com/app/209370/).
Enable both the profile and the separate `vn_renpy_container` provider v1.36.0.
The profile uses Plugin API 2 and requires ScriptNeko SDK 2.25.1. It is disabled
by default. Source hashes select the exact edition. Its local store and depot
provenance remain unverified.

| Editable content | Scope |
| --- | ---: |
| Direct dialogue and choices | 2,579 fields across 6 RPYC files |
| Message archive titles and pages | 393 fields across 98 messages in 12 RPYC files |
| Direct interface labels | 106 fields across 2 RPYC files |
| Graphics | 412 PNG and JPEG images |

The dialogue fields use 2,273 actor links stored in the source. For 295 editable
message pages, the character field contains the native message author. Message
titles carry no author attribution in the editor. Author, date, ID, page count
and control order are preserved in the exported message.

| Required input | Bytes | SHA-256 |
| --- | ---: | --- |
| `game/data.rpa` | 56,592,058 | `886e131c5412b34e5628de33a4d0e185d4de47fdbfe8a9c9860e760c28535bdd` |
| `game/nd.rpa` | 22,285,202 | `80ee6eda918e8ed771e9309f145b0405e5a45889103f27daea5289b351fe170f` |

Without edits, both exported archives matched the originals byte for byte.
A combined export edited all 3,078 selected text fields and 412 native images.
Fresh native reads verified these changes, Polish sample text in every interface
label, and all 57 untouched archive members. Four fragments assembled by the
game's interface remain byte-identical in the edited files. Versions 1.0.0 and
2.0.0 workspaces retained their pinned recipes and successfully exported both
unchanged and edited data with the upgraded provider. Pending imports pinned
to an earlier version require a fresh selection after updating.

Image geometry is fixed. JPEG edits require exact representability. Three
image-only English message pages, alternate language files, dynamic interface
text, fonts, audio, video and other unqualified resources remain
in the archive unchanged. Runtime behavior and font coverage remain untested.
This is a partial localization profile.

The data-only profile uses GPL-3.0-only. The provider retains its upstream MIT
notice and GPL-licensed contribution terms. The package contains no game assets.

### Optional native JPEG editing

Adds native editing for 29 exact JPEGs. Import an opaque PNG with the original dimensions. Edited JPEGs use high-quality lossy compression and retain the stock canvas, orientation and metadata. Review and accept the native preview before approving each editable JPEG.
