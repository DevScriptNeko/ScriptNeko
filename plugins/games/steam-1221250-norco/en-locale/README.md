# NORCO English game slot

This optional exact-source profile covers the Windows Unity 2020.3.49f1 files associated with [Steam app 1221250](https://store.steampowered.com/app/1221250). Select English as the project source. Export replaces the existing English slot in the game.

The profile reads the game's English Yarn CSV tables for the scene and party dialogue. Identical copies within each physical scene are updated together. The editor shows the original speaker from the prefix the game itself uses. The export preserves that prefix, native event and formatting tokens, CSV metadata, and non-English tables. Conflicting or unsupported entries stay intact.

Graphics are exposed from positive-size Texture2D objects. Image edits retain native dimensions, layout, mips, and encoding. BC replacements must be exactly representable by the corresponding codec. Empty texture placeholders stay intact.

The plugin contains independent code and source fingerprints. It needs a matching local copy. Full offline import covers 7,088 editable line IDs with 4,754 native speaker links from 275 English tables, and 2,012 textures in 2,101 views. All 262 physical files passed byte-identical native no-op. A combined export changed one line in each of the 109 dialogue documents and four texture families (BC7, BC1, BC3 and raw), then re-read each changed native result. The 54 conflicting or unsupported IDs remain read-only. No editable line ID crosses physical sources in this exact snapshot. In-game startup, font coverage, and additional localization systems are outside the verification scope.

Format references

- [Yarn Spinner lines and character names](https://docs.yarnspinner.dev/write-yarn-scripts/scripting-fundamentals/lines-nodes-and-options)
- [Yarn Spinner localization and line IDs](https://docs.yarnspinner.dev/2.0/using-yarnspinner-with-unity/assets-and-localization)
- [RFC 4180 CSV](https://www.rfc-editor.org/rfc/rfc4180)

## Optional 1.2 profile

Six additional fields preserve native currency placeholders, a trailing colon and per-copy padding. Existing 1.1 remains separately selectable.

## Optional 1.3 profile

Includes 44 exact en-US dialogue slots while keeping the base-language fallbacks unchanged. The 1.1 and 1.2 recipes remain separately selectable.

## Optional 1.4 profile

Adds one en-US line with an immutable colon and space separator. The base fallback is preserved.

## Optional 1.5 profile

Adds two room-scoped translations for one reused native ID. The option and the spoken line keep their own localization and fallback bindings. The inventory Orb sentinel remains protected.

The optional English 1.6.2 profile adds the ResourceManager labels to the existing
English story and graphics workflow. Select **English story, graphics and
ResourceManager labels (stock-only)** explicitly. Automatic detection still
selects 1.5.0 and the resources-only 1.6.1 option is still available.

The Windows 1.12 patcher requires the exact supported local installation. It
builds changed files from the player's own originals and verifies the originals
before writing. The corresponding source is embedded in the installer and can
be extracted with `--extract-source OUTPUT.zip`.

The additional midblock method covers files whose original size is at least
65,536 bytes, whose edited size is greater than the original, and whose edited
size is below 131,072 bytes. Other sizes use an existing stock-relative method
when available. Patch creation refuses edits that do not fit a supported method.
The compiled installer was tested on five changed carriers. Other edits still
need individual validation. This option adds no movie or font editing.
