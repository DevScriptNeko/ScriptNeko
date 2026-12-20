# OPUS: Echo of Starsong — native English localization

Disabled data-only recipe for the reviewed local Windows edition associated
with Steam app **1504500**. Requires SDK **2.25.0** and `vn_unity_container`
**1.21.0**. Every selected source must match its recorded SHA-256 fingerprint.
Other builds need separate qualification. Store/depot provenance is unverified.

The reviewed scope contains **3,586 game textures**, **11,763 image views** and
ten English localization tables. It includes **4,660 story rows** with editable
literals, plus mail, world descriptions, items, recipes, stores and interface
text. Authored references associate **4,403 story rows** with **45 native labels**;
anonymous or conflicting graph nodes receive no invented speaker.

Choose **English source**. Export places translations into the native English
columns; select English in the game to use them. Other locale columns remain
unchanged. Tags, Blackboard variables, placeholders and line separators stay
protected. Fictional email identifiers and native lookup keys remain read-only.

Changed BC1/BC3/BC7, ARGB4444 and Crunch images use exact RGBA32 mip chains.
Unchanged images retain native bytes. Alpha8 masks keep white RGB channels;
RGB24 images cannot introduce alpha. Original resource prefixes, unused bytes,
opaque fields, dimensions and mip counts remain intact. Forty stock Unity
resources and nine empty game placeholders remain outside editing.

Text and graphics share the same native source graph. The package writes both
into `sharedassets2.assets` together, retaining other locales, controls, actor
metadata and unrelated objects. One typed orbital-period display string retains
its original BACKSPACE scalar exactly between editable literals. Control-only
fields remain unchanged. No original check is disabled or bypassed.

Qualification covers Windows x64. Runtime rendering, fonts and Linux actual
game-corpus behavior have not been tested by execution. No game or installer is
launched by qualification. Movies and audio are separate asset classes.

The recipe is GPL-3.0-only. No original game scripts, graphics, executables,
fonts, keys or third-party game implementation are included.
