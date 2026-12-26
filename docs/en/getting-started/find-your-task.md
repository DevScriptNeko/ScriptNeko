# Find your task

Start with the item in front of you. Follow one row to its guide. You can return here from **Overview → Find a feature**.

**Already translated a line?** [Play it in your game](../features/export-and-patch.md#apply-translation-to-your-game) · [Make a player patch](../features/export-and-patch.md#create-a-patch-for-players) · [Move the editable project](../features/export-and-patch.md#portable-project-packages).

**Received a ZIP with ScriptNekoPatcher.exe?** [Install the translation](../features/export-and-patch.md#install-a-player-patch) or [restore the original files](../features/export-and-patch.md#remove-a-player-patch). You can do this without opening ScriptNeko.

**Received ScriptNekoOCR.exe and translation.snocr?** [Play the subtitles](../features/screen-ocr.md#play-a-translation). Keep them in the same folder and select the dialogue on screen.

## Start with a file, game or invitation

| I have… | Open this guide | My first checkpoint |
| --- | --- | --- |
| A downloaded ScriptNeko ZIP | [Install and sign in](installation.md) | The Projects page opens under my account. |
| A Steam game | [Choose an installed game](first-translation.md) | I can see the game and check the matching files. |
| A folder outside the library | [Choose a game folder](first-project.md#choose-a-game-folder) | The title, edition and selected resources match my copy. |
| A game I cannot find | [Look up a title or App ID](game-compatibility.md) | I know which features have been verified. |
| A game without a matching profile | [Try the experimental scan](../features/game-detection.md#scan-your-game) | I can review how many lines the scanner found and what it skipped. |
| Dialogue I can only see on screen | [Use Screen OCR](../features/screen-ocr.md#start-translating) | I can click a recognized line to translate it. |
| Text already captured by LunaTranslator | [Connect Luna to the overlay](../features/luna-and-overlay.md#record-directly-from-luna) | My line and its translation are saved in a recording. |
| A recording ending in `.ocr.json` | [Use OCR format](../features/screen-ocr.md#continue-in-scriptneko-and-share-a-zip) | The editor shows the original and the saved translation. |
| A script, spreadsheet or ZIP | [Choose a file format](../features/formats-and-recipes.md#choose-the-right-workflow) | A sample shows one row per line of dialogue. |
| No game yet | [Try Moon Archive](../features/import-json.md) | I can compare three exported lines with the example. |
| A link from a teammate | [Join a shared project](shared-project.md) | My account or guest session opens the intended project. |
| A project package | [Import the editable project](../features/export-and-patch.md#portable-project-packages) | I can open the imported copy in Projects. |

## Work through a scene

1. [Open a project or resume a draft](../features/projects.md). On a phone, start with the [small-screen controls](../features/small-screens.md).
2. [Find your assignment](../features/dialogue-editor.md#find-your-assigned-lines) or [search across files](../features/dialogue-editor.md#search-across-files). Check the file, speaker and dialogue key.
3. [Edit and save](../features/dialogue-editor.md#everyday-workflow). Reuse [terminology and character details](../features/terminology-and-context.md). Check [length and placeholders](../features/dialogue-editor.md#check-character-limits-and-placeholders).
4. [Pass a line forward](../features/dialogue-editor.md#hand-a-line-to-a-reviewer). Use [comments or a task](../features/tasks.md) for a decision that needs another person.
5. [Check remaining work](../features/statistics.md). Choose [how to use the result](#choose-the-right-output).

### Work outside the dialogue list

| Task | Guide |
| --- | --- |
| Compare an image, propose a replacement or review someone else's version | [Graphics](../features/graphics.md) |
| Write timed subtitles or move a caption across the picture | [Videos](../features/videos.md) |
| Follow a running game or edit through a small overlay | [Luna and overlays](../features/luna-and-overlay.md) |
| Ask the team, vote on wording or keep a private reminder | [Chat and notes](../features/collaboration.md) · [Polls](../features/tasks.md#polls) |
| Correct a repeated name across many lines | [Preview a bulk change](../features/dialogue-editor.md#bulk-changes) |

## Choose the right output

| Who needs the result? | What to use |
| --- | --- |
| Me, to test my installed game | [Apply translation → Run game → Apply](../features/export-and-patch.md#apply-translation-to-your-game) on the local Windows PC |
| A player with a matching game edition | [Create a patch](../features/export-and-patch.md#create-a-patch-for-players) |
| A player who wants to switch languages in Ren’Py | [Check eligibility for a language add-on](../features/export-and-patch.md#add-a-language-in-renpy) |
| A Windows player who wants subtitles over the game | [Share the OCR player ZIP](../features/screen-ocr.md#continue-in-scriptneko-and-share-a-zip) |
| Me, to inspect a rebuilt document or archive | [Download files](../features/export-and-patch.md#download-files) |
| Another editor on the same server | [A project invitation](../administration/users-and-sharing.md#share-a-project-link) |
| Another ScriptNeko installation | [A project package](../features/export-and-patch.md#portable-project-packages) |
| The operator recovering the entire installation | [A verified backup](../operations/backups-and-updates.md) |

**Check the ZIP before sending it.** A native installer uses `ScriptNekoPatcher.exe`. The subtitle player uses `ScriptNekoOCR.exe`. A Ren’Py language add-on contains a `game` folder. A project package can include editing history and comments. Share it only with people who should have the editable project.

## Pick an optional AI tool

You can complete the manual workflow without an AI provider. For paid tools, check the selected content, provider and limits before approving a run.

| My goal | Start here |
| --- | --- |
| Ask about one line and decide which suggestion to keep | [Project assistant](../features/ai-assistant.md#review-one-dialogue) |
| Translate files and inspect individual attempts | [Files and logs](../features/translation.md) |
| Preview a multi-role review without a provider call | [Show example runs](../features/ai-teams.md#try-the-preview-without-spending-tokens) |
| Run a sequence of checks on a passage or selected images | [AI teams](../features/ai-teams.md) |
| Automate a larger plan with a budget | [Madman](../features/madman.md) |
| Let an external client work on specific projects | [MCP permissions](../features/mcp.md#authorize-projects-and-writes) |

## Look after a workspace

- [Set up users and roles](../administration/users-and-sharing.md), [choose project tools](../administration/settings.md#use-project-tools) or [manage plugins and game profiles](../administration/plugins.md).
- [Choose an interface language](../reference/interface-languages.md), [customize the theme](../administration/settings.md#appearance) or [configure a team server](../operations/server.md).
- When an action is missing or a job stops, [start with the symptom](../operations/quick-fixes.md).

## Use this guide offline

Open the extracted **index.html**. Press **/** or **Ctrl+K** to search. Select a result to jump to the relevant heading. Select any chapter screenshot to enlarge it. Use the chapter selector to skip ahead, the arrows to move one image, **Zoom in** to read small text and **Open guide** to return to the corresponding instructions. Press **Esc** to close the viewer. Keep the assets folder with the pages when moving the guide.
