# Fix a problem

Start with the symptom you can see. Keep any unsaved text, the original game files and the existing draft until you know which step failed.

[My game still has the old text](#the-game-still-shows-the-original-text) · [A game or file is missing](#the-project-or-game-is-missing) · [The wizard asks for a format](#the-wizard-asks-for-a-format) · [I cannot save](#i-cannot-edit-or-save) · [A job stopped](#a-job-stopped-or-the-result-looks-wrong)

## The game still shows the original text

**Did you only see Saved! in the editor?** Reopen the same file and key. If the new text is there, your project is saved. The installed game still reads its own files. If the edit is missing, [resolve the save problem](#i-cannot-edit-or-save) first.

| Last thing you did | Next step |
| --- | --- |
| Edited an imported game or used **Run** | Close the game. As an administrator, [apply your translation](../features/export-and-patch.md#apply-translation-to-your-game) to the matching installation. Keep the backup. On local Windows, choose the EXE under **Game executable**, check **Run game** and click **Apply**. |
| Downloaded a player ZIP containing `ScriptNekoPatcher.exe` and `README.txt` | [Install the patch](../features/export-and-patch.md#install-a-player-patch) on the supported edition. Extracting the ZIP alone leaves the game unchanged. |
| Opened a ZIP containing `ScriptNekoOCR.exe` | [Start the player](../features/screen-ocr.md#play-a-translation) beside `translation.snocr`. The original game text remains visible under the subtitles. |
| Added a language to a Ren’Py game | In **Preferences**, select the added language. If it is missing, [check the installation and game version](../features/export-and-patch.md#check-the-game-before-importing). |
| Downloaded rebuilt archives | This is a separate export. Return to the game project to apply the translation or [create an installer](../features/export-and-patch.md#create-a-patch-for-players). |
| Worked on loose documents or a shared project | [Export the edited document](../features/export-and-patch.md#download-files) or ask the project administrator to test the game. A standalone JSON exercise has no game installation. |

### Check the outcome before trying again

- **Translation applied. The game was started.** Open the same scene, route and speaker. Verify the line and any accented characters. If the wrong scene changed, compare the entry key, active language and selected game folder. Check for a second installation or a different game edition.
- **The translation was applied, but the game could not start.** Check the EXE under **Game executable**. Use **Run** to retry only the launch. If launch confirmation is uncertain, check for an existing game window first.
- **Recovery required.** Close the game. Keep the backup and operation files in place. [Recover the interrupted write](../features/export-and-patch.md#recover-an-interrupted-application) in the same folder. To undo a completed installer run, use [the matching installer](../features/export-and-patch.md#remove-a-player-patch).

## The project or game is missing

| Symptom | First action | Next check |
| --- | --- | --- |
| The Projects page is empty | Clear **Search projects**, choose **All** and check the account menu. | [Project access](../administration/users-and-sharing.md#give-access-deliberately) or [a different data directory after an update](diagnostics.md#when-the-browser-does-not-open) |
| The wizard closed after an upload | Open **Projects → Drafts** and look for the same project. | [Resume the draft](../getting-started/first-project.md#resume-a-draft) before starting a duplicate import. |
| The installed game list is empty | Choose **Scan again** or **Game folder or files**. | [Select the folder that contains the game](../getting-started/first-project.md#choose-a-game-folder). |
| The game appears but its files do not match | Check the edition, store, game language and required resources. | [Check the game profile](../administration/plugins.md#check-a-game-edition). Keep your current translation before changing any game files. |
| No profile matches this visual novel | On the local Windows PC, [try the experimental scan](../features/game-detection.md#scan-your-game). | Review the **Lines** count and [what the scanner skipped](../features/game-detection.md#when-the-story-is-missing). |
| The project opens but one file is missing | Clear the file search and status filters. | Ask an administrator to [review source changes](../administration/settings.md#review-source-changes). |

## Screen OCR or Luna is missing a line

| What you see | What to try |
| --- | --- |
| No **Open native overlay** button | Sign in as a ScriptNeko administrator on the Windows PC hosting the app. Older builds may lack **Screen OCR** or **Luna** in **Game files**. |
| My game language is missing | Stop continuous OCR. Choose [**+ Add language**](../features/screen-ocr.md#install-tesseract-and-add-a-language) and refresh the readers after installation. |
| The reader picked up names or cut off a sentence | Use windowed mode, bring the game to the front and select only the completed dialogue. After resizing, [preview the saved layout](../features/screen-ocr.md#remember-a-dialogue-area-for-a-game). |
| The overlay is still reading the dialogue behind a choice | Choose [**OCR → Next area**](../features/screen-ocr.md#add-a-choice-area). For one option, choose **Read one choice from the screen**. |
| Luna shows text but the recording stays empty | Confirm Luna’s local API is enabled. Check the port and [connect to Luna](../features/luna-and-overlay.md#record-directly-from-luna). For an imported project, [check the last received text](../features/luna-and-overlay.md#if-the-line-does-not-appear). |
| I cannot edit the subtitle | Player clicks pass through to the game. Open your editable `.ocr.json` recording through **Resume** or [import it](../features/screen-ocr.md#continue-in-scriptneko-and-share-a-zip). |
| A translated line disappears during playback | Pause and check [**View & history**](../features/screen-ocr.md#check-a-missing-subtitle). Compare punctuation, names and the reader settings with the original recording. |

## The wizard asks for a format

Check the selected input before creating a format. A matching native game folder and a folder of plain scripts follow different paths.

1. For a game archive, return to **Game files**. Select the game folder, wait for the edition check and read any message about missing files. [Compare the edition](../getting-started/game-compatibility.md#my-game-is-not-listed) if detection fails.
2. For a supported text or spreadsheet file, select the saved format that matches the actual fields. An extension alone cannot identify the correct columns or paths.
3. If the list is empty, choose **Create format from file**. [Check a sample](../features/formats-and-recipes.md#create-a-text-recipe) for the right IDs, speakers and text, then save the format and select it in the wizard.

For a reproducible test, [download Moon Archive](../features/import-json.md). The preview should show three lines and the IDs **01**, **02** and **03**. If it does, compare your file structure with its mapping.

## I cannot edit or save

- **A link opens read-only or no longer works.** Check [guest versus account access](../getting-started/shared-project.md#if-you-can-read-but-cannot-type). A new link may be needed after revocation or expiry.
- **A line is locked.** Check its status and assignment. Ask the person responsible before unlocking approved work. [Review the handoff](../features/dialogue-editor.md#hand-a-line-to-a-reviewer).
- **Someone else saved a change.** Copy your draft, compare it with the latest version and [merge the text](../features/dialogue-editor.md#resolve-a-save-conflict). Avoid overwriting a teammate's correction.
- **I cannot find a control.** Check [the compact layout](../features/small-screens.md) and [permission layers](../administration/users-and-sharing.md#permission-layers). Some tools require a local Windows session.

## A job stopped or the result looks wrong

| What happened | What to inspect before trying again |
| --- | --- |
| Saved text is present, but the file job says **Not started** | [Files and logs](../features/translation.md#run-and-monitor) tracks job state separately from saved units. Check a line before running a paid job. |
| A model response is unconfirmed | Read [the batch and its attempts](../features/translation.md#read-a-batch-and-its-attempts) or [the team run](../features/ai-teams.md#presence-recovery-and-permissions). Check whether the provider charged the call before deciding about another attempt. |
| The editor shows a translation but the game does not | [Check what was saved or installed](#the-game-still-shows-the-original-text) before repeating any write. |
| A replacement image is missing | Verify [the accepted version](../features/graphics.md#work-status-and-approval), the export selection and the game-format preview. |
| Subtitles are present but video is missing | [Reconnect the original movie](../features/videos.md#open-or-reconnect-a-video) in this browser. |
| The patch build failed | Read the [build details](../features/export-and-patch.md#if-a-patch-build-stops). Keep the original game and work on a clean test copy. |
| The overlay is blank | Check [live capture](../features/luna-and-overlay.md#follow-captured-text) and the selected project before changing overlay colors. |

## Collect evidence for support

Write down the action, the exact message, the project or file type, and whether the problem repeats. Check a [diagnostic report](diagnostics.md#generate-a-support-report) before sharing it. Remove private text, invitation links, credentials and identifying paths from any examples. A screenshot of the failing control and the steps leading to it are more useful than an entire project.
