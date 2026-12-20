# OneShot — native English text and images

Steam App ID: **420530**. This profile targets one hash-qualified Windows
installation and requires **English** project source.

| Content | Qualified scope |
| --- | --- |
| Text | 7,141 native entries / 7,668 editable segments |
| Source portrait links | 6,152 segments, including 5,195 with verified speaker names and 957 with exact native portrait identifiers |
| Game images | 1,061 PNG +305 BMP, all original dimensions retained |
| Native context | All 279 data files; common events, messages, choices and wrapped actor/item fields |

Export updates the existing **English** PO slot. Select **English** in the game's
language menu. It does not add a language entry or replace the font. Check target
font glyphs and text fit before sharing a translation.

Portrait identifiers come from native message controls and actual portrait
files. Verified labels include Niko, Alula, Calamus, Cedric, George, Kip,
Lamplighter, Prototype, Rowbot #310 and Rue. Unresolved names retain the exact
portrait identifiers. Inline portrait switches create separate editable text
segments and scenes without a source-backed portrait link have an empty speaker.

Installed Games selects recipe 1.1.0 for this edition. Recipe 1.0.0 remains
available for manual import and for opening existing projects with their original
portrait identifiers.

The loader executable, Ruby library, native data and font mapping are read-only
context. The layered `normal.psd` is preserved as an authoring file: this native
loader has no PSD handler and uses the matching PNG windowskin. Name-filter
metadata, script expressions and other code are not editable dialogue.

All physical inputs are pinned; imports and exports reject changed source data
and invalid controls. No game or Ruby code is run. See the provider's
[Native format facts](../../../engines/vn_oneshot_po/NATIVE_FORMAT_FACTS.md) for primary source
references and the exact test boundary. Gameplay and target typography require
separate review; no original game assets are included with this profile.
