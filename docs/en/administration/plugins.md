# Plugins, engines and game profiles

[Manual index](../README.md)

**Trying to import a game?** Start in [New project](../getting-started/first-project.md) with the original game folder or your installed library. A recognized bundled edition can set itself up. Use this chapter if the wizard reports a missing dependency or you want to install or share a profile.

**Sharing a finished translation?** [Create a patch for players](../features/export-and-patch.md#create-a-patch-for-players). A profile ZIP carries the recipe for reading the game and contains no translated files.

For manual maintenance, open **Global settings → Plugins** as an administrator. The catalogue separates
utilities, engines/codecs and game profiles, with search, state filters and
pagination. To configure an AI provider, open
**Global settings → Translation → AI providers**.

## Automatic setup for a matching game

Try this before changing any plugin settings.

1. Choose the installed game or select its full original folder. Let the wizard check relative paths and file fingerprints. A large archive can take time to verify.
2. Check the recognized title and edition. With one verified, eligible match, the wizard can enable the required bundled plugins automatically. Wait for the enabling message to finish.
3. Choose the resources to import. Check the result in the editor before translating the full game.

| If the wizard reports… | What to do |
| --- | --- |
| Several matches or duplicate archive names | Choose the exact game and edition, or select a folder containing just one installation. Use separate source selectors where requested. |
| No matching edition | Compare the build and files with [Game compatibility](../getting-started/game-compatibility.md). On local Windows, [try known VN formats](../features/game-detection.md). You can also import [ordinary documents](../features/formats-and-recipes.md). |
| Required plugins cannot be enabled | Check the profile and engine in **Global settings → Plugins**. Look for an explicitly disabled dependency, missing provider or plugin error. Enable only the trusted components you need and select the folder again. |
| A profile can read but cannot rebuild | Check the advertised features of this exact edition before planning a native patch. |

Automatic setup uses the catalog shipped with ScriptNeko. It respects an explicit disable setting. A separately installed package goes through the [manual installation steps](#install-from-a-catalogue-or-zip).

## Find an extension

| Type | Responsibility |
| --- | --- |
| Utility/provider | Integrations, enrichment, model calls and other tools |
| Engine codec | Read, validate and rebuild a specific native format/variant |
| Game profile | Declarative source paths, version pins, edition and resource mappings |

One engine can support many profiles. A profile can declare platform,
distribution (such as Steam/GOG) and an optional VNDB ID.
In **Game profiles**, search by game, edition, engine or store.
Use the engine filter to narrow results. Choose **Configure engine** on
a profile to open the settings of the plugin that supplies it. The state
filter **With errors** helps locate failed plugins.

**Inspect before changing state.** Clicking an extension's enabled or disabled badge can change its state immediately. Use **Configure** to inspect the options first.

### Check a game that stopped matching

1. If your game was not recognized, search **Game profiles** for its title. For example, enter **Natsume Yujincho**. Check that the result matches the Japanese text in the Windows Steam edition (App ID **3344960**). Another build can have the same title.
2. Choose **Configure engine** to inspect the plugin that supplies the profile. For this edition, check **Natsume Yujincho Japanese** and the two required plugins, `vn_unity_container` and `vn_natsume`. Use **Engines and codecs → With errors** to investigate a failed dependency. An explicitly disabled plugin can block automatic setup.
3. Resolve the reported problem and reopen the wizard. Select **Japanese** as the source language. Choose the original game folder containing **Natsume Yujincho_Data**. The profile checks 161 source files, so selecting only the folder with the dialogue tables will miss required files.
4. Confirm the recognized edition and resources. Translate one line, keep its tags intact and [test the result in a separate copy of the game](../features/export-and-patch.md#apply-translation-to-your-game) before translating the full script.

### Find a provider or troubleshoot an extension

- Use **Utilities** to find integrations such as the tunnel plugin. Use **Engines and codecs** for a file reader or writer and **Game profiles** for a particular release. Search and state filters apply to the current category. Clear filters if a known item seems missing.
- For translation, vision or image editing, search under [Translation → AI providers](settings.md#translation-and-providers). A provider can support one kind of request without supporting the others. Configure its model and credentials there.
- Open **Configure** to review the selected extension. Check the identity, current state and any reported warnings before enabling it. Save the settings and refresh open application views. If the extension still fails, collect a [diagnostic report](../operations/diagnostics.md).

## Install from a catalogue or ZIP

1. In **Add plugins**, enter a direct HTTPS URL for a ScriptNeko catalog
   JSON file. Choose **Load catalog**, select a package and choose
   **Download and inspect**. For a local file, choose **Load plugin ZIP**
   instead. The ZIP limit is **64 MiB**.
2. Review the publisher, identity, version, capabilities, host services,
   dependencies and license. A catalog download must match the declared
   size and SHA-256. A matching hash alone cannot establish trust.
3. Choose **Install disabled**. The plugin appears in the list immediately.
   A catalog or preview expires after 15 minutes. Load it again if needed.
   An installed plugin with the same ID cannot be overwritten.
4. Install any required runtime dependencies separately. Choose **Configure**,
   set the options, select **Enabled** and choose **Save plugin**. Refresh
   open pages after activation to load the interface.

The installer expects a ScriptNeko package. A repository home page or an
arbitrary source archive will not work. The ZIP must contain a plugin at its
root or inside one enclosing folder. The limits are 4,096 entries and
256 MiB expanded.

Data-only profile packages use `game_profiles_file` and contain no executable
Python. Install compatible versions of their required engines and codecs
separately. A new parser algorithm requires an engine update.

For a manually installed package, enable the plugin that supplies the profile
and its required providers. An engine can supply profiles directly. A separately
packaged profile has its own plugin to enable. A
graphics-only profile appears as such in its name and README. It can localize
the verified images without importing unsupported scenario data. A combined
dialogue-and-graphics profile uses the wizard's existing resource checkboxes,
so you can import graphics alone without choosing a second profile.

## Check a game edition

1. In [New project](../getting-started/first-project.md), select the installed
   game or the original game folder. Compare the platform, store, build and
   source language with the profile. Choose the variant that matches your files.
2. Check which resources are available. **Dialogues** and **Graphics** can
   come from the same archive. Some scripts supply speaker names, others
   only role IDs. Check the [character links](../features/terminology-and-context.md)
   before assuming that every line has a named speaker.
3. Check [Videos](../features/videos.md) separately. A verified movie can
   have its own subtitle track even when the game profile cannot replace
   the video. Export subtitles separately from the game patch.
4. If a file check fails after an update, mod or earlier translation, keep
   a copy of your edits. Compare against a clean installation of the supported
   edition. Renaming files or changing the project language cannot restore
   the original file contents.

Before translating a whole game, edit a short sample. On a supported game project, [apply your translation and launch the game](../features/export-and-patch.md#apply-translation-to-your-game) on a separate copy. Check line breaks, speaker labels and image dimensions. Use [Create patch](../features/export-and-patch.md#create-a-patch-for-players) to test the installer instead if you intend to distribute one.

## Share one game profile

In the game profiles list, choose **Download profile ZIP** beside the profile
you want to share. The download contains only that recipe, its required codec
references and the original source license notices. It includes no game files,
provider implementation, application settings, credentials or database.

The portable package has its own stable identity. Its README maps the original
profile ID to the shared ID. Exact source hashes, resource rules and codec
configuration remain intact. The recipient reviews and installs it through
**Load plugin ZIP**, then separately installs and enables the required providers
and enables the profile. Sharing a recipe grants no rights to the game's assets.

Disabled data-only profiles can be downloaded without executing plugin code.
For a profile supplied by an executable engine plugin, that owner must already
be enabled. Its executable code is excluded from the shared package.

### When a package will not install

| Message or symptom | Next step |
| --- | --- |
| Empty catalog or invalid URL | Check that the address points directly to a ScriptNeko catalog JSON document over HTTPS. |
| Size or checksum mismatch | Stop and obtain a fresh package from its publisher. Verify which version the catalog lists. |
| Already installed | Find the existing ID in the plugin list. Check its version and settings before considering any replacement. |
| Expired inspection | Reload the catalog or select the ZIP again, inspect it and install while the preview is current. |
| Profile installed but missing from the wizard | Check the owner's enabled state, required codec versions and exact source edition. Refresh the wizard. |

## Trust and maintenance

Python plugins run with the server process's privileges. Browser JavaScript
runs in the application's page context. Review code and publisher provenance
before activation. The state button on a plugin row changes its enabled state
immediately. Use **Configure** when you need to inspect settings first.

Stop active work before removing or replacing code. Activation/settings changes
and code installation have different lifecycles. A disabled provider cannot
start new calls, but an already dispatched external request may still finish.
If a save is unconfirmed, use **Retry save** to check the same operation.
**Load current settings** replaces unsaved drafts across providers and
extensions.

Engine support is edition- and feature-specific. Read the profile/codec README
for its supported resources and limits. Do not assume every dialogue, texture
or encrypted archive in an engine family is supported.
