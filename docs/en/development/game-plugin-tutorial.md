# Build an engine plugin and a game profile

[Manual index](../README.md) · [Plugin SDK](plugin-sdk.md) · [Game-plugin contracts](game-plugins.md)

This tutorial creates two installable packages for the invented `SNDEMO1` text
format. It uses generated text, not files from a commercial game. You will
register a reusable codec, pin an edition profile, change one message, rebuild
its native bytes and create local plugin ZIPs.

## Choose the package you need

| Your task | Implement |
| --- | --- |
| A supported codec already reads and writes your exact format variant | A `profile_*` data package with pinned codec references and source fingerprints |
| The archive, script or image representation needs a new reader/writer | A `vn_*` engine plugin, then a separate edition profile |
| A native container spans multiple files or needs explicit language context | A package codec with explicit `NativePackageContext` and a profile listing every physical file |

An engine handles format structure. A profile identifies an edition and maps its
resources to those codecs. Different games can share an engine; editions can
need different parser configuration and fingerprints.

Both packages use plugin **API 2**. The current host SDK is **2.27.0**.
Format adapters and single-archive/image codecs use **API 1** inside that plugin;
native package codecs use **API 2**. These are separate contracts.

| Capability | Minimum SDK |
| --- | --- |
| Archive/image codecs and game profiles | 2.9.0 |
| Pure codec configuration preflight with `validate_config` | 2.10.0 |
| Package codecs with explicit native language context | 2.16.0 |
| Data-only `game_profiles_file` packages | 2.20.0 |
| Profiles with more than 4096 physical source files | 2.21.0 |
| Archive batch protocol imports | 2.23.0 |
| Profile-level `source_locales` | 2.24.0 |
| A package codec using just one physical file | 2.26.0 |
| Public [native codec helpers](sdk-reference.md#native-codec-helpers), including invocation cancellation checks | 2.27.0 |

The supplied pair declares `min_sdk: "2.20.0"`. Profiles remain bounded by 8192
physical files, 16 MiB of canonical metadata and 16 GiB of source bytes; individual
codec, image and member limits still apply.

## Prepare a separate source workspace

Use two installations. **A** is the development checkout where you build and test. **B** is an independent, clean installation with its own data directory. Stay in A until the [host test](#verify-the-host-workflow).

Extract `system/app/ScriptNeko-source.zip` into a new development directory.
Use that complete source tree, not the runnable `system/app/` projection.
Use **64-bit Python 3.14.8 or later within 3.14** (`>=3.14.8,<3.15`) and
[uv](https://docs.astral.sh/uv/getting-started/installation/). From the extracted
source root, create the locked environment with development tools and the
`game-assets` extra.

PowerShell:

```powershell
uv sync --locked --group dev --extra game-assets
.\.venv\Scripts\Activate.ps1
```

Linux:

```sh
uv sync --locked --group dev --extra game-assets
source .venv/bin/activate
```

The commands below use that environment's `python`, from the source root.
Keep its test data separate from a normal installation.

The source tree supplies these starters:

```text
examples/game_plugins/
  vn_synthetic_engine/
    plugin.json
    plugin.py
    LICENSE
  profile_synthetic_game/
    plugin.json
    profiles.json
    LICENSE
```

The host does not discover `examples/` as installed plugins. Check the original
starters before copying:

```sh
python tools/check_plugins.py --root examples/game_plugins --load
python -m unittest discover -s tests -p test_new_plugin_starter.py -v
```

The first command runs trusted setup and cleanup in temporary plugin storage.
The test uses generated text and PNGs. It covers no-op export, Unicode and empty
edits, malformed input, forged snapshots and rejection without the pinned engine.

Save the following as `prepare_game_demo.py` in the separate source root, then
run `python prepare_game_demo.py`. It refuses existing demo package/input paths.
The added package README files are required by the ZIP builder.

```python
from hashlib import sha256
import json
from pathlib import Path
import shutil

root = Path.cwd()
ids = ("vn_synthetic_engine", "profile_synthetic_game")
targets = [root / "plugins" / identity for identity in ids]
input_dir = root / "tutorial-input"
if any(path.exists() for path in [*targets, input_dir]):
    raise SystemExit("Choose a fresh source workspace for this demo")

for identity, target in zip(ids, targets):
    shutil.copytree(root / "examples/game_plugins" / identity, target)
    (target / "README.md").write_text(
        "# Synthetic SDK tutorial\n\n"
        "Invented SNDEMO1 fixture only; no real-game support. "
        "Requires the matching vn_synthetic_engine/profile_synthetic_game pair. "
        "Preserve the included MIT license.\n",
        encoding="utf-8",
    )

raw = b"SNDEMO1\nOwned synthetic message\n"
source = input_dir / "data/message.sndemo"
source.parent.mkdir(parents=True)
source.write_bytes(raw)

profile_dir = root / "plugins/profile_synthetic_game"
profiles_path = profile_dir / "profiles.json"
bundle = json.loads(profiles_path.read_text(encoding="utf-8"))
profile = bundle["profiles"][0]
profile["sources"][0]["sha256"] = sha256(raw).hexdigest()
profiles_path.write_text(
    json.dumps(bundle, indent=2) + "\n", encoding="utf-8"
)

# Search labels are descriptive catalog metadata, not recipe/fingerprint fields.
header = {key: profile[key] for key in (
    "profile_id", "version", "name", "engine", "edition"
)}
header.update(platform="windows", distribution="standalone")
(profile_dir / "profile-catalog.json").write_text(
    json.dumps({"schema_version": 1, "profiles": [header]}, indent=2) + "\n",
    encoding="utf-8",
)
manifest_path = profile_dir / "plugin.json"
manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
manifest["game_profile_catalog"] = "profile-catalog.json"
manifest_path.write_text(
    json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
)
print("Created two tutorial packages and tutorial-input/data/message.sndemo")
```

The resulting package directories are:

```text
plugins/
  vn_synthetic_engine/
    plugin.json
    plugin.py
    README.md
    LICENSE
  profile_synthetic_game/
    plugin.json
    profiles.json
    profile-catalog.json
    README.md
    LICENSE
tutorial-input/data/message.sndemo
```

## Register the engine through public contracts

Read the executable [starter implementation](../../../examples/game_plugins/vn_synthetic_engine/plugin.py)
and its [manifest](../../../examples/game_plugins/vn_synthetic_engine/plugin.json).
Its `setup(context)` registers:

```python
def setup(context):
    context.register_format(DemoText())
    context.register_archive_codec(
        SingleFileArchiveCodec("vn_synthetic_engine:loose", version="1.0.0")
    )
    context.register_image_codec(
        RasterImageCodec("vn_synthetic_engine:raster", version="1.0.0")
    )
```

Import public types from `scriptneko.sdk`. The manifest's capability lists and
namespaced identities must exactly match registration:

| Manifest declaration | Registration |
| --- | --- |
| `formats: ["vn_synthetic_engine:text"]` | `register_format(DemoText())` |
| `archive_codecs: ["vn_synthetic_engine:loose"]` | `register_archive_codec(...)` |
| `image_codecs: ["vn_synthetic_engine:raster"]` | `register_image_codec(...)` |

`DemoText.parse(raw, config)` accepts exactly the configured
`{"variant": "owned-envelope-v1"}`, the `SNDEMO1\n` prefix and strict UTF-8.
The entire envelope must fit within 16 MiB. It
returns a public `Document` containing one stable `Unit("message", ...)`.
`render(document, translations, config)` validates the original snapshot, rejects
unknown unit keys and writes the same envelope with the selected text.
An empty translation map must return the original bytes exactly.

Every returned `Unit` becomes an editable project entry and can be selected by
translation jobs. Expose only literals your renderer can safely change. Keep
shared, opaque or code-dependent text in the original raw document; diagnostics
or separate inspection metadata can explain why it is preserved. An
informational diagnostic does not lock an imported unit. If a format needs a
broader read-only view, offer a separate inspection adapter rather than mixing
those records into the editable import projection.

`SingleFileArchiveCodec` presents a loose file as one archive member. A real
archive codec implements synchronous `inspect`, `read_member` and `rebuild`
methods over host-owned streams. Preserve member identities, untouched records,
metadata and proven offsets. Declare `can_write=False` when a safe writer is
unavailable. A filename extension alone cannot select a parser variant.

For a multi-file container, use the public `PackageCodec` contract, register it
with `register_package_codec`, declare `package_codecs` in the manifest and use
`min_sdk` of at least `2.16.0`. Its callbacks require keyword-only `context`;
the host supplies canonical source/target language tags through
`NativePackageContext`. The profile uses a `package` reference and a `files`
list containing every required physical input. A partial group is rejected.
A one-file package can also use this context. Declare `min_sdk: "2.26.0"`
for that profile and its codec provider.

## Pin a data-only edition profile

The [profile manifest](../../../examples/game_plugins/profile_synthetic_game/plugin.json)
declares only `capabilities: ["game_profiles"]`, its profile IDs and
`game_profiles_file: "profiles.json"`. It has no `plugin.py`, entrypoint, services,
Python dependencies, settings or state. The [canonical profile data](../../../examples/game_plugins/profile_synthetic_game/profiles.json)
connects:

```text
data/message.sndemo
  archive: vn_synthetic_engine:loose @ 1.0.0
    config: {"member_name": "message.sndemo"}
  member rule: message.sndemo, kind dialogue
    codec: vn_synthetic_engine:text @ 1.0.0
    config: {"variant": "owned-envelope-v1"}
```

The preparation script adds the actual generated file's lowercase SHA-256 to
`sources[0].sha256`. For an independently verified game edition, record its exact
source filenames and fingerprints; a multi-file source pins each `files[]`
entry. Keep original game bytes outside the distributable package. Codec
references pin codec versions, not the engine package's display name.

Use explicit configurations for known differences in commands, encoding,
offsets or textures. Reject a profile when its engine is missing, disabled or
incompatible. A profile does not automatically download the engine.

`vndb_id` is optional canonical profile metadata, formatted like `v123` with no
leading zeros. Omit it for an invented or unconfirmed title. It enables metadata
suggestions and is not edition evidence.

Platform and store labels belong in the optional `game_profile_catalog`
descriptor, not in `profiles.json`'s canonical `GameProfile`. The tutorial adds
`platform: "windows"` and `distribution: "standalone"` there. The
[catalog schema](../../../schemas/game-profile-catalog.schema.json) also accepts
labels such as `linux`, `steam`, `gog` and `epic`. Its identity, version, name,
engine, edition and optional VNDB ID must agree with the canonical profile.
Descriptive labels cannot replace fingerprints or change import/export rules.

## Run an offline one-edit round trip

Save this as `tutorial_roundtrip.py` beside the preparation script:

```python
from hashlib import sha256
import importlib.util
import json
from pathlib import Path

from scriptneko.sdk import PluginContext, profile_from_dict
from scriptneko.sdk.testing import exercise

root = Path.cwd()
spec = importlib.util.spec_from_file_location(
    "tutorial_engine", root / "plugins/vn_synthetic_engine/plugin.py"
)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)  # Trusted tutorial code only.
context = PluginContext("vn_synthetic_engine")
module.setup(context)

bundle = json.loads(
    (root / "plugins/profile_synthetic_game/profiles.json").read_text(
        encoding="utf-8"
    )
)
profile = profile_from_dict(bundle["profiles"][0])
source = profile.sources[0]
raw = (root / "tutorial-input" / source.name).read_bytes()
assert sha256(raw).hexdigest() == source.sha256

config = {"variant": "owned-envelope-v1"}
changed = exercise(
    context,
    formats=[(
        "vn_synthetic_engine:text", raw, config,
        {"message": "Translated synthetic message\n"},
    )],
)[0]
rebuilt = exercise(
    context,
    archives=[(
        "vn_synthetic_engine:loose", raw, {"member_name": "message.sndemo"},
        {"0": changed},
    )],
)[0]
assert rebuilt == b"SNDEMO1\nTranslated synthetic message\n"
output = root / "tutorial-output/data/message.sndemo"
output.parent.mkdir(parents=True, exist_ok=True)
with output.open("xb") as stream:
    stream.write(rebuilt)
print("PASS: original fingerprint, no-op checks, one edit and native rebuild")
```

Run:

```sh
python tutorial_roundtrip.py
python tools/check_plugins.py --root plugins --load
python -m unittest discover -s tests -p test_game_plugin_packaging.py -v
```

The harness checks byte-identical no-op output and preservation of unselected
units/members before verifying the edit. It blocks Python socket connections
during `exercise`; it is not a sandbox for untrusted code. No provider is called
without an explicit provider request. Keep harness native fixtures within
64 MiB; test large inputs separately with bounded streaming.

For your own codec, add synthetic malformed/truncated input, length limits,
unsupported variants, cancellation, corrupt references, shorter/longer/Unicode
edits and an independent reader's validation. The small starter tests do not
establish real-game compatibility.

The example uses a flat workspace so you can test it in isolation. For
bundled profiles, follow the [game folder convention](game-plugins.md#organize-bundled-profiles-by-game).
The same packaging command works in either layout.

## Build installable ZIPs

The game-plugin packaging helper reads `plugins/` in its own complete source
checkout. Its CLI has no alternate plugin-root option. Run it in the separate
workspace where you copied and reviewed the two packages; an `examples/` check
does not install or package them.

```sh
python tools/package_game_plugins.py --destination tutorial-plugin-zips \
  --plugin vn_synthetic_engine --plugin profile_synthetic_game
```

On PowerShell, put that command on one line. The destination must be a new
directory outside `plugins/`, with an existing parent. The output contains
`vn_synthetic_engine-1.0.0.zip`, `profile_synthetic_game-1.0.0.zip` and
`game-plugin-packages.json`. Each ZIP has its package ID as the top directory.
The receipt records file hashes, package identities and host ZIP inspection.
Nothing is uploaded or published, and packaging does not execute plugin code.

The helper accepts `vn_*` and `resource_*` codecs and `profile_*` data packages. Use
explicit `--plugin` arguments to package only your intended packages. Every
package needs nonempty root `plugin.json`, `README.md` and `LICENSE`. Accepted
sources for new packages are UTF-8 `.py`/`.md`, manifest-selected JSON,
`LICENSE`, optional `REFERENCE-MIT.txt` and `requirements.txt`. Data-only
profiles cannot contain Python or requirements. The [builder](../../../tools/package_game_plugins.py)
lists additional resources approved for specific bundled codecs.
Do not copy test fixtures, game assets, binaries, hidden/private files or
reference trees into these packages. Keep synthetic tests elsewhere in the
source workspace. New packages allow 256 files, depth 8, 16 MiB per file
and 32 MiB each for expanded data and the final ZIP. The bundled
`vn_unity_container` has a specific 376-file allowance. A batch accepts
up to 64 packages and 128 MiB of ZIPs. Symlinks, reparse points and hard links are
rejected.

Preserve the starter's MIT notice when retaining its code. Before distributing
your own package, assign your own identities, maintain codec/profile version
pins, document support limits and record code/format provenance and licensing.
Update every corresponding namespaced reference when renaming a package.

## Verify the host workflow

**Switch from A to B now.** Copy `vn_synthetic_engine-1.0.0.zip`, `profile_synthetic_game-1.0.0.zip` and a fresh copy of the whole `tutorial-input/` directory. Keep the original in A for comparison. The first two files install plugins. Only the directory goes into the project wizard.

1. Use a second, clean checkout or installation **without** the two tutorial
   folders under its application `plugins/`. A fresh data directory alone
   still loads those folders from the first checkout, so the installer would
   reject duplicate IDs. Use a fresh test data directory as well. As an
   administrator, install both ZIPs under **Global settings → Plugins → Add
   plugins → Load plugin ZIP**. In **Engines and codecs**, enable the engine
   first and the profile second.
2. Choose **New project → Manually**. In the file step select **Game folder or files**. If the installed profile is not selected automatically, expand **Expert mode**, enable **Use a game profile** and select **Invented SDK game — demo only**. Use the root `tutorial-input/` so that `data/message.sndemo` has the expected relative path. Select dialogue import and confirm the synthetic profile. Finish creating the test project.
3. Open **Editor** and find `Owned synthetic message`. Set its translation to `Translated synthetic message`, preserving the final line break. Wait for **Saved!** and choose [Download files → Game files (original format)](../features/export-and-patch.md#download-files). Compare the rebuilt `data/message.sndemo` against A. The first line must remain `SNDEMO1`. The second line must contain the translation and end with the same LF byte.
4. Use the normal [game application and patch workflow](../features/export-and-patch.md)
   against a disposable copy of the generated game folder. The host owns
   original-file checks, binary deltas, installer branding, backups and restore.
   A codec does not create another installer or write the installed game.
5. Check unchanged and changed output independently. For a real supported
   edition, also test the legally obtained game itself for text, fonts,
   branching, images and restoration. A successful synthetic round trip does
   not prove those behaviors.

### Diagnose the first round trip

| Symptom | Check |
| --- | --- |
| The ZIP is rejected as a duplicate | The test host must lack that ID in both its application plugins and its data-directory plugins. |
| A profile appears in the list but cannot import | Check that both components are enabled and the profile pins the engine's exact codec IDs and versions. |
| The wizard reports the wrong files | Select the directory containing `data/`. Confirm that the generated bytes still have the original line endings and match the profile hash. |
| No automatic activation occurs for the private ZIP | Use **Expert mode**. Automatic activation depends on the [bundled discovery index](game-plugins.md#make-a-bundled-edition-discoverable). |
| The edited file differs in unrelated bytes | Compare the unchanged round trip first, then isolate the single target edit before trying a patch. |

Unknown or protected layers must be rejected with a clear diagnostic. Keep
format facts and independently written implementation separate from borrowed
code; preserve applicable notices. Do not distribute original assets, private
samples, credentials or unlawfully obtained keys. These authoring checks are
separate from the package's [licensing obligations](../reference/licenses.md).
