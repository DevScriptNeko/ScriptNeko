# Translate a game from your Steam library

Pick a game you own, translate an early line, then **play that scene** or **build a patch for someone else**. You can do both without AI.

**You need** a supported installation on the same Windows PC as ScriptNeko. Close the game, [open ScriptNeko](installation.md#first-account) locally and sign in as an administrator. A teammate sent you a link? [Start in their project](shared-project.md).

Our example, **Harbor Lights**, is a fictional game used to demonstrate the controls. Its French opening line is *La lanterne est allumée.* We will change it to *The lantern is lit.* The library and launch examples use test data. Follow the same steps with your own title and a line you can easily find near the start.

## Start a translation

1. On **Projects**, choose **New project** or **Create first project**. Enter the game title.
2. Set **Source language** to the language currently used in the game and **Target language** to the language you will write in. Check both now. A different language pair needs a separate project after dialogue import.
3. Choose **Manually** and click **Next**.

## Pick an installed game

Under **Installed games**, select Steam and search by title. Check that the edition matches your copy. **Profile · Full** means the tested edition supports dialogue, graphics and speaker links. For **Partial**, check [which resources are supported](game-compatibility.md) before selecting the game.

**Before you click the title**, select **Dialogues**. Clear **Graphics** if you only want text. An exact match can start importing immediately.

Can’t find the game? Clear the search and store filters, choose **Scan again** and check **Other games**. Review **Library scan notes** if entries were skipped. You can also [select the main game folder](first-project.md#choose-a-game-folder).

## Check the files

Select the title once. Keep the wizard open while it checks the files. **Possible recipes** lists candidates. **Verified files** confirms a local match. The wizard can enable the matching bundled plugins and supply the formats.

- **Import starts** — let it finish. A recognized game can skip **File formats** entirely.
- **Game files stays open** — check the language and edition. Choose the correct edition if several match, review optional **Videos**, then click **Next**.
- **Files differ** — [check your edition](../administration/plugins.md#check-a-game-edition) before continuing. A list of unrelated text files is a reason to go back and check the folder.
- **No confirmed edition** — if **Try VN formats · Experimental** appears, [scan the game without a profile](../features/game-detection.md). Check the results before continuing. The scan does not guarantee that the installer in this walkthrough will work.
- **Connection lost** — [resume the same draft](first-project.md#resume-a-draft).

## Skip the optional details

You can leave **Glossary** empty and click **Next**. If **Game information** or **Character links** appears, you can leave the optional details for later. The number of steps depends on the game and enabled tools.

## Open your project

On **Access and creation**, check the title and imported file counts. Keep **Private** for administrator access only. Select **Create project**, wait for **Project ready**, then click **Open project**.

## Translate your first line

1. In **Editor**, open the file containing your early scene under **Files**. [Search for the original words](../features/dialogue-editor.md#search-across-files) if you do not know the filename.
2. Read **Source (reference)** and type your version into **Translation**. Keep any control codes and placeholders. Wait for **Saved!** below the text.
3. Click **Next dialogue**, then **Previous dialogue**. If there is only one entry, reload it. Confirm your text is still there.

**Saved!** means ScriptNeko has your edit. Your installed game still has its original text. Choose your next step in the project header.

## Play the translated scene

Want players to switch languages in **Preferences**? Some Ren’Py games can use a [separate language add-on](../features/export-and-patch.md#add-a-language-in-renpy). Check the requirements before applying changes to the game.

1. With the game closed, choose **Apply translation**. Confirm the game folder or use **Choose folder**. Leave **Create a backup** checked.
2. Expand **Game executable**, click **Choose EXE** and select the game’s local executable. If the correct one is already saved, keep it.
3. Check **Run game**, then click **Apply**. This rebuilds the files and starts the game after the update. The separate **Run** button only starts the existing installation.
4. Wait for **Translation applied. The game was started.** Go to the same early scene and compare it with your saved line. In this example you would look for *The lantern is lit.* Check spelling, missing characters, line breaks and the next dialogue.

To test another edit, close the game, wait for **Saved!** and apply again. For a disabled control, failed launch or interrupted update, see [Apply translation to your game](../features/export-and-patch.md#apply-translation-to-your-game).

## Make a patch for another player

You can build an installer from your saved edits even if you have never applied them to your own installation.

1. Choose **Create patch** in the project header. Enter a name, version and author. Check whether to include approved artwork.
2. Select **Create package**, wait for completion and click **Download ZIP**.
3. [Install the patch on a clean test copy](../features/export-and-patch.md#install-a-player-patch) of the matching edition. Check the same scene and [restore the originals](../features/export-and-patch.md#remove-a-player-patch) before sharing.

Send the complete ZIP with the exact edition and [installation instructions](../features/export-and-patch.md#install-a-player-patch). See [Create a patch for players](../features/export-and-patch.md#create-a-patch-for-players) for images, custom instructions, fonts and troubleshooting.

## Save a copy

For a separate copy of the rebuilt archives, use [Download files → Game files (original format)](../features/export-and-patch.md#download-files). Saving this ZIP leaves the installed game untouched. To move editable work and its history, [create a project package](../features/export-and-patch.md#portable-project-packages).
