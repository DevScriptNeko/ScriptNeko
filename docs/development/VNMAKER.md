# Visual Novel Maker native plugin

> **Historical adapter documentation — reviewed 27 October 2026.** The implementation described below belongs to the engine packages retired from active discovery in the 22 October 2026 rewrite. Its plugin IDs, versions, profiles, registrations and test paths describe that earlier implementation; several cited files are absent from the active tree. They do not establish support in the currently installed rewritten plugins. Use the [current plugin standard](NEW_GAME_PLUGIN_STANDARD.md) and each installed plugin manifest for present capabilities. The retained format facts and recorded checks remain historical evidence.

`plugins/vnmaker` exposes versioned GS resource codecs through SDK 2.13 or later.
It does not execute game JavaScript, load a game runtime, run NW.js, resolve a
game path, or import another plugin's implementation. Codecs receive immutable
bytes or host-owned streams. The host owns authorization, intake fingerprints,
workspace recovery, normal editor/graphics publication and atomic export.

## Included edition

`vnmaker:sunflower-pie-steam-en` 1.0.0 targets the supplied Steam PC edition of
**Sunflower Pie**. Every source has its complete SHA-256 fingerprint:

| Native sources | Treatment |
| --- | --- |
| 181 `resources/app/data/*.json.js` | 28 editable documents, other records preserved |
| 216 prepared PNG resources | Native PNG decode, exact unchanged export, lossless edits |
| `ENGINE.js`, `SCRIPTS.js` | Fingerprinted opaque runtime anchors |

The profile contains 399 sources, 662 effective text units, and 216 images.
The original installation supplies other files, such as audio and executables;
those files are not rewritten or bundled by this recipe. Native export restores
the same relative filenames. Apply an export to a separate copy of the matching
game edition and retain all untouched installation files.

The editable language slot remains **English** in the game's language menu.
Changing ScriptNeko's target language does not add a new game language or rewrite
the executable runtime. Fonts, rendering and line layout still require checking
inside a legitimate game installation; codec roundtrip tests do not replace that
visual acceptance step.

## Verified language precedence

The installed `LanguageManager` identifies `07DDA0716161F104` as the default
`en_US` language. For that default language it does **not** load the language
profile's `bundleUid`; the referenced bundle is empty in this edition.

The actual default lookup order is:

1. The `.t` entry from the **first** `custom_strings_bundle` in `SUMMARIES` order.
2. The localizable field's `defaultText.t`, if present and truthy.
3. The localizable field's `defaultText`.

The active custom bundle is `411F0100K70CBA4D74S9182EB6723B90632E`, with 64 UI
strings. Ten other custom bundles and all nondefault language bundles remain
opaque. Editing them as if they were active would produce apparently successful
translations that the game never displays.

The remaining 598 effective fields occur in scenes, common events, character
names and project data. Language-dependent flags and cache IDs are retained.
Speaker context comes from explicit `localizableStrings[id].d.cid` metadata and
the edition's character-name mapping. The adapter does not infer gender.

## Public registrations

| Identity | Contract | Configuration |
| --- | --- | --- |
| `vnmaker:loose` 1.0.0 | Public `SingleFileArchiveCodec` | `{"member_name":"resources/app/data/ID.json.js"}` |
| `vnmaker:json` 1.0.0 | Format API 1 | Explicit preparation variant, document ID and language schema |
| `vnmaker:image` 1.0.0 | Game Asset image API 1 | Explicit preparation variant and `format: "png"` |

Example format configuration:

```json
{
  "variant": "gs-xor10",
  "variant_version": "1.0.0",
  "document_id": "NativeCacheId",
  "schema": "default-language",
  "skip_lcids": [],
  "characters": {"NativeCharacterId": "Character name"}
}
```

`schema: "custom-strings"` is reserved for a verified active default UI bundle.
`skip_lcids` lists identifiers shadowed by that bundle. It prevents exposing a
fallback literal whose edit cannot affect displayed text. An edition recipe
must derive this list from the actual runtime lookup order, rather than guessing
from filenames, bundle names or language-profile flags.

Image configuration:

```json
{"variant":"gs-xor10","variant_version":"1.0.0","format":"png"}
```

## Native preparation and data admission

The supplied edition prepares each resource by repeating the 10-byte XOR key
`42, 11, 22, 79, 43, 37, 14, 11, 24, 30`, starting at offset zero **for each file**.
This reversible resource preparation is not cryptographic protection. The codec
does not guess a key, detect a format through repeated fallbacks, or change the
preparation variant during export. `gs-plain` 1.0.0 is a separate explicit variant.

After preparation, a data resource must be exactly a static assignment:

```javascript
GS.dataCache['NativeCacheId'] = {"uid":"NativeCacheId","items":{}}
```

Whitespace, BOM, original quote choice and an optional final semicolon are
preserved. The wrapper ID, configured ID and JSON `uid` must agree. The payload
uses the public SDK `parse_json_spans` reader with immutable `JsonNode` values,
`json_field`/`json_literal`, native character spans, duplicate-key rejection,
128-level depth and 500,000-node limits including object keys. Input and aggregate
decoded strings are limited to 64 MiB of UTF-8, individual strings to 16 MiB,
and keys to 64 KiB. Numeric tokens retain their exact lexical spelling without
integer/float evaluation. The reader rejects executable expressions,
callbacks, comments inside JSON, nonfinite numbers, invalid UTF-8 and unpaired
surrogates. Parsing never calls `eval`, a JavaScript engine or the game loader.

The adapter edits only explicit `lcId/defaultText` fields or active UI `.t`
entries. It retains JSON whitespace, numeric spelling, escaped opaque strings,
object order, cache IDs, commands, paths, code strings and unknown fields.
One stable `lcid:<ID>` unit can update repeated agreeing occurrences. Conflicting
text/speaker occurrences for the same ID are rejected. Matching authoring
metadata `.t` is updated together with its display literal.

All text preserves inline `{...}` commands and printf placeholders in order.
Unknown controls remain protected. A plain-string default can be emptied; an
object fallback whose empty `.t` would expose the object itself is rejected as
nonrepresentable. Changed output is reparsed and checked against expected keys,
sources and speaker identities before being returned to the host.

## Images

The image adapter removes and restores only resource preparation. Every pixel,
PNG admission check, metadata policy, image budget and atlas operation belongs
to the public `RasterImageCodec`, avoiding a separate PNG implementation.
No-op export retains all native bytes. Changed output remains a prepared PNG
with unchanged geometry, exact RGBA samples and transparent RGB. Paletted/RGB
PNG input may become RGBA PNG, while preserving the native file container.

The supplied corpus contains 185 RGBA, 19 RGB and 12 paletted PNG files, with a
maximum canvas of 3,686,400 pixels. No atlas split is needed for this edition.

## Extending the plugin

1. Inspect a new game's wrapper, actual language selection and resource
   preparation without executing its code. Record source fingerprints.
2. Add a new `GsVariant` with its own identifier/version when preparation differs;
   pass the trusted variant mapping to both format and image adapters from setup.
3. Add explicit language/text schemas for structural differences. Do not turn the
   adapter into a recursive "translate every string" operation.
4. Create a separate versioned profile. Declare active and opaque resources,
   relative filenames, codec versions, character context and language shadowing.
5. Add generated fixtures, malicious-input/limit tests, independent native
   readback, full no-op corpus checks and normal host import/edit/export tests.

The current schemas intentionally do not rewrite arbitrary game JavaScript,
embedded script strings, runtime UI code or a nondefault language fallback chain.
Those require separately verified occurrence schemas and complete tests. Stock
fallback labels embedded in `SCRIPTS.js` are preserved, not silently translated.

## Validation and provenance

Portable tests use generated data and images; no game assets or proprietary game
runtime code are redistributed. Private corpus evidence is stored under
`.artifacts/vnmaker-tests/` and is not a public fixture dependency.

Relevant primary references:

- [Official Visual Novel Maker features](https://www.rpgmakerweb.com/products/visual-novel-maker)
  describe JavaScript/CoffeeScript, resources and multilingual support.
- [Official packaging documentation](https://asset.visualnovelmaker.com/help/Create_Game_Package.htm)
  describes native packaged games and their runtime.
- [Official language bundle documentation](https://asset.visualnovelmaker.com/help/plugin_doc/classes/LanguageBundle.html)
  supplies language-bundle context; the precise installed game's lookup behavior
  was established from its fingerprinted local runtime, not inferred from that
  editor-plugin API.

The implementation is independently written against observed native data. It
does not copy game runtime code or third-party extraction tools. The publisher's
engine/assets and a game's artwork have their own terms; this plugin does not
grant a license to redistribute those materials.
