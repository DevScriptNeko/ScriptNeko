# ScriptNeko documentation

Learn how to translate a game, from importing the first line of dialogue to building a patch for players.

[Download](https://github.com/DevScriptNeko/ScriptNeko) [Get started](getting-started/installation.md) [Game compatibility](getting-started/game-compatibility.md) [Join Discord](https://discord.gg/YjjMU93gKR) [Watch video](https://www.youtube.com/watch?v=ycCpbX0tPII)

## Start here

- [**Translate dialogue** Find a line, check who’s speaking and review your changes.](features/dialogue-editor.md)
- [**Localize artwork** Compare an edited image with the original and choose a version.](features/graphics.md)
- [**Time subtitles** Add captions to a scene and make them follow a moving sign.](features/videos.md)

## Explore the guides

Look up a task by its name or press **/** to search for a button, feature or game. The screenshots use English controls. You can [change the interface language](reference/interface-languages.md) independently of the project.

## Common questions

### Can I try ScriptNeko without a game?

[Download the Moon Archive exercise](features/import-json.md). The guide takes you from three sample lines through a checked export. You can work offline without provider credentials.

### Where can I download ScriptNeko?

**Download** opens the [GitHub repository](https://github.com/DevScriptNeko/ScriptNeko). Look for the offline ZIP under **Releases**. See [installation](getting-started/installation.md) for the differences between a packaged release and the source code.

### Can I translate without AI?

Yes. Select **Manually** in [New project](getting-started/first-project.md#choose-the-automation-level). You can edit locally and enable a provider later. [AI chat](features/ai-assistant.md) uses a configured provider. [MCP](features/mcp.md) gives an external client access to selected projects.

### Why does a game appear in my library without a matching profile?

Library discovery finds installations. An engine reads a file format, and a [game profile](administration/plugins.md#check-a-game-edition) selects resources for a specific edition. Check the game language, build and required plugins.

### How do I give someone my translation?

For someone who owns a matching game, [create a player patch](features/export-and-patch.md#create-a-patch-for-players) and send the ZIP with the [installation instructions](features/export-and-patch.md#install-a-player-patch). You can build it without applying it to your own installation first.

To work on the same project, [invite a teammate](administration/users-and-sharing.md#share-a-project-link). To move editable work to another installation, use a [project package](features/export-and-patch.md#portable-project-packages). For individual documents, [download the edited files](features/export-and-patch.md#download-files).

### Why is my game still showing the original line?

**Saved!** confirms the project edit. Close the game and [apply your translation](features/export-and-patch.md#apply-translation-to-your-game). On local Windows, select the executable and check **Run game** before choosing **Apply**. **Run** by itself starts the existing game files. [Check an unexpected result](operations/quick-fixes.md#the-game-still-shows-the-original-text).

### What should I save before updating?

A project package moves one project. Make an [installation backup](operations/backups-and-updates.md) to preserve accounts, settings and other projects. For a shared installation, see [Linux and team servers](operations/server.md).

### Where can I get help?

[Find your symptom](operations/quick-fixes.md), [reset a forgotten administrator password](administration/users-and-sharing.md#forgotten-administrator-password) or generate a diagnostic report. For source code and redistribution terms, see [Licenses](reference/licenses.md).
