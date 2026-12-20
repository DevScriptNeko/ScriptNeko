# LunaTranslator and overlays

[Manual index](../README.md) · [Connect Luna](#connect-a-local-luna-installation) · [Choose an overlay](#choose-an-overlay) · [Create a launcher](#optional-one-click-luna-launcher)

LunaTranslator captures a line from the game. ScriptNeko looks for the same
line in your project and opens it in the editor. An overlay lets you read
or edit the translation in a separate window.

| What you want to do | Start here |
| --- | --- |
| Play the version I translated | [Apply translation and start the game](export-and-patch.md#apply-translation-to-your-game). You can do this without Luna. |
| Read or edit one line at a time in a separate window | [Choose an overlay](#choose-an-overlay). You can navigate manually without Luna. |
| Follow the game automatically | [Connect Luna](#connect-a-local-luna-installation), then [test a captured line](#follow-captured-text). |
| Start the same game and overlay together next time | Test the connection first, then [create a launcher](#optional-one-click-luna-launcher). |

## Connect a local Luna installation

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
