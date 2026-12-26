# LunaTranslator and overlays

[Record without a project](#record-directly-from-luna) · [Connect an existing project](#connect-a-local-luna-installation) · [Choose an overlay](#choose-an-overlay) · [Create a launcher](#optional-one-click-luna-launcher)

LunaTranslator supplies the original dialogue. You type your translation in ScriptNeko. **Starting with no script?** Record the lines in a local file. **Already imported the game?** Connect Luna inside the project to follow the current line and save edits to the project.

| What you want to do | Start here |
| --- | --- |
| Translate as I play without importing files | [Record directly from Luna](#record-directly-from-luna) or use [Screen OCR](screen-ocr.md) if you can see the words but Luna misses them. |
| Play the version I translated | [Apply translation and start the game](export-and-patch.md#apply-translation-to-your-game). You can do this without Luna. |
| Read or edit one line at a time in a separate window | [Choose an overlay](#choose-an-overlay). You can navigate manually without Luna. |
| Follow the game automatically | [Connect Luna](#connect-a-local-luna-installation), then [test a captured line](#follow-captured-text). |
| Start the same game and overlay together next time | Test the connection first, then [create a launcher](#optional-one-click-luna-launcher). |

## Record directly from Luna

On Windows, start a new project and select **Luna** on the game files step.
Use **Open native overlay** as an administrator on the PC running the local
edition of ScriptNeko. You can record without a game profile or an existing
project. This mode does not install a translator plugin.

1. Enable the local API in LunaTranslator. Check that Luna sees the original
   dialogue. The overlay reads Luna’s [original text WebSocket](https://github.com/HIllya51/LunaTranslator/blob/main/docs/en/apiservice.md)
   at `ws://127.0.0.1:2333/api/ws/text/origin`. Match the port if you changed it.
2. Click **Connect to Luna** in the ScriptNeko overlay. Luna supplies the original text. You edit in ScriptNeko. The first session creates a new `.ocr.json` file in
   `%LOCALAPPDATA%\ScriptNeko\OCR\Recordings`. Use **Resume** to continue a
   recording, or **New recording** before switching games. Only start when
   Luna is capturing the text you want to keep. Every distinct line is saved
   locally, including lines you skip. Identical originals share a translation.
3. Click the line in the ScriptNeko window and type in the same place. Edits save automatically.
   Press **Enter** to finish or **Shift+Enter** for a line break.
   Hover over a translation to see the original. New lines
   keep recording while you work. Use the arrows to review earlier lines
   and **Ctrl+Enter** to return to the latest one. During live capture, the
   header arrows and **Alt+Left** and **Alt+Right** in the translation
   field follow the order you heard the lines, including repetitions.
   The last 256 occurrences stay in memory for this recording. Opening
   another file, resuming or saving a copy starts a fresh history. Press
   **Ctrl+Down** to find the next untranslated line, wrapping at the end.
4. Open settings and click **Pause** before closing Luna. Use **Copy file path**
   to locate the recording. If a file changed elsewhere, use **Save copy**
   with a new name to preserve your edits.
5. To continue in ScriptNeko, select the recording in the **Luna** tab and
   choose **Use OCR format**. The importer reads originals and translations.
   Alternatively, **Export .snocr** saves a subtitle patch for the
   [screen reader](screen-ocr.md). Test it first. Playback matches visible text
   after whitespace normalization. Extra names, tags or different punctuation
   in Luna’s output can prevent a match. This patch leaves game files untouched.

### Return to an earlier line

Use the arrows above the text. **History 2/3** means you are looking at the second of three recent lines. New lines can still arrive while you edit. Hover to check the original. Press **Ctrl + Enter** to follow the newest line again.

### Keep the recording or share subtitles

The gear menu shows which recording is open. **Resume** reopens an editable file. **Export .snocr** produces subtitles for someone who already has the player. To send a complete ZIP, [import your recording and export the player](screen-ocr.md#continue-in-scriptneko-and-share-a-zip). Players can use it without LunaTranslator.

### Read dialogue from the screen

Click **OCR**, select a reader and choose **Select dialogue on screen**.
Drag around the dialogue, then return to the game. **OCR → Add area**
adds a choice box in the same window. After two empty reads the overlay
checks the other boxes. Use **Next area** if dialogue stays visible.
**Save layout** and **Load saved areas** let you reuse the boxes for each game.
Continuous reading
pauses while the game is in the background or the selection is covered.
Moving or resizing the game ends that selection. **OCR → Stop continuous OCR**
stops only screen reading. Luna and OCR can share a recording. Each
confirmed line is saved before display. If **Compare** appears, review the
two originals and decide whether to reuse the translation. No proposed
translation is saved automatically.

### Add a choice that Luna missed

While recording, click **OCR** in the native Luna overlay. Choose a reader
and the original language, then **Read one choice from the screen**.
Drag around a single option. Keep the game visible and active until the overlay
returns. **Esc** cancels. The reader runs once. It sends the recognized text
directly to the same recording without using the clipboard. You can translate
it in the overlay. If you were already editing a line, finish it first.
The reader and language are remembered for this session.

Check the result against what a player will see. Repeated original text uses
one translation. If the export reports two lines that OCR cannot distinguish,
review both before distributing the patch. See [playback and matching](screen-ocr.md#play-a-translation).

## Connect a local Luna installation

Use this route if the project already contains the script. It matches incoming text to existing lines. To keep newly encountered dialogue, use [direct recording](#record-directly-from-luna).

On the Windows computer running ScriptNeko, sign in with an account that can
use local integrations. Start LunaTranslator once to create its `userconfig`
folder. You can close it while you connect the two apps.

Open your project and click **Luna** below the dialogue fields. If live sync
is already on, this button may show the connection status instead.

### Choose the Luna folder

Click **Choose Luna folder** and select the folder containing
`LunaTranslator.exe`. ScriptNeko checks the folder and installs a client
for this project and account as `userconfig/selfbuild.py`.

If an unrelated `selfbuild.py` already exists, ScriptNeko leaves it in place.
Check the message in the window before trying again. If you have moved
LunaTranslator, use **Change** to select its new folder.

### Check the connection settings

**Plugin installed** means the client is in place. **Disconnected** is normal
at this point.

1. In LunaTranslator, find **selfbuild** among the translators and enable it. In its text output settings, enable **WebSocket** output and note the listening port. Menu names can vary with the installed Luna version. Verify that Luna itself captures a line before testing ScriptNeko.
2. In ScriptNeko, check **Host** and **Port** under **Connection (WebSocket)**.
   The defaults are `127.0.0.1` and `2333`. If you change either value, click
   **Save** and reopen **Luna**.
3. Turn on **Enable live hook sync**. This switch takes effect immediately.

## Follow captured text

Start the game through your usual Luna setup and advance one line. Open
the connection status next to **Overlay**. Check **Last received text**.
When the line matches, ScriptNeko selects the corresponding dialogue.

Under **Match hooked text against**, choose **Source text** for the original
game or **Translated text** for a patched copy. Both are selected by default.
At least one must stay selected. Changes take effect immediately.

### If the line does not appear

- **Disconnected** — Check that LunaTranslator is running and that both
  apps use the same host and port. After three failed attempts, switch live
  sync off and back on. A connection failure leaves the client installed.
- **Connected**, but **Last received text** is empty — Check LunaTranslator’s
  text output and advance to a new line in the game.
- **No match** — Check the selected project, game edition and matching
  language. ScriptNeko can only find lines already imported into the project.
- **A percentage appears** — The match is approximate. Check the speaker and
  nearby lines before editing.

ScriptNeko reads `ws://HOST:PORT/api/ws/text/origin`. A browser may block
this connection on an HTTPS page. Keep the text service local.

## Choose an overlay

Click **Overlay** beside Luna. Select **Open native overlay** for a transparent
desktop window on a supported local Windows computer. Select **Open browser
overlay** to use your browser’s picture-in-picture window or a separate popup.

A remote server cannot open a native window on your desktop. If the browser
window does not appear, check the site’s popup permissions. With live sync
off, use **Previous dialogue** and **Next dialogue** to step through the
project. If the arrows are hidden, enable **Navigation buttons** in the
overlay settings.

### Edit a line in the browser overlay

Check the speaker and source line. Type in the translation field and pause
until **Saved** appears. If saving fails, keep the draft open and press
**Ctrl+Enter** (or **Command+Enter** on macOS) to retry. **Saved** updates the project. To update the game files, close the game and use
[Apply translation](export-and-patch.md#apply-translation-to-your-game).

### Adjust the browser overlay

Select the sliders at the top right to open **Overlay settings**. Adjust
**Text size** and **Text opacity**, then choose whether to show the speaker,
source text and navigation buttons. Press **Esc** to close the settings.

A supported local window can also show **Separate window** controls.
Use **Window opacity** to see more of the game. If you hide the system title
bar, drag the overlay header to move it. When you collapse the content
header, hover over the top of the window to reveal the controls.

### Edit a line in the native overlay

Click the translation to edit it. If the last words are hidden, click
**more text…** to see the end. Pause until **Saved** appears, or press
**Ctrl+Enter** in the translation field to save immediately.

If the server version changed, read both versions in **Save conflict**.
Press **Ctrl+Enter** in the field to reopen the comparison if needed.
Choose **Yes** to retry with your text, **No** to load the server text or
**Cancel** to keep your draft while you check with your teammate.

### Adjust the native overlay

Open **Overlay settings** and choose a template. **Refresh templates**
updates the list. **Reset style** restores the selected template's defaults.

| Panel | What to change |
| --- | --- |
| **Visibility** | Show the speaker, source text, navigation buttons or a button to copy the source. |
| **Text** | Choose a font and text size. Set separate colors for the translation, source and speaker. |
| **Opacity** | Lower **Background opacity** to see the game behind the panel. Keep **Text opacity** high for legibility. **Window opacity** affects the whole window. |
| **Behavior** | Let the window grow to fit longer text or hide the header until you hover over it. |

Choose **Done** and check a long line over the game. If the panel covers a character's face, first move the window, then lower background opacity. Check that the translation stays readable over both bright and dark scenes. A native overlay edit updates the project just like a browser edit. Apply the saved work again to test it inside the game.

### Check spelling in the right language

Open **Global settings → Spellcheck**, enable **Check spelling**, choose
**Project language** or a specific dictionary, then save. These are your
preferences across projects. Finish saving or reload pending changes before
using the quick **Spell check** switch in the browser overlay.

- The web editor and browser overlay use dictionaries enabled in your browser.
- The native overlay uses Windows dictionaries. On the local computer, use
  **Download in Windows** under **Native overlay dictionaries**. Install
  the language's **Basic typing** features, return to ScriptNeko and choose
  **Refresh dictionaries**.

## Optional one-click Luna launcher

Expand **One-click desktop launcher for this game** in Luna settings.

1. Check the Luna executable path populated from your selected Luna folder.
2. In Windows, right-click the shortcut created by Luna for the game. Open **Properties → Shortcut** and copy **Target**. Look for `--Exec` followed by the game's identifier. Paste the full target or just that identifier. A normal shortcut to the game's EXE does not supply a Luna identifier.
3. Optionally choose a native transparent or browser overlay at startup.
4. Choose **Download launcher .bat**. Review the file before running it.
   Create a desktop shortcut to that file if you want to reuse it.

The first connection is opt-in. The browser remembers **live hook sync**.
When you reopen or resume the editor with that setting enabled, it tries
to reconnect. If you play without Luna, turn off live hook sync.
You can also request a connection with the generated project launcher.
The launcher contains a revocable account and project credential for
`luna-launch`. **Selecting the native overlay also puts a separate native
credential in the launcher.** Keep the file private. If automatic browser
overlay startup fails, use **Overlay → Open browser overlay** manually.

The selected Luna folder supplies Luna's executable path. It does not identify
the game's Luna `--Exec` profile for you. Provide that value from Luna's game
shortcut. This launcher is separate from the remembered game EXE under
**Apply translation**.

## Manual setup and disconnection

On the computer running LunaTranslator, an authorized local account can use
**Manual setup → Download selfbuild.py**. Copy the file to LunaTranslator’s
`userconfig` folder only if it will leave any unrelated client intact.
Then [check the connection settings](#check-the-connection-settings).

To pause automatic selection, turn off **Enable live hook sync**. To revoke
the account's local credentials, choose **Manual setup → Disconnect local
integrations**. Recheck Luna setup, reopen the native overlay and download
fresh launchers as needed. Keep generated files out of shared patches,
public repositories and support screenshots.

If the client was modified, expired or revoked, follow the status shown when
you reopen Luna. Never copy credentials from another project.
