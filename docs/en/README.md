# ScriptNeko documentation

Translate a game from your library or capture dialogue as you play. Edit with friends and share a patch with players.

[Download](https://github.com/DevScriptNeko/ScriptNeko) [Get started](getting-started/installation.md) [Game compatibility](getting-started/game-compatibility.md) [Join Discord](https://discord.gg/YjjMU93gKR) [Watch video](https://www.youtube.com/watch?v=ycCpbX0tPII)

## Translate as you play

Draw a box around the dialogue or connect LunaTranslator. Click a line to translate it, then hover to see the original. ScriptNeko saves both versions on your PC.

[Use Screen OCR](features/screen-ocr.md#start-translating) [Connect Luna](features/luna-and-overlay.md#record-directly-from-luna) [Play subtitles](features/screen-ocr.md#play-a-translation)

## Start here

- [**Translate dialogue** Find a line, check who’s speaking and review your changes.](features/dialogue-editor.md)
- [**Localize artwork** Compare an edited image with the original and choose a version.](features/graphics.md)
- [**Time subtitles** Add captions to a scene and make them follow a moving sign.](features/videos.md)

## Explore the guides

Look up a task by its name or press **/** to search for a button, feature or game. The screenshots use English controls. You can [change the interface language](reference/interface-languages.md) independently of the project.

## Common questions

### Can I try ScriptNeko without a game?

[Try the Moon Archive exercise](features/import-json.md) to translate three lines and check the exported file. On Windows, you can also [open a sample recording](features/screen-ocr.md#try-a-recording-without-a-game) and edit a subtitle in the overlay. Both exercises work offline.

### Where can I download ScriptNeko?

**Download** opens the [GitHub repository](https://github.com/DevScriptNeko/ScriptNeko). Look for the offline ZIP under **Releases**. See [installation](getting-started/installation.md) for the differences between a packaged release and the source code.

### Can I translate without AI?

Yes. Select **Manually** in [New project](getting-started/first-project.md#choose-the-automation-level). You can edit locally and enable a provider later. [AI chat](features/ai-assistant.md) uses a configured provider. [MCP](features/mcp.md) gives an external client access to selected projects.

### Why does a game appear in my library without a matching profile?

The library lists installed games. A [profile](administration/plugins.md#check-a-game-edition) identifies a particular edition and its resources. Check the game language and build first. On Windows, the [experimental scan](features/game-detection.md) can try known formats in an unlisted game. Check which lines it found before starting a full translation.

### Can I translate a game if its files do not open?

On Windows, [Screen OCR](features/screen-ocr.md#start-translating) reads the dialogue you mark on screen. If [LunaTranslator](features/luna-and-overlay.md#record-directly-from-luna) already captures the text, connect it to the same overlay. Click a line to translate it. You can share [subtitles for the Windows player](features/screen-ocr.md#play-a-translation) without changing the game files.

### Can players switch back to the original language?

For certain Ren’Py games with loose scripts, you can [add a language to Preferences](features/export-and-patch.md#add-a-language-in-renpy). Check the engine version and menu requirements first. For screen subtitles, close the player to return to the original display.

### How do I give someone my translation?

For someone who owns a matching game, [create a player patch](features/export-and-patch.md#create-a-patch-for-players) and send the ZIP with the [installation instructions](features/export-and-patch.md#install-a-player-patch). You can build it without applying it to your own installation first.

To work on the same project, [invite a teammate](administration/users-and-sharing.md#share-a-project-link). To move editable work to another installation, use a [project package](features/export-and-patch.md#portable-project-packages). For individual documents, [download the edited files](features/export-and-patch.md#download-files).

### Why is my game still showing the original line?

**Saved!** confirms the project edit. For a supported native project, close the game and [apply your translation](features/export-and-patch.md#apply-translation-to-your-game). For an OCR recording, [open the subtitle player](features/screen-ocr.md#play-a-translation). [Check an unexpected result](operations/quick-fixes.md#the-game-still-shows-the-original-text).

### What should I save before updating?

A project package moves one project. Make an [installation backup](operations/backups-and-updates.md) to preserve accounts, settings and other projects. For a shared installation, see [Linux and team servers](operations/server.md).

### Where can I get help?

[Find your symptom](operations/quick-fixes.md), [reset a forgotten administrator password](administration/users-and-sharing.md#forgotten-administrator-password) or generate a diagnostic report. For source code and redistribution terms, see [Licenses](reference/licenses.md).
