# CatSystem2 CST and HG3 parser patches

> **Historical adapter documentation — reviewed 27 October 2026.** The implementation described below belongs to the engine packages retired from active discovery in the 22 October 2026 rewrite. Its plugin IDs, versions, profiles, registrations and test paths describe that earlier implementation; several cited files are absent from the active tree. They do not establish support in the currently installed rewritten plugins. Use the [current plugin standard](NEW_GAME_PLUGIN_STANDARD.md) and each installed plugin manifest for present capabilities. The retained format facts and recorded checks remain historical evidence.

CatSystem2 owns INT archives, CST scenarios and HG3 images in one plugin. A
**parser patch** is a trusted, reversible strategy for a particular game's format
variant. It may account for record conventions, native framing or text policy.
It is not a translation package, a binary diff applied to the installed game,
or a script embedded in a recipe.

The existing [Game Asset API](GAME_ASSET_PLUGINS.md) remains the host contract.
SDK 2.10 adds optional codec configuration preflight through
`validate_config(config) -> None`. CatSystem2 uses it to check patch availability,
parameters and base compatibility before decoding. The patch registry and
strategy interface described here belong to the CatSystem2 plugin, not to a new
host capability. Another engine can implement its own variants under the same
public codec contracts.

## Version identities

| Component | Current value | Meaning |
| --- | --- | --- |
| Public SDK | `2.10.0` | Host extension API available to the plugin |
| CatSystem2 plugin | `1.1.0` | Installed engine implementation |
| ISLAND game profile | `catsystem2:island-pc`, `1.1.0` | Tested edition, sources and codec selections |
| Base codecs | `catsystem2:int`, `catsystem2:cst`, `catsystem2:hg3`, each `1.0.0` | Native decoding and reconstruction algorithms |
| ISLAND CST patch | `catsystem2:island-cst`, `1.0.0` | Explicit CST policy requiring base `1.0.0` |

These versions are independent. A patch declares both its own exact `version`
and the exact `base_version` it was tested against. Changing the base implementation
does not automatically make it compatible with a patch. Unknown versions fail;
there is no `latest`, version-range resolution, alias or guessed fallback.

When behavior changes, assign a new patch version and update the affected profile
version. A different game edition should have its own profile and verified source
fingerprints. Never remove a fingerprint to make an unsupported archive import.
The workspace and portable project ZIP preserve the selected profile, codec,
patch reference and configuration. Restoring a project does not install Python
strategies: native export requires the declared implementation to be installed.

## Selection and configuration

An editable rule's existing `CodecRef.config` contains the patch descriptor:

```json
{
  "patch": {
    "id": "catsystem2:island-cst",
    "version": "1.0.0",
    "config": {}
  }
}
```

Exactly `id`, `version` and `config` are required. Additional fields, `null`,
arrays, import paths and multiple patches are rejected. Omitting `patch` selects
the standard parser. A patch ID registered for dialogue cannot be used for images.

Top-level fields outside `patch` are parameters for the base codec. The strategy
validates its own `patch.config`, then returns the **effective base configuration**.
The native adapter validates that result as well. Current CST base parameters
are `encoding`, `unicode_escape` and `word_wrap`. Current HG3 requires an empty
effective base configuration; variant-only parameters belong inside `patch.config`.
Unknown fields must fail rather than silently do nothing.

`PatchRegistry.selection(kind, config)` returns a `Selection` with:

| Attribute | Contract |
| --- | --- |
| `reference` | Public, deeply frozen `CodecRef`, using the patch ID/version/own parameters; `None` for the standard parser |
| `strategy` | Explicitly registered strategy object; `None` for the standard parser |
| `base_config` | Fresh JSON-shaped dictionary of validated effective base parameters on each access |
| `patch_config` | Fresh dictionary of the exact selected patch parameters on each access |

Input dictionaries are never shared with a strategy. Configuration uses the
public bounded JSON contract, including finite numbers, depth and size limits.
Do not retain or mutate configuration between calls.

## Strategy interface

Strategies declare `kind` (`dialogue` or `image`), namespaced `patch_id`, semver
`version` and semver `base_version`. Registration validates all required
callbacks. `validate_config` must return a dictionary without a nested `patch`.
It must complete without reading the source file or modifying global state.

Dialogue strategies provide:

```python
def validate_config(self, base_config, patch_config) -> dict: ...
def parse(self, base, raw, base_config, patch_config) -> Document: ...
def render(self, base, document, translations, base_config, patch_config) -> bytes: ...
```

Image strategies provide:

```python
def validate_config(self, base_config, patch_config) -> dict: ...
def decode(self, base, raw, base_config, patch_config) -> ImageDocument: ...
def encode(self, base, document, replacements, base_config, patch_config) -> bytes: ...
```

`base` is the standard native adapter supplied by CatSystem2. Its methods bypass
patch dispatch, so calling it does not recurse into the strategy. Do not construct
the public `CstFormat()` or `Hg3ImageCodec()` inside callbacks to process the same
selected patch. The strategy receives its inner document again during writing;
if decoding normalizes a variant, retain the native information needed for the
inverse operation in the document's private state.

Return the same format identity: `catsystem2:cst` for `Document`,
`catsystem2:hg3` for `ImageDocument`. Public adapters preserve the original outer
bytes and bind the exact selection and effective configuration to their snapshots.
Do not change unit/frame keys to incorporate a patch ID, filenames or translated
text. Keys identify native records and frames across edits.

All callbacks are synchronous. `invoke_patch` rejects coroutine, generator and
async-generator functions and deferred results returned from ordinary functions.
Keep strategies stateless and reentrant: HG3 decoding can run on multiple workers.
Use immutable state objects when retaining metadata. Code is trusted installed
Python, not a sandbox; JSON recipes never load additional code or run shell commands.

Private document state must support `copy.deepcopy`. The host isolates CST
snapshots before passing them to a plugin, and the HG3 adapter gives an encoder
an independent working copy so accidental mutations cannot rewrite its metadata
baseline. Keep file handles, locks and decoder contexts out of retained state;
store validated values needed to reconstruct them instead.

## The actual ISLAND CST policy

The shipped `IslandCstPatch` demonstrates a policy-only strategy. Native parsing
and writing remain the base adapter's responsibility:

```python
from dataclasses import dataclass
from scriptneko.sdk import GameAssetError

@dataclass(frozen=True)
class IslandCstPatch:
    kind = "dialogue"
    patch_id = "catsystem2:island-cst"
    version = "1.0.0"
    base_version = "1.0.0"

    def validate_config(self, base_config, patch_config):
        if patch_config:
            raise GameAssetError("config", "ISLAND CST patch does not accept parameters")
        effective = dict(base_config)
        if "unicode_escape" in effective and effective["unicode_escape"] != "dollar_decimal":
            raise GameAssetError("config", "ISLAND CST requires dollar_decimal Unicode escapes")
        effective.setdefault("encoding", "cp932")
        effective.setdefault("word_wrap", "preserve")
        effective["unicode_escape"] = "dollar_decimal"
        return effective

    def parse(self, base, raw, base_config, patch_config):
        return base.parse(raw, base_config)

    def render(self, base, document, translations, base_config, patch_config):
        return base.render(document, translations, base_config)
```

This policy permits the base encoder's supported Unicode escape representation;
it does not claim the game has glyphs for every Unicode character. Font and
executable behavior still require an actual game-loading test.

The strategy boundary also supports a different native record layout. The
synthetic `SpeakerVariant` in `tests/test_cst_patches.py` validates its envelope,
maps a speaker record type to the base representation, keeps a native snapshot
and reverses both transformations when writing. It is test evidence, not an
additional supported game.

## HG3 variants and inverse reconstruction

No game-specific HG3 strategy is registered in production. ISLAND uses the
standard HG3 parser. Do not add an identity patch merely because a profile has a
game name; add a strategy only for an observed, tested format difference.

`HeaderVariant` in `tests/test_hg3_patches.py` is a complete **test-only** example:
it accepts a declared alternate version word, normalizes it before calling
`base.decode`, and restores it after `base.encode`. Its configuration and input
header must agree. The same tests verify changed pixels, multiple frames, native
attributes, unknown metadata, padding and exact unchanged output. Do not register
its artificial header values in `DEFAULT_PATCHES` as supported game editions.

For a real HG3 variant, implement both directions based on the documented native
layout. Preserve dimensions, frame IDs/order, offsets, canvas dimensions, alpha,
attributes, unknown tags and untouched native frames. Return editable cropped
PNGs rather than flattening a layered image. A variant's wrapper/header must be
reconstructed as well as its pixels. A parser that only converts to PNG is not a
writable strategy. Reject a change when opaque native data cannot be preserved.

## Registering a strategy

Add a trusted Python class to the CatSystem2 implementation. Import it explicitly
and include its instance in the tuple constructing `DEFAULT_PATCHES` in
`plugins/catsystem2/patches.py`. That registry is immutable after construction.
For additional modules, use relative imports within the plugin. Preserve the
existing Island registration when adding another strategy.

The shipped registry is:

```python
DEFAULT_PATCHES = PatchRegistry((IslandCstPatch(),))
```

There is no filesystem scan for arbitrary patch scripts and no registration via
an uploaded profile. Patch IDs are internal CatSystem2 selections; they are not
separate host codec IDs and do not require a new plugin capability. Declare new
game profiles in `plugin.json` as usual. Restart after installing code changes.

Tests can inject a separate registry without modifying the production registry:

```python
from plugins.catsystem2.cst import CstFormat
from plugins.catsystem2.hg3 import Hg3ImageCodec
from plugins.catsystem2.patches import PatchRegistry

dialogue_adapter = CstFormat(patches=PatchRegistry((speaker_variant,)))
image_adapter = Hg3ImageCodec(patches=PatchRegistry((header_variant,)))
```

Here `speaker_variant` and `header_variant` are strategy instances constructed by
the test. Never monkey-patch parser functions or share a mutable global registry
between tests. Plugin authors use public `scriptneko.sdk` document/error/value
types; adapters, runtime, database and private host modules are not extension APIs.

## Complete ISLAND profile

This is the supported supplied archive set, not a generic claim about every
release named ISLAND. The main key is a game-format parameter, not an API secret.
Unmatched members remain unchanged through normal archive passthrough.

```json
{
  "profile_id": "catsystem2:island-pc",
  "version": "1.1.0",
  "name": "ISLAND",
  "engine": "CatSystem2",
  "edition": "PC — supplied ISLAND archive set",
  "description": "Native encrypted scene.int and image.int. Archive fingerprints identify the tested edition; animation and unknown image archive members remain unchanged.",
  "sources": [
    {
      "name": "scene.int",
      "sha256": "872025a3a0b79b6242193f9561048b3515366f6154505485310e14f035c1a887",
      "archive": {
        "codec_id": "catsystem2:int",
        "version": "1.0.0",
        "config": {"main_key": 3751086371}
      },
      "rules": [{
        "pattern": "*.cst",
        "kind": "dialogue",
        "codec": {
          "codec_id": "catsystem2:cst",
          "version": "1.0.0",
          "config": {
            "patch": {"id": "catsystem2:island-cst", "version": "1.0.0", "config": {}}
          }
        }
      }]
    },
    {
      "name": "image.int",
      "sha256": "47674ed370fd1a5e9e908c83e07b31696aa958a37c3390966910c14aa3e29597",
      "archive": {
        "codec_id": "catsystem2:int",
        "version": "1.0.0",
        "config": {"main_key": 3751086371}
      },
      "rules": [{
        "pattern": "*.hg3",
        "kind": "image",
        "codec": {"codec_id": "catsystem2:hg3", "version": "1.0.0", "config": {}}
      }]
    }
  ]
}
```

## Required verification before declaring a game supported

1. **Configuration preflight:** reject unknown ID/version, wrong kind, wrong
   `base_version`, omitted/extra descriptor fields and invalid own/base parameters
   before reading bytes. Verify resumed and no-op exports cannot bypass this.
2. **Exact no-op:** parse/decode and write with no changes must return the original
   bytes. Test unchanged translations and pixel-identical PNG replacements too.
3. **Inverse edits:** change one message/choice or one pixel, then decode through
   the same selected strategy. Translated text/pixels must survive exactly.
4. **Native structure:** retain record keys, speaker/gender context, commands,
   tables and gaps; for images retain frame IDs/order, geometry, metadata, padding
   and unmodified frames. Unsupported opaque data must fail explicitly on edit.
5. **Snapshot binding:** reject removing/changing the patch, its version or own
   parameters, changing effective base config, or mutating native snapshots.
6. **Bounds and isolation:** exercise malformed/truncated inputs, decompression
   limits, oversized configuration, async callbacks and simultaneous calls. A
   strategy must not contaminate another file's configuration or state.
7. **Host lifecycle:** exercise archive import, normal dialog/image editing,
   native export, project ZIP export/import and another native export. Check
   original source hashes and compare untouched archive members.
8. **Game loading:** load modified archives in the actual executable and verify
   glyphs, choices, animation and rendering. File-level conformance cannot replace
   this check. Do not distribute copyrighted fixture data with the plugin.

Run the focused generated-fixture tests from the repository root on Windows:

```powershell
.venv\Scripts\python.exe -m unittest discover -s tests -p "test_*patches.py"
.venv\Scripts\python.exe -m unittest discover -s tests -p "test_native_cst.py"
.venv\Scripts\python.exe -m unittest discover -s tests -p "test_native_hg3.py"
```

The native suites also use optional local ISLAND fixtures when present. Add
fixtures for every observed variant and document precisely which edition they
cover. Keep synthetic examples separate from real-game support claims.
