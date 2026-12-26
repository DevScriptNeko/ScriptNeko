# Export, apply and distribute translations

**Where do you want to use the translation?**

| Goal | Start here | What happens |
| --- | --- | --- |
| Play my translation on this PC | [Apply translation](#apply-translation-to-your-game) | Update the matching game folder and optionally start the game. |
| Let players choose a language in Ren’Py | [Add a language](#add-a-language-in-renpy) | Add a selector to Preferences on supported editions and keep the original script. |
| Make a patch for other players | [Create patch](#create-a-patch-for-players) | Build a ZIP with a Windows installer from your saved edits. |
| Share screen or Luna translations | [OCR player patch](screen-ocr.md#translate-and-export) | Export saved translations from the recording with a standalone Windows subtitle player. |
| I received a player ZIP | [Install](#install-a-player-patch) · [Remove](#remove-a-player-patch) | Use the installer supplied with that release. You do not need ScriptNeko. |
| Export text, AI output or rebuilt archives | [Download files](#download-files) | Save a copy without changing the installed game. |
| Move the editable project | [Project packages](#portable-project-packages) | Take translations, history and project work to another installation. |
| Work with artwork or subtitles | [Graphics](graphics.md) · [Videos](videos.md) | Download original or approved images, or export subtitle tracks separately. |

**For translators** — wait for **Saved!** and check the approved artwork. **Apply translation** and **Create patch** are administrator actions in the open project’s header. In a narrow window, look under [Menu → Project tools](small-screens.md). Both actions need a completed import of a supported game with its original files. If you imported a loose JSON file, use [Download files](#download-files).

The screenshots follow **Harbor Lights**, a fictional Windows demo. The editor uses simulated installation and launch responses. The installer walkthrough uses the real installation and restore functions on disposable demonstration files.

## Apply translation to your game

Close the game. Pick one early line to check when you reopen it. For the [Steam walkthrough](../getting-started/first-translation.md#play-the-translated-scene), that line is *The lantern is lit.*

1. Open **Apply translation**. Check the remembered folder or click **Choose folder** and select the installation that matches the original import. Select the folder containing the game’s own files.
2. Keep **Create a backup** checked. Leave **Include translated graphics** checked for approved images. Clear it to use the game’s original graphics.
3. To play immediately, expand **Game executable**, click **Choose EXE** and select the game’s local executable. If the correct file is already displayed, skip this selection. The filename should appear in the panel. Selecting it only remembers the file.

**Two similarly named controls do different things.**

| I want to… | Use |
| --- | --- |
| Update the game and start it | Check **Run game**, then click **Apply**. The box starts unchecked and requires a saved EXE. |
| Update now and play later | Leave **Run game** unchecked and click **Apply**. Start the game normally after the update. |
| Launch the game with the files already installed | Choose **Game executable → Run**. This skips rebuilding, so newer edits in ScriptNeko will not appear. |

Only a direct local connection to ScriptNeko on Windows can choose and launch an EXE. If you use browser folder access, open Chrome or Edge and grant write access to the matching directory. **Run game** stays unavailable in this mode. If needed, use a [player patch](#create-a-patch-for-players) on the gaming PC.

### Check the result in the game

Wait until the file checks, recovery copies and final writes finish. **Translation applied** confirms the update. If the files already match, the app may skip replacement and a new backup. If you chose automatic launch, wait for **Translation applied. The game was started.**

Open the same scene in the game. Check the translated words, accents and line breaks, then advance one line to make sure the conversation still works. If the original is still there, check the game folder, the active language, the exact scene and the saved entry in the project. Apply again only after you know which copy you are updating.

If the update succeeded but the game failed to start, check the EXE and use **Run**. You do not need a second application just to retry launching.

### Start or change the game executable

In **Game executable**, select **Choose EXE** and pick the game's local executable. Windows shortcuts, scripts and network locations are unsupported. Selecting the file saves the choice. Use **Run** to launch it separately, or **Forget executable** to remove the saved choice.

If a launch result is uncertain, check whether the game opened and select **Check result**. Use **Retry original command** only if offered and you have confirmed the game is not already running. A successful application followed by a launch failure only needs a launch check.

The local Windows host remembers the installation and executable for this
account and project. Choosing another game folder can invalidate the previous
executable selection. Browser uploads and ZIPs do not reveal an installation
path. Select it explicitly when needed.

### Recover an interrupted application

**Cancel** is available during cancellable preparation and application. Once
commit or recovery requires uninterrupted writes, cancellation is disabled.
If interrupted, return to the same folder and choose **Restore interrupted
application**. Use **Recover browser operation** if the unfinished writes
started in the browser. Keep the recovery copies in `.scriptneko/operations/`
inside the game folder. A lost response alone does not confirm cancellation.

| If you see… | What to do |
| --- | --- |
| Wrong folder or changed files | Check the selected build and preserve any local mods. Choose the folder that matches the original import. |
| Write access unavailable | Choose the folder again and grant write access. For a browser without directory support, [download rebuilt files](#download-files). |
| Insufficient disk space | Allow space for both prepared files and recovery copies. Retain the current operation folder. |
| Recovery required | Close the game and use the recovery control in the same folder. Wait for confirmation before reapplying. |
| Translation applied with temporary files left behind | The game was updated. Keep the operation records until you verify the result and your backup. |

The recovery buttons address unfinished writes. For an already installed player patch, use [Maintenance in the matching installer](#what-the-installer-checks-and-backs-up).

## Create a patch for players

This requires a supported native-game project and administrator access. You can build a patch directly from saved project edits without applying them to your game first.

1. Open **Create patch** in the project header. On a small screen open **Menu → Project tools** first.
2. Set its name, version and author. Optionally customize the colors, banner
   and installer icon. Each image can be up to 2 MiB. Use PNG/JPG for the
   banner (4:1 recommended) and PNG/JPG/ICO for the icon. Banners must fit within 16,384 pixels per side and 20 megapixels. Check text contrast and button colors in **Installer preview**.
3. Add welcome text, instructions, changes, thanks and a completion message
   as needed. Open **Info** in the preview to check the instructions and credits. Empty information sections stay hidden.
4. Optionally replace the generated instructions in **Custom README**.
5. If you need fonts or other extras, [set their destination paths](#include-additional-files) before starting.
6. Dialogue is included automatically. Choose whether to include approved
   graphics and click **Create package**. This builds the installer. The controls inside **Installer preview** illustrate the player’s window.
7. Wait for the upload, native export and Windows installer build to finish. Select **Download ZIP**. Keep the ZIP with a note of the exact game build you tested. **Create another** starts a separate package.

Send players the complete ZIP and state which store, language and version it supports. First [install it on a separate copy](#install-a-player-patch), check the scene and [restore the originals](#remove-a-player-patch). A [project package](#portable-project-packages) is for editors and will not install a translation.

## Install a player patch

You need the Windows version of the game that the patch was made for. A player does not need ScriptNeko, Python or plugins. This installer does not run as a native Linux or macOS app.

1. Close the game. Keep a clean copy of its files and a separate copy of any mods. Extract the complete ZIP to a new folder **outside** the game folder.
2. Find **README.txt** and **ScriptNekoPatcher.exe** together. Read the release notes and check the game edition. A ZIP of rebuilt game archives or an editable ScriptNeko project does not have this pair.
3. Open **ScriptNekoPatcher.exe**. Confirm the title and version. Click **Browse…** and select the game’s installation folder. Leave **Keep a backup of the original files** checked.

Click **Install** and wait. The installer checks the originals before updating them. If the version does not match, stop and compare editions with the patch author. Keep the installer and the backup for this exact release.

If you installed without a backup, checking the box on a second run cannot
recreate missing originals. Read any warning about restoring files before
you continue. If your store has already restored **all** affected files to
the exact original version, you can install the translation again. A mix
of patched and restored files needs review first.

Wait for **The translation has been installed.** Start your game normally, load an early scene and check the translated words and line wrapping. In the demonstration, installing the patch changed the test file from *La lanterne est allumée.* to *The lantern is lit.*

## Remove a player patch

1. Close the game. Open the **same release** of ScriptNekoPatcher.exe and select the **same game folder** again.
2. Click **ⓘ** at the bottom left to open **Information**. Look under **Maintenance**.

| Situation | Action |
| --- | --- |
| Installation finished and you want to undo it | Choose **Restore original files**. Keep the original backup available. |
| Installation stopped partway through | Choose **Recover interrupted installation**. Wait for recovery to finish before installing again. |
| You used Apply translation in the editor | Use [the editor’s recovery instructions](#recover-an-interrupted-application) for interrupted writes. The player installer manages its own release. |

After a completed uninstall, wait for **The original files have been restored.** Revisit the same scene to confirm the original text has returned. If the installer cannot verify the backup, preserve the current files and consult the release author before making further changes.

## Customize and troubleshoot the installer

The installer and generated instructions use Polish for Polish target locales
and English for all others. Custom README text replaces
the instructions, never the appended source instructions or license notices.

Text and color preferences persist in the current browser for this account and project. Check any warning about browser storage before relying on saved settings. Use **Remove banner** or **Use ScriptNeko icon** to revert custom artwork. Clear custom README text to restore automatic instructions.

### Include additional files

1. Expand **Additional files**. Use **Choose files** for individual items or **Choose folder** to keep a hierarchy. Include only files you can distribute.
2. Review every destination relative to the game folder. For example, `fonts/dialogue.ttf` places the font inside the game's `fonts` folder. Omit drive letters and `../`.
3. Correct duplicates, including names that differ only by case. Avoid conflicts with rebuilt game files and with a folder used as a filename. Remove unwanted entries or use **Remove all** to begin the selection again.
4. Check the count and size. The limit is 4,096 additional files and 16 GiB of data including the translation. The app uploads and verifies these files before rebuilding the game files.

### If a patch build stops

Closing the dialog can leave preparation running. To stop it, choose **Cancel** when available and wait for confirmation. Reopen **Create patch** in the same tab to check a pending operation.

| Message or situation | Next action |
| --- | --- |
| Connection interrupted | Select **Check result**. If the upload or export is ready, use **Finish package**. |
| Additional files needed again | If a refresh lost the unfinished selection, cancel the pending upload. Choose the entire set again and recheck paths. |
| Project changed | Save the intended edits. Once the previous operation has ended, start a fresh build. |
| No changed files | Check the saved translations and the choice to include approved images. |
| Patcher unavailable | Ask the administrator to check the Windows patcher runtime, then choose **Retry after installing the patcher**. |
| Browser cannot preserve the operation | Allow session storage for this site and reopen the dialog. |
| Edited graphics cannot be exported | Check the image error. For a text-only test, disable **Include translated graphics**. A BC1 image may require an opaque replacement using the available palette. |

If preparation fails, expand **Error details** in the dialog. It shows the
failed stage, operation ID, machine error code and bounded, redacted exception
message. Details remain private to the administrator who started that
operation. Opening details reads the saved result without starting another
export. Older failures may only contain their original generic message.

A missing game codec is different from missing imported source files. A
project keeps its imported original files, but also needs the matching pinned
game plugin to rebuild its native format. Install or enable that plugin when
the error reports an unavailable codec. Restore or reimport source files only
when the error identifies missing project originals.

### Why is Create package disabled?

A project made from a loose JSON file can export its translations through [Download files](#download-files). To build an installer, start with a [supported game edition](../administration/plugins.md#check-a-game-edition), keep the required source files available and check your administrator access and the profile’s export support. Review the reason shown in the patch dialog.

## What the installer checks and backs up

The installer checks the required original file fingerprints before applying
the patch. It can recognize a previous ScriptNeko patch when the original
files are still available and verified. A different build or unrelated edits
can prevent installation. The installer reconstructs modified files from the
matching originals. Patch size depends on the archive format and how much
of the original data can be reused.

Additional files keep their relative folder structure. Replaced additional
files always receive an original backup. Newly added files are removed when
restoring the release. Additional EXE files are copied as data and are not
automatically executed.

The installer embeds the patch data, optional banner, additional files and corresponding patcher source. README.txt includes the installation and source-extraction instructions and required license notices. Preserve both files.

Under **Information**, choose **Save patcher source** to save the editable code and build instructions embedded in that exact installer. It needs no internet connection or installed game.

The following command saves the source without opening the installer interface.

```powershell
.\ScriptNekoPatcher.exe --extract-source .\ScriptNekoPatcher-source.zip
```

Choose a new destination. The source ZIP contains the patcher’s source and
dependency notices. It excludes game files and translation data. Its
`tools/game-patcher/README.md` explains rebuilding and extracting the source on
other platforms without running a Windows executable. The ordinary player ZIP
still has exactly two files.

## Before sharing a patch

Test installation and restoration on a disposable copy of the exact supported
game build. Check translated dialogue, graphics and branching in the game.

Review redistribution rights and provide the corresponding installer source
and notices required by its licenses. Check rights to game assets and additional
files separately. See
[Licensing](../reference/licenses.md) for the overall release requirements.

## Download files

Open the editor and click the download icon beside **Focus**. The download
covers the project. Selecting a dialogue file does not limit the export to it.
Available choices depend on the project and your download permission.

- **Corrected in the editor** exports saved translations, including manual
  corrections. Check the save indicator before downloading.
- **AI-translated** downloads the latest file translation output when available.
  Later manual corrections belong to the editor export.
- **Game files (original format)** lets administrators rebuild supported native
  files using current dialogue translations and approved graphics. Keep the
  engine that handled the import available. After processing, use
  **Download all files (.zip)** or download individual files.
- **Add a language in Ren’Py (.zip)** can appear after a native export.
  [Check eligibility](#add-a-language-in-renpy) before choosing this separate add-on.
- **OCR player patch** packages the saved translations from an imported
  [Screen OCR or Luna recording](screen-ocr.md#translate-and-export) with a Windows player.

### Check a download

Extract the ZIP into a new folder. For a loose source document, open the translated copy beside the original. Check one recently edited line, its identifier and the field containing the translation. A [three-line example](import-json.md#download-and-verify) shows what to expect. For a native export, keep the folder structure intact.

If a native export loses its connection, reopen **Download files** to check progress. If you have no download button, ask the administrator to check **Downloading files** in the project access settings. For missing AI output, inspect the [translation job](translation.md) and its logs.

## Add a language in Ren’Py

This experimental download lets players choose your translation or **Original** in **Preferences**. It adds two files to the game. The original scripts stay in place.

### Check the game before importing

You need a supported installation of **Ren’Py 7.4.1.1270** or **8.0.3.22090809** with loose `.rpy` base scripts and the standard `screen preferences()` in `game/screens.rpy`. The add-on excludes packed games, dedicated compiled profiles and projects translating a secondary language folder. The normal scan can support more games than this export.

1. As an administrator on the Windows host, start a project and select the language of the base script as your source. [Scan the original game folder](game-detection.md#scan-your-game). If your Steam entry leads to a compiled profile, choose **Scan VN folder · Experimental**.
2. If the scanner finds language folders, choose **Rescan the base script** when offered. Click **Use detected files**, review the selected resources and choose **Next**. Check the original text after import.
3. Translate at least one dialogue line or choice. Start with a unique line you can easily find in the game. Keep control codes and context tags such as `{#door}`. Keep artwork and other edits out of this export.

### Download and test the add-on

1. Wait for **Saved!**. In the editor, click **Download files → Game files (original format)**. Keep the original installation available.
2. When preparation finishes, choose **Add a language in Ren’Py (.zip)**. Download only this ZIP. The nearby **Download all files (.zip)** button exports replacement files.
3. Close the game and use a clean test copy of the same edition. Extract the ZIP beside the executable, keeping the folder structure. Stop if asked to replace a file.
4. Open **Preferences** and choose the added language. Find your line, test a choice and switch back to **Original**. Check fonts, wrapping and button positions. Some games have custom menus that can overlap the selector.

For example, the Polish add-on contains `game/scriptneko_language.rpy` and `game/tl/scriptneko_pl/scriptneko_strings.rpy`. The ZIP includes the original and translated text of each changed string. Review what you have permission to share. Fonts and artwork are excluded.

### If the language download stops

The button appears for possible matches. ScriptNeko checks the files again when you click it.

| What happened? | What to do |
| --- | --- |
| Missing button or unsupported game | Check the engine version and the original source folder. The selector needs a standard Preferences screen and locally detected loose base scripts. |
| A repeated line blocks the download | Search the whole project for the exact text. If you translate **Go left** once, translate every identical occurrence the same way, including choices. Leaving one copy untranslated also causes a conflict. |
| Mixed edits | Prepare a translation containing only dialogue and choices from the base scripts. Use a separate regular export if you intend to replace artwork or other files. |
| The source or export changed | Check the original installation, save your work and prepare the native export again. |
| An add-on already exists | Only one ScriptNeko language add-on can be present at a time. Test on a clean copy. |

Ren’Py looks up these strings across the game. Identical menu labels can change along with dialogue. Test repeated lines in context. Text that never matches a translation usually stays in the original language.

To remove the add-on, choose **Original**, close the game and remove only the two files from the language ZIP and their matching `.rpyc` caches if generated. Leave every other file in place.

## Portable project packages

An administrator can move an editable project between installations using
**Project settings → Project packages** or the matching global settings section.

1. Choose **Create package**, then **Download ZIP**. Project group chat and
   archived AI exchanges are separate opt-in choices. Review their contents
   before sharing. Direct messages are excluded.
2. On the destination, choose the ZIP and **Upload and review**. Keep the page
   open while it uploads. If interrupted, use **Check progress** or **Retry the
   same transfer** before starting another upload.
3. Keep contributors as historical names or associate them with existing local
   accounts. Neither choice grants access. Review the project name and contents,
   then choose **Import as a new project**. The new project is private.
4. Choose **Open imported project**. Check the file count, one saved edit and the contributor names. Give collaborators access separately under [Users and sharing](../administration/users-and-sharing.md#give-access-deliberately).
5. Review any missing file formats. For **Retained plugin data**, check whether it is waiting for the plugin. Install and enable the matching plugin, then choose **Activate retained data** when the entry is ready. Confirm the activation and review the imported settings.

Packages preserve editable files, translations, history, comments, tasks,
polls, graphics and project configuration. They exclude passwords, API keys,
account access grants, personal notes and private assistant conversations.
Imported AI history cannot resume paid requests. Native export still requires
compatible installed codecs and profiles. Keep separate copies of your movies
and [export subtitles](videos.md) before moving a project.

Under **Imported AI history**, page through the archived entries and expand **View prompts and replies** only when needed. These can contain private text from the source project.

If a transfer expires, create or upload the ZIP again. After you verify the download or imported copy, **Discard transfer files** removes the temporary transfer files. The imported project remains available.

For a complete installation backup, follow [Backups and updates](../operations/backups-and-updates.md).
