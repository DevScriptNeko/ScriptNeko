# Entis NOA, XScript and lossless ERI stills

GPL-3.0-only. This provider handles qualified local Entis archives, the witnessed
Study § Steady XScript message attributes and standalone lossless ERI images.
It contains no native game code, assets, credentials or downloaded executables.

The flat NOA codec validates the directory, literal entry sizes, filedata
headers and non-overlapping native extents. It accepts raw filedata and the
ordinary ERISACode compression flag. The independent bounded Nemesis decoder
uses the archive's declared expanded size. Edited members append as raw
filedata, a representation already used by the game. The provider updates their
directory length, storage mode, and offset and retains the entire previous
native body. Unchanged compression streams and metadata stay byte-identical.
Password-bound and other storage flags are refused.

The nested NOA codec projects one level of plain archive members as relative paths. Flat siblings remain available. It rebuilds edited child archives before writing the parent and keeps untouched payloads and metadata. The Study § Steady recipe pins the three qualified carriers and excludes unqualified ERI shapes.

Dedicated ERI variants expose four independent character frame pairs, the large title image as four tiles, and the 30-frame interface indicators. Indicator edits preserve section types and sequence timing. If an edited frame has a differential successor, that successor is recoded to retain its original decoded pixels. Format facts use the ERI specification and ERISA-Library 1.07e reference decoder at the Entis download page. No upstream source or binaries are included.

The separate flat-system animation configuration accepts the pinned system sequences and preserves their native timing, including nonsequential playback tables.

The XScript adapter edits one explicit locale field per message or choice.
The matching native display name supplies speaker context. It retains original
line endings, message indices, branch labels, other locale attributes and
native inline controls. The game uses extended attributes such as `@l`, so
the adapter matches only qualified native tags and leaves the rest opaque.

The ERI provider exposes qualified standalone gamma and adaptive Huffman
lossless frames. It preserves geometry, orientation, channel mode, alpha and
unrelated sections. Changed Huffman images use the native lossless gamma
representation. Frame and container sizes and the documented ImageInf coding
fields are updated. Fresh reads verify replacement pixels. References,
multi-frame/delta images and other entropy or channel variants remain opaque.

Primary facts were verified against the [Entis developer package and format
notes](https://www.entis.jp/eridev/download/index.html), the [Entis library
license page](https://www.entis.jp/eridev/license.html), and the [GARbro Entis
readers](https://github.com/morkt/GARbro/tree/b09ee4570ccb1daf6ac56710ee8934dc0b8baeb0/ArcFormats/Entis)
(MIT). Entis offers its own library under several terms including a GNU GPL
option. No library or upstream implementation is incorporated, and no original
game executable or vendor tool was run. Rights to distribute game resources
and translations are separate.
