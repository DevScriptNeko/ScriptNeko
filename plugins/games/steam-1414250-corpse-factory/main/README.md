# Corpse Factory — native text, UI and game graphics

Disabled data-only recipe for exact Windows sources associated with Steam app
**1414250**, using Naninovel and Unity **2020.3.22f1**. Store/depot provenance is
unverified. Requires SDK **2.25.0** and `vn_unity_container` **1.26.0** or later.
All ten native inputs must match their SHA-256 fingerprints.

## Reviewed scope

| Native content | Coverage |
| --- | ---: |
| Script objects | 23 |
| Nonblank PrintText fields | 34,075 |
| Choice summary fields | 26 |
| DefaultUI provider labels | 192 |
| uGUI/TMP initial text objects | 329 |
| Editable literal runs, all text kinds combined | 45,809 |
| Literal runs with explicit native AuthorId | 17,648 |
| Distinct native AuthorId values | 40 |
| Positive game Texture2D objects | 731 |
| Native mip views | 763 |

Literal runs are fragments around protected markup and expressions, not a count
of dialogue lines. Initial UI text includes native physical duplicates and
sample text. Three UI objects and five utility scripts contain no literal units.
The 192 token-only print fields remain intact. Two dynamic print fields expose
only prose around their original expressions. Native author IDs are preserved
without invented human-name aliases.

All positive game textures are selected, including one inline image missed by
the older recipe. Eight empty game placeholders and 41 stock Unity textures
remain outside editing. Movies and audio are separate asset classes.

Changed BC1/BC3/BC7 mip chains use exact native RGBA32 pixels. Alpha8 remains a
white-RGB mask; RGB24 remains opaque. Geometry, all unselected mips, native stream
paths, resource prefixes and unrelated object bytes stay unchanged. Modified
pixels append to the original resource stream; native descriptors remain streamed.
No-op output is byte-exact. Markup, expressions, keys, speaker IDs, UI events,
object references and unselected fields cannot be changed through text targets.

## Qualification

The eight-input normal SDK test imported all 544 documents and 731 images,
changed every literal target and every image, exported native files and freshly
verified text, author links and pixels. The final closure adds only two read-only
UI libraries. All ten original files then passed registered profile/native
inspection, identical projected-member hashes and a byte-exact registry no-op.
A fresh normal SDK import of all ten changed outputs checked all 45,809 literal
identities, 17,648 author associations and every one of the 763 mip views.

The final patch ZIP contains only `README.txt` and `ScriptNekoPatcher.exe`.
Unchanged loader, UI, metadata and audio dependencies have no patch payload.
Both newly required UI libraries are rejected if missing or changed. No game,
managed assembly or installer was executed. Windows x64 native-data qualification
is complete; game rendering, fonts, Linux actual-corpus execution and other
editions remain unverified.

Original code and recipe metadata are GPL-3.0-only. No original game scripts,
graphics, executable, font, assembly or key is distributed with this recipe.
