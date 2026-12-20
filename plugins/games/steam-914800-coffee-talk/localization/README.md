# Coffee Talk — native English-to-Polish localization

Disabled data-only recipe for the reviewed Windows Steam app **914800** edition.
Requires SDK **2.25.0**, `vn_unity_container` **1.24.0** and the separate
`vn_coffee2_localization` provider. Native inputs must match all recorded SHA-256
fingerprints; another build needs separate qualification.

The complete reviewed scope contains **7,067 dialogue fields**, all associated
with **16 native speaker names**, plus **602 UI fields**. It includes **558 game
textures** with **684 mip views**, and all **12 standalone language-flag PNGs**.
Forty stock Unity resources and seventeen empty game placeholders stay outside
localization editing. Movies/audio are separate asset classes.

Choose **English source and Polish target**. The exporter uses the game's native
Polish CSV columns. All exposed UI translations must be valid and nonblank
before Polish is added to the native language settings. Other locale columns,
CSV row keys and source control tokens remain protected. Unselected flags retain
their original bytes.

Raw texture channels retain their semantics. Changed BC1/BC3 mip chains use exact
RGBA32 pixels. The Unity2018 writer retains uint32 streaming descriptors and
original resource prefixes, appending modified payloads without converting the
native source to inline storage. Geometry, mips, opaque fields, unused ranges
and unrelated objects remain unchanged. No-op output retains original bytes.

The normal registered SDK proof edited every text target and every image,
exported all **35 files**, freshly reimported them and verified text, speakers
and pixels. The generated ZIP contains only `README.txt` and
`ScriptNekoPatcher.exe`; unchanged player/managed dependencies have no payload.
No game or installer was executed. Qualification covers Windows x64; runtime,
font rendering and Linux actual-corpus behavior remain unverified.

GPL-3.0-only original code and recipe metadata. No original game scripts,
graphics, executable, fonts or keys are distributed with this recipe.
