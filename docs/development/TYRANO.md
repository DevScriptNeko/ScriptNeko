# TyranoScript plugin

> **Historical adapter documentation — reviewed 27 October 2026.** The implementation described below belongs to the engine packages retired from active discovery in the 22 October 2026 rewrite. Its plugin IDs, versions, profiles, registrations and test paths describe that earlier implementation; several cited files are absent from the active tree. They do not establish support in the currently installed rewritten plugins. Use the [current plugin standard](NEW_GAME_PLUGIN_STANDARD.md) and each installed plugin manifest for present capabilities. The retained format facts and recorded checks remain historical evidence.

The `tyrano` plugin adds native TyranoScript V5 `.ks` documents, loose-file
sources and PNG/JPEG game assets. It uses the public SDK 2.12 contracts.
It does not load a browser runtime, execute game JavaScript, run Electron,
rewrite scripts into another engine or package loose files into a fake archive.

## Registered interfaces

| Contract | Identifier | Version |
| --- | --- | --- |
| Format adapter | `tyrano:ks` | `1.0.0` |
| Single native file | `tyrano:file` | `1.0.0` |
| Native raster image | `tyrano:image` | `1.0.0` |
| Pinned game profile | `tyrano:amehazu-steam-en` | `1.0.0` |

The archive view is an instance of public `SingleFileArchiveCodec`. Its config
contains exactly `{"member_name":"data/scenario/chapter.ks"}`. It exposes one
member, with key `0`, and rebuilds the original native file. The host retains
source-relative paths and applies its ordinary transactional import/export,
permissions, fingerprints, cancellation and diagnostics. No plugin imports
another plugin's private loose-file implementation.

The image codec subclasses public `RasterImageCodec` and accepts exactly
`{"format":"png"}` or `{"format":"jpeg"}`. Full geometry, alpha, native
metadata and exact no-op behavior follow the shared SDK contract. Large images
use native atlas views/tiles; they are not resized to fit the editor. JPEG
changes that cannot reproduce approved pixels exactly are diagnosed as
`nonrepresentable`; the plugin never silently substitutes PNG or accepts a
different, lossy result as the approved image.

## Explicit text variants

Format config contains exactly two string fields:

```json
{"variant":"amehazu-v5-en","variant_version":"1.0.0"}
```

Two strategies are registered:

- `tyranoscript-v5`: V5 native grammar; literal text from all script branches.
- `amehazu-v5-en`: the same grammar with a verified, static selection of
  `sf.trans == 3` for this edition's English text slot. Other game-state
  conditions remain alternatives; their code is preserved and never evaluated.

The selected variant and version are checked on parse and export, including
no-op exports. Unknown fields, unregistered variants and invalid JSON-shaped
configuration values fail before import/export publication. A new edition must
have explicit fingerprints and a reviewed variant; filenames alone are not a
compatibility guarantee. TyranoScript V6 is not implicitly claimed by this V5
implementation.

Community plugins can register a trusted `TyranoVariant` with another versioned
language selector and extra literal text fields for their own macro vocabulary:

```python
from plugins.tyrano.scenario import TyranoScriptFormat, TyranoVariant

variant = TyranoVariant(
    "community-v5-en", "1.0.0",
    language_value=2,
    language_variable="sf.language",
    text_fields=(("custom_choice", ("caption",)),),
)
adapter = TyranoScriptFormat({variant.variant_id: variant})
```

This is a trusted extension strategy, not arbitrary executable configuration
from an uploaded game. A different wire grammar requires a separately reviewed
adapter strategy and tests. Do not relax parsing or add host branches for one
game. The extension must register its own namespaced format identity when it
coexists with this installed adapter.

## Native text projection

The parser works with strict UTF-8 and preserves a UTF-8 BOM, original physical
line endings, indentation, comments, labels, route targets, filenames, macros
and unknown tags. It visits original spans and writes only changed fields.
An unchanged document is returned byte-for-byte, including noncanonical but
observed V5 syntax such as an unclosed quote in a control expression.

It exposes:

- Plain dialogue/narration, with `#character:face` treated as speaker metadata.
  Character/face identities are retained. They are not guessed gender data.
- Inline `[r]`, formatting and link controls as exact protected tokens.
  Terminal wait/page controls such as `[p]`/`[l]` remain native instructions.
- Explicit literal parameters including `chara_new.jname`, `ruby.text`,
  `ptext.text`, `mtext.text`, `glink.text`, `pushlog.text`, the dialog OK/NG text
  and literal title names. Ruby readings are separate fields, so they can be
  edited without changing the original ruby command or surrounding text.
- Literal data nodes in `[html]` blocks, including HTML entities. Markup,
  attributes, comments, JavaScript, CSS, templates and raw-text elements remain
  unchanged. New text is HTML-escaped and also protects characters recognized
  by the outer KS parser.

`iscript` blocks and text expressions beginning with `&`/`%` are never executed
or translated as source code. The latter produce informational `dynamic_text`
diagnostics. An expression used for a language condition must match the explicit
selector grammar; unsupported language routing is a schema error rather than a
guess. Runtime-derived UI text inside arbitrary JavaScript/DOM callbacks remains
outside this adapter's verified literal text coverage.

### V5 representation restrictions

The supplied V5 `makeTag` grammar removes ASCII spaces inside quoted parameter
values and maps `#` back to `=`. The adapter exposes the actual projected value,
so a native parameter written as `"Club President"` is projected as
`ClubPresident`. Export preserves the original spelling during no-op; an edited
parameter containing spaces, quotes, expression prefixes or native delimiters
fails with an explicit `nonrepresentable` diagnostic. It does not synthesize
JavaScript expressions as a hidden escape mechanism. Ordinary dialogue and HTML
text support spaces and Unicode normally.

An empty plain text unit is represented using the native `[text val=""]`
command, whose `val` field is the V5 text command's native input. Reimport exposes
the same empty logical unit and stable key. An empty HTML data node has no stable
native text identity and is explicitly rejected; attribute fields also retain
their representation restrictions.

Keys are based on physical line and ordered field identity, never byte offsets.
Unicode edits therefore do not change keys. Translation fields cannot insert
physical newlines or control characters. Export reparses the full native result
and verifies every unit's key, requested text, speaker and physical endings. A
change to line routing, trimming, comment state, HTML structure or language
selection cannot be silently accepted.

## Absent in the Rain / amehazu Steam profile

The supplied installation reports game version 1.04, Tyrano runtime 500 and
configuration version 5.00. Profile source names are relative to the selected
game directory, beginning with `resources/app/data/`.

The recipe has **393 SHA-256-pinned sources**:

- All **125 native KS files** are included. Nineteen English files and eight
  shared control/UI files use the English text strategy; 98 other-language or
  unused script variants remain passthrough.
- All **268 native images under `data/`**, comprising 197 PNG and 71 JPEG,
  use the public raster implementation. Other-language graphics remain separate
  native assets with their original paths.

The eight shared KS files are `first`, `config`, `frag`, `init`, `make`,
`novecole`, `trans` and `tyrano`. The shared first script contains the selected
English character display names and literal dialog labels. Selecting English
in the game's language menu continues to select this same edited slot; the
plugin does not rename or reroute the game's language menu.

Runtime graphics outside `data/`, JavaScript-generated strings, CSS, fonts,
video/audio and Electron runtime files are not silently added to the import.
Consequently this recipe does not claim that every runtime UI element is an
editable text field. English system images outside the recipe require an
explicit subsequent profile extension. Game-owned assets, engine implementation
and script text are not redistributed in the plugin or its public tests.

## Limits and integrity

The text adapter bounds native input/output and aggregate extracted text to
64 MiB, units to 100,000, text per unit to one million characters, physical lines
to one million, a line to 8 MiB, and tag/condition nesting to 128. Native character
identities and per-line token lists have separate bounds. UTF-8 spans are
calculated with a monotonic cursor, not repeatedly encoded growing prefixes.
HTML positions use indexed line offsets, and no entity or tag evaluates code.
Snapshots contain immutable tuples and frozen records and support deep copies.

The host's shared loose-source, archive, graphics and output budgets remain in
force. Invalid input produces format/asset diagnostics and cannot publish a
partial native delivery. Edits are made on application-owned copies; game files
are not modified by codecs.

## Validation and provenance

Portable tests live in `tests/test_tyrano_scenario.py`,
`tests/test_tyrano_plugin.py` and `tests/test_tyrano_host.py`. They use generated
KS and image fixtures, including branches, malformed quotes, inline controls,
choices, ruby, speaker identity, mixed endings/BOM, empty text, HTML entities,
opaque scripts, injection failures, preflight and normal host import/edit/
approval/native export. The real installed-game proof is private under
`.artifacts/tyrano-tests/` and is not bundled with source releases.

The initial real-file proof covered all 125 KS exact no-ops, all **1,820** selected
text fields changed and reparsed with stable identities, all 268 image exact
no-ops, and a changed PNG whose decoded pixels matched the requested image.
The largest source image is 36,262,875 pixels and produces 12 bounded views.
An additional full disposable-host proof imported all 393 native sources,
published 16 nonempty editor documents and 282 graphics/views, edited one
Unicode dialogue, approved one PNG and exported all original source paths.
The two requested source files changed; the remaining 391 retained exact
SHA-256 evidence. Empty control scripts remained in the native workspace.
No game code was executed during these checks. They establish native format
integrity, not an interactive walkthrough of every game branch.

The grammar was independently implemented by statically reading the supplied
V5 `kag.parser.js`, `kag.tag.js` and control scripts. No engine implementation
was copied into the plugin. The author's [official Tyrano site](https://tyrano.jp/)
and [upstream repository](https://github.com/ShikemokuMK/tyranoscript) identify
the engine; current upstream is not treated as a replacement specification for
the supplied V5 runtime. Do not infer a reusable code license from an Electron
wrapper's `package.json` license field.
