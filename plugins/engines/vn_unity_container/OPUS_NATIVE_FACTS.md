# OPUS native localization contract

Reviewed local Windows edition associated with Steam app **1504500**. Native
Unity **2020.3.35f1**, SerializedFile v22 and Addressables **1.18.19**. Depot
provenance and game execution are not inferred from a matching title.

## Native source closure

The package binds 264 physical files: 209 graphics groups with 256 files, plus
eight unchanged loader/catalog dependencies. Every native input has a complete
source witness. The metadata scope file also pins the reviewed loader files.

All 163 Addressables bundle options have zero CRC, empty hash and local web
requests disabled in the original catalog. The reviewed managed provider calls
the local `LoadFromFile(path, Crc)` route. The catalog and its original options
remain unchanged; the writer never disables a previously enabled check.

The graphics scope has **3,586 positive game textures** and **11,763 mip/tile
views**. Forty stock Unity resources and nine empty game placeholders stay
outside localization editing. Movie/audio files are a separate asset class.

BC1, BC3, BC7, ARGB4444 and both Crunch families use exact decoded RGBA32 mip
chains after edits. No lossy Crunch encoder is involved. Unchanged images retain
their original native bytes. Alpha8 masks and RGB24 images retain their channel
constraints. Source dimensions, mip counts, opaque fields and unused native
storage ranges remain intact.

One plain `locdatabase` CAB contains **155,253 physical objects**. Its separate
private parser validates at most 200,000 complete object records, identities and
nonoverlapping extents. Only its 213 textures become public members. Shared SDK
and generic SerializedFile limits remain unchanged. The complete private record
table and full source hash remain part of the snapshot.

## English text and actor links

Ten explicit localization tables select English display fields. Other locales,
row identifiers, nonselected fields and fictional email addresses remain native.
The tables expose 12,486 editable literal runs, including markup-bearing and
multiline strings. Native tags, Blackboard references, placeholders and line
separators remain immutable between those runs.

The story contains 4,660 rows with editable literals. Authored actor references
from 42 pinned scene assets associate 4,403 of those rows with 45 source labels
(5,453 attributed literal runs). Anonymous or conflicting graph nodes receive no
invented speaker. Nine additional story cells contain only dynamic controls.

A single typed `SheetLocLocalization.Revolution_EN` string retains U+0008 as an
opaque scalar between editable literals. Its sequence is never discarded or
interpreted, and replacements cannot introduce that control. Thirteen other
alpha-bearing cells contain only protected control tokens and stay unchanged.

English columns carry the exported translation. Other language columns are not
overwritten. Font coverage and live game rendering require separate testing.

## Shared physical file

All localization tables and many textures share `sharedassets2.assets`. The
package applies graphics changes into a private native spool, verifies that the
original text objects survived, then appends the changed text objects to that
same file. It protects unselected JSON bytes, other locales, actor metadata and
the exact decoded control template. No-op output retains original bytes.

## Sources and distribution

Field/version facts were independently checked against the installed metadata
and these primary sources. No upstream game implementation or proprietary assets
are copied into this package:

- [AssetStudio texture fields, pinned MIT source](https://github.com/Perfare/AssetStudio/blob/d158e864b556b5970709c2a52e47944d53aa98a2/AssetStudio/Classes/Texture2D.cs).
- [Unity 2020 graphics enum declarations](https://github.com/Unity-Technologies/UnityCsReference/blob/67943b90c3e3f1d87312824fb1bf7c49a79bbb5d/Runtime/Export/Graphics/GraphicsEnums.cs), reference only.
- [Addressables 1.18.19 provider](https://github.com/needle-mirror/com.unity.addressables/blob/22996d6efff3e576ae13893ca517b0f01c2e8672/Runtime/ResourceManager/ResourceProviders/AssetBundleProvider.cs), reference only under the Unity Companion License.
- [NodeCanvas dialogue variables and actor selection](https://nodecanvas.paradoxnotion.com/documentation/?section=dialogue-trees), documentation only.
- The existing native Crunch helper uses pinned public Unity Crunch source and
  its retained ZLIB notice; only bounded unpacking is used by this route.

Qualification covers Windows x64. Linux game-corpus or runtime qualification is
not implied. No game executable, CLR assembly, script interpreter or installer
is loaded or executed by these codecs. The package is independently written
GPL-3.0-only code and metadata; it includes no original game resources or keys.
