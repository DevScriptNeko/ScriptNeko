# Extending Artemis support

> **Historical adapter documentation — reviewed 27 October 2026.** The implementation described below belongs to the engine packages retired from active discovery in the 22 October 2026 rewrite. Its plugin IDs, versions, profiles, registrations and test paths describe that earlier implementation; several cited files are absent from the active tree. They do not establish support in the currently installed rewritten plugins. Use the [current plugin standard](NEW_GAME_PLUGIN_STANDARD.md) and each installed plugin manifest for present capabilities. The retained format facts and recorded checks remain historical evidence.

`plugins/artemis` owns the engine-specific format behavior. The host knows only
public Format API 1, Archive/Image API 1 and declarative GameProfile recipes.
Do not add filename or game-title conditionals in core services.

Current registrations (version `1.0.0`, plugin API 2 / SDK 2.13):

| Identity | Configuration | Purpose |
| --- | --- | --- |
| `artemis:pfs8` | `variant: pfs8-tanetsumi`, `variant_version: 1.0.0` | Native independent PFS8 container |
| `artemis:ast` | `variant: tanetsumi-ast2`, `variant_version: 1.0.0`, `language: en`, `schema: scenario` | AST2 selected-language literals |
| `artemis:ast` | Same variant/language, `schema: ui-help` | Verified `lang.uihelp` caption/help literals |
| `artemis:image` | `format: png` or `jpeg` | Shared SDK native raster processing |

All config keys are mandatory and unknown keys are rejected. Other AST language
slots (`ja`, `cn`, `tw`) are explicit native-language choices for a newly pinned
recipe, not automatic guesses from the project target locale.

## Adding an edition or variant

First inventory and hash the supplied files without running the game. Establish
whether `.pfs.000` is an independent indexed container; a suffix alone does not
prove multipart semantics. Reuse `PfsVariant` only when encoding, records,
footer table, encryption and overlap rules match. Add an explicit immutable
versioned strategy for a different native layout. Never guess a decryption key
or silently try encodings until bytes appear printable.

AST extraction must follow native runtime usage. Add a versioned `AstVariant`
and a narrowly typed schema for verified new fields; arbitrary `text`, `name`,
`file` or `p1` keys are not automatically dialogue. Literal-only Lua parsing must
stay inert: no Lua execution, `eval`, Python translation or runtime import.
Nonliteral expressions require a separately designed inert strategy and tests,
not a fallback interpreter.

Stable unit keys use native block anchors, language/line/fragment positions and
typed fields. They never depend on byte offsets, translated text or Python
object identity. Explicit character IDs remain stable even when the displayed
name is translated. Gender is `unknown` unless a verified schema supplies it.

Use a new SHA-pinned GameProfile per supplied edition. Keep other languages,
runtime code, media and unknown members explicit passthrough. Describe loose
installation files that are outside the recipe: these profiles are localization
sources, not whole-installation backups.

## Export invariants

- No-op is byte-exact, including comments, padding, footer and native cipher.
- Editing a PFS8 index changes SHA1, so re-key **every** existing payload region.
- The cipher starts at phase zero for each member; chunks retain member-relative
  phase. Exact aliases are allowed; partial overlaps fail closed.
- A changed alias receives its own appended payload. Do not overwrite shared
  data or reorder/discard unreferenced original payload regions.
- Patch only selected AST string spans using safe Lua5.1 literals. Keep route,
  conditions, commands, unknown metadata and other language slots untouched.
- Reparse every changed text and compare unit identities, text and speakers.
  Preserve native placeholder/control sequences and reject script injection.
- Retain source SHA and snapshot identity, validate unknown configs even when
  no translation is present, and enforce size/depth/aggregate text budgets before
  expensive operations.

## Validation

Run targeted portable checks with repository Python and `PYTHONPATH=src;.;tests`:

```text
python -m unittest test_artemis_archive test_artemis_scenario test_artemis_host
```

Generated archive tests use an independent byte-wise XOR fixture and cover native
size-field tables, aliases, re-keying, empty files, short chunks, corruption,
traversal, malformed config and mutated source snapshots. AST tests cover UTF-8,
emoji, Lua escapes/long strings, comments/line endings, empty text, UI projection,
choices, native controls and executable-expression rejection. Installed host
tests use ordinary import/edit/approval/export endpoints and ensure a bad native
export never publishes a delivery.

Real corpus and host proofs belong in `.artifacts/artemis-tests/`, never in the
distributable repository. Use a disposable data directory, SHA-pin read-only game
sources, and check disk before native multi-gigabyte import/export. Record the
distinction between binary/text/pixel round-trip verification and an interactive
game/font/layout walkthrough. The latter has not been performed for this recipe.

The supplied edition passed its complete disposable-host import: both PFS
containers, 6,726 native members, 33 text documents and 2,240 graphic views.
Normal editor Unicode changes and an approved PNG were exported back to native
PFS and read back; the unaffected container and all no-op outputs retained
their source hashes. See the private `host-proof.json` for the recorded scope.
