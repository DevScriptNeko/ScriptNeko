# Translate dialogue on screen with OCR

**On Windows 10 or 11 x64**, draw a box around the dialogue and click the recognized line to translate it. You can start without a game profile. The overlay saves the original and your edits on this PC. Players see subtitles over their copy of the game. The game files stay untouched.

**Already have a patch?** [Play it with the standalone player](#play-a-translation). To test the editor first, [try a three-line recording](#try-a-recording-without-a-game).

## Start translating

1. On the Windows PC running ScriptNeko, sign in locally as an administrator. Choose **Projects → New project**. Enter a name, choose the source and target languages and go to **Game files**.
2. Select **Screen OCR → Open native overlay**. The first screen offers two ways to get text. Choose **Screen OCR** to read the picture. If LunaTranslator already has the text, [connect Luna](luna-and-overlay.md#record-directly-from-luna) instead.
3. Choose the **language on screen**. If it is missing, [add a reader or language](#choose-a-reader). Click **Select dialogue on screen**. Drag around just the words in a windowed or borderless game. Leave out names, portraits and animated markers.
4. Return to the game and let one full line appear. Click the line **in the overlay** and type your translation. Wait for **Saved** and press **Enter**. Hover over the translation to check the original. **Shift + Enter** inserts a line break.

ScriptNeko saves each confirmed line, even when you skip it. The recording contains only text you reach during play. Pause automatic dialogue advance while you type. Repeated originals share a translation. If **Compare** appears, check both readings before reusing an earlier translation. Declining keeps the new line untranslated.

### Add a choice area

If choices appear elsewhere, open **OCR → Add area** and draw another box in the same window. The overlay checks other areas after two empty reads. If the dialogue remains visible behind the menu, click **Next area**. For a single option, use **Read one choice from the screen**. Draw around just one answer.

Choose **Save layout**, give the game a name and confirm. One layout holds up to eight areas, your reader, language, Japanese filters, font and opacity. Next time, choose **Load saved areas → Preview in game**, click the game window and check each outline. Press **Enter** to accept. See [different resolutions and black bars](#remember-a-dialogue-area-for-a-game).

Moving or resizing the game ends the selection. Reading pauses while the game is in the background or the selection is covered. To finish reading the screen, choose **OCR → Stop continuous OCR**. If Luna is connected, it can still send lines. **Pause** in the Luna settings stops both sources.

### Find your saved lines

Open the gear menu and choose **Copy file path**. The editable file ends in `.ocr.json`. Use **Resume** to open it again. Changing the game window or switching named layouts in a session starts a separate recording and disconnects the previous Luna feed. The previous file stays on disk. With Luna alone, choose **New recording** before switching games.

To share subtitles, [choose an export](#translate-and-export). To review multiple lines with a teammate, [import your recording](#continue-in-scriptneko-and-share-a-zip) first.

## Try a recording without a game

1. [Download the Moon Archive recording](../examples/moon-archive.ocr.json). Save a copy in a writable folder. It contains three French lines and sample English translations.
2. In **ScriptNekoOCR.exe**, choose **Open recording** and select the copy. If the player opens, choose **Translate it myself** first. Open **My translations** to review the lines.
3. Find the line about the lighthouse. Change “the last star falls” to “the last star fades” and wait for **Saved**. Open the copy again to check that your words are still there.
4. Click **Export patch** to create a `.snocr` file. Keep the editable recording too. You can also [import it into the project editor](#continue-in-scriptneko-and-share-a-zip) and compare the two columns.

This file belongs to the recorder. The separate [Moon Archive JSON lesson](import-json.md) teaches how to map fields in a plain document.

## Choose a reader

If the original language already appears in the list, select it and try a line. **Windows OCR** uses the recognition languages installed on this PC. **Tesseract 5** is optional. The language list describes what the reader can recognize. You can type a translation in any language.

### Install Tesseract and add a language

1. Stop continuous OCR or pause the standalone recorder. Click **+ Add language**. If Tesseract is already installed, go to the list of models.
2. For a new installation, choose **Get installer**. To use a local copy, choose **From file** and select the [Tesseract 5.5.3 Windows x64 installer](https://github.com/tesseract-ocr/tesseract/releases/tag/5.5.3). ScriptNeko checks its size and SHA-256 before asking you to open it. Install for all users in the default Program Files folder. Windows may ask for administrator approval.
3. Select a language and click **Download and use**. For an existing model, choose **Use language**. In the shared overlay, click **Refresh readers** and check the language list.

**Working offline?** Bring the installer and the required `.traineddata` file from the [supported tessdata_fast revision](https://github.com/tesseract-ocr/tessdata_fast/tree/87416418657359cb625c412a48b6e1d6d41c29bd). Use **From file** in each window. The installer window expects an EXE. The model window expects the exact file for the selected language. ScriptNeko verifies both. Downloads contact GitHub. Recognition runs locally and sends no dialogue or images.

For the built-in Windows reader, choose **Windows languages**. In the language options, install optical character recognition if available. Some languages also need basic typing. Return and click **Refresh**.

### Read Japanese text

Choose the horizontal model for rows or the vertical model for columns. A **Japanese OCR bundle (.zip)** includes both models. Extract the whole ZIP and keep the `tessdata` folder beside the EXE. Install the Tesseract engine separately if needed.

Start with **Original**. If recognition misses strokes, try **Light letters** on a dark background or **Dark letters** on a light one. Turn on **Ignore furigana** if the small readings above a line or beside a column get mixed into the dialogue. Turn it off again if a name or a separate line disappears.

The recorder and player use .NET Framework 4.8. For reliable playback, tell players the original language, reader and filters you used. A different resolution is fine if the same words are recognized. Test a few lines after changing the game font or line wrapping.

## Use the standalone recorder

Choose **Download ScriptNeko OCR** on the **Screen OCR** tab if you want to record with a hotkey or work separately from the project editor. Open **ScriptNekoOCR.exe**. With a patch beside the EXE, the app opens in **Play with subtitles**. Choose **Translate it myself** for a separate recording. The patch stays unchanged.

In the standalone app, **More options** opens **Record**, **Translate** and **Player**. Click **Back** to return. The following keyboard shortcuts and caption controls belong to that app.

## Record the original lines

Opening the recorder again returns to the existing session. A standalone player from a different patch folder can open separately. Only one session can read a given game window at a time. Pause the current session before switching.

1. On the Game files step of **New project**, choose **Screen OCR**. Download the small EXE or the ZIP with Japanese models. Extract ZIPs to a separate folder outside the game.
2. Open **ScriptNekoOCR.exe** and check **Game language**. Starting capture creates a recording in `%LOCALAPPDATA%\ScriptNeko\OCR\Recordings` if none is open. Use **Open recording** to continue an existing file or **More options → New file** to choose a different location.
3. Put the game in windowed or borderless mode. Let the full line appear. Click **Select dialogue** and drag around the dialogue on one monitor. Esc cancels. Avoid animated indicators, portraits, names and interface controls. For a preview before starting, use **More options → Select region** instead, then **Start** when ready.
4. Return to the selected window. The shortcut **Ctrl + Alt + F8** starts or pauses if available. Only the selected screen rectangle is read while that window is active. If the window moves or resizes, select the area again. Keep other windows and notifications clear of it. Pause before showing private content.
5. Hold each completed line for two matching reads. The recorder saves each distinct original, including lines you skip. Instant text speed helps prevent partial lines. **Undo last** removes only the newest untranslated addition from this session. Start another file for a separate route or before reaching 100,000 unique lines or 32 MiB.

## Remember a dialogue area for a game

1. In **Record** or **Player**, pause and open **More options → Saved areas**. Name the game and click **Save layout**. This saves up to eight areas, the selected area, reader, language, filters, capture mode and caption and subtitle styles. **Area only** saves just the current rectangle.
2. Next time, open **Saved areas**, choose a name and click **Preview in game**. Click inside the game window. The outline scales relative to the inside of that window, excluding the borders and title bar.
3. If the aspect ratio changed, press **Space** to switch between a centered picture with black bars and one that fills the window. If the game moved its controls or the original window already contained bars, drag a new box around the text.
4. Press **Enter** to accept or **Esc** to cancel. Click **Start** when ready. A correction applies to this selection. To keep it, save it under the same name and confirm replacement.

Moving or resizing the game stops capture. Preview the layout again and
confirm every outline. In the standalone recorder a change of game window
starts a separate file. To continue a previous translation, select the
window and layout first, then choose **Resume**. Layouts stay on this PC
in `%LOCALAPPDATA%\ScriptNeko\OCR\games-v1.json`, alongside individual
areas in `regions-v1.json`. They contain no window identifiers, screenshots,
recording paths or captured text.

## Switch between dialogue and choices

When the same choice menu keeps appearing in a different place, keep both
areas. In **Record** or **Player**, leave the game active and press
**Ctrl + Alt + F5**. Draw a box around the new text in the same window.
The new box becomes active. **Ctrl + Alt + F10** cycles through the boxes
in the order you added them. With two boxes, press it once to return to
dialogue. You can also press **Ctrl + Alt + F5** and click a numbered box
to select it directly. **Esc** cancels.

If a shortcut is busy, restore the running OCR window and use **Add area**
or **Switch**. By default only the active box is read. In **Hotkey only**, press
**Ctrl + Alt + F7** to read it. You can keep up to eight boxes through
pause and resume. Selecting a new main area, moving or resizing the game,
or closing OCR clears this temporary list. To reuse an area another day,
choose **Save layout** before closing.

With two or more boxes, enable **Switch between dialogue and choices**
or select **Auto-switch areas** under **More options**. After two blank or
unusable reads the app checks the other selected boxes. Two matching reads
confirm a line. Single kanji take three. If the dialogue remains visible
behind a menu, switch manually with **Ctrl + Alt + F10**.
Use **Ctrl + Alt + F6** for punctuation, numbers or single letters the filter may skip.

## Capture one line or a menu choice

The same controls work in **Record** and **Player**. A recording saves the
original automatically. The player searches the patch without writing to it.

- **Automatic** waits for two identical reads. For slow text, choose **Hotkey
  only** before pressing **Start**. Wait until the whole line is visible and
  press **Ctrl + Alt + F7**. The reader scans the selected box once. You can
  use the same shortcut again for the next line. If another app has claimed
  the shortcut, release it or use **Automatic**.
- In either mode, press **Ctrl + Alt + F6** when a choice appears outside the
  dialogue box. Draw a rectangle around one option in the same game window.
  Press Esc to cancel. The original dialogue region stays selected. Repeat
  for each option. The game must regain focus after the selection. If the
  shortcut is unavailable, pause and use **Select region** instead.
- A manual subtitle appears for five seconds or until the next manual read,
  pause or loss of focus. In Automatic, regular playback resumes afterwards.
  The recorder shows a clickable line when there is room on screen.
  **Ctrl + Alt + F9** opens the last saved line, so wait for confirmation.

## Translate and export

| What do you need? | Choose | What you get |
| --- | --- | --- |
| Keep working on this translation | **Copy file path** in the shared overlay or **Copy path** in the recorder | The editable `.ocr.json` recording with originals and translations |
| Send subtitles to someone who has the player | **Export .snocr** in the overlay settings or **Export patch** in the recorder | A single `.snocr` file for **Player → Open patch** |
| Give a player the full package | [Import the recording and choose OCR player patch](#continue-in-scriptneko-and-share-a-zip) | A ZIP with the Windows player and `translation.snocr` |

### Continue in ScriptNeko and share a ZIP

1. Stop reading the screen and pause Luna if connected. Copy the path of the saved recording. On **Game files**, choose **Screen OCR** or **Luna**, click **Choose .ocr.json** and select that file.
2. Click **Next**. On **File formats**, click **Use OCR format**. Check that **ScriptNeko OCR v2** is selected. It reads originals and translations, including those from older recordings. Existing projects on v1 still read only the originals.
3. Finish the wizard. In the dialogue editor, compare the original with your translation and review any competing edits. Uploading to a shared server sends the text to that server. Editing there leaves your local recording unchanged.
4. Save the translations. Open **Download files → OCR player patch**. Only explicit, nonblank translations of OCR documents are included. Keep the ZIP intact. Tell the player which reader, language, filters and area to use.

The patch contains lookup keys derived from the originals and the actual translation text. Treat the text as shareable only if you have permission to distribute it. Keep your editable recording private.

### Edit in the standalone recorder

For the shared OCR and Luna overlay, follow [Start translating](#start-translating). The controls below are for **ScriptNekoOCR.exe**.

### Click a line while recording

When the original has been saved, it appears beside the selected area.
Move the pointer over the caption to hold the line in place. This also
keeps a temporary choice open. Move away to resume reading. A click places
the cursor where you clicked. Drag to select a fragment, or press **Ctrl + A**
to select the entire caption. The original stays unchanged in the recording. Hover over
the translated caption to read the original. Simply opening the field
never counts as translating a line.

Hover over the caption to reveal its **header**. Drag the header to move
the caption, even while typing. A thin outline marks the area OCR reads
until you release the mouse. Dragging the text still selects words. The
header slides away when you move the pointer off the caption.

Use the header arrows to revisit recent lines, including repetitions.
Return to the newest one to continue. If **Compare** appears, the new
reading looks like a recently translated line. Check both originals before
accepting. Declining leaves the new line untranslated. The player still
requires exact lookup keys.

Click **Style** to preview a font, size, colour scheme and opacity.
For a subtle tint with crisp letters, set **Window** and **Text** to 100%
and **Background** to 34%. Window and Background multiply together. Text
changes independently. You can also right-click a caption before editing
or press **Ctrl + ,** while typing.

Click **Apply** to keep these settings on this PC. The preview and editor
share a position relative to the available screen space. Select **Restore
automatic placement** to let the recorder place the caption again. You can
also open **More options → Appearance** before recording. These preferences
stay out of recordings and patches. Player has its own subtitle settings.

Changes save as you type. **Enter**, **Ctrl + Enter** or **Done** finishes
editing. **Shift + Enter** adds a line break. **Esc** also leaves the editor
and keeps saved edits. To remove a translation, clear the field. The next
time the same text appears, the overlay shows your saved translation.
Click it to revise it. Recording waits while you type and resumes when the
selected window is active again. Pause auto-advance in the game to avoid
skipping dialogue.

If there is no space beside the region, press **Ctrl + Alt + F9** or open
**More options → Translate**. On a write error the recorder pauses and opens that editor
with your draft. Choose **Save copy** to keep it without overwriting another
writer’s changes. In **Player**, subtitles always pass clicks through to the game.

### Work in the OCR window

Open **Translate** or press **Ctrl + Alt + F9** while recording if the shortcut is available. The upper field shows the original. Type below it. Each edit, including an unfinished translation, is saved locally in the same **.ocr.json** file. **Saved** confirms the write. Clearing the translation keeps the original. Each field can hold up to 16 KiB of UTF-8 text. **Copy path** copies the location of your recording.

During recording, **Ctrl + Enter** minimizes the editor so you can return to the game. Reading pauses while the selected window is inactive. New captures never replace a line you are editing. Use **Current line** to jump to the last recognized text, or move through history using the line number, **Previous**, **Next** and **Next untranslated**. After pausing, **Ctrl + Enter** advances one line.

If you see **Not saved**, keep the window open. Fix the issue and retry or choose **Save copy** to keep your version in a new file. That copy contains the lines from your session, without changes from another program. Avoid editing one recording in two windows.

**Export patch** writes a single **.snocr** file for **Player → Open patch**. Check unfinished lines first. All nonblank translations are included. Keep the recording private when sharing a patch. **Player** only looks up subtitles and never adds lines to a recording.

## Play a translation

1. Extract the entire player ZIP. Open **ScriptNekoOCR.exe** beside **translation.snocr**. If you have only a `.snocr` file, open it in **More options → Player → Open patch**.
2. Check **Game language**. Choose the original language on screen. Use [the same reader and filters](#choose-a-reader) as the translator.
3. Click **Select dialogue** and drag around the dialogue. Return to the game. The player shows a matching subtitle above or below the selection. Hover over the translation to see the recognized original. Clicks pass through to the game.

The player runs without a ScriptNeko server, LunaTranslator or a translation service. It never writes to the patch or records new lines.

### Check a missing subtitle

Only exact matches after whitespace normalization are displayed. Changing the region, font or line breaks can change recognition. Unrecognized or missing lines clear the previous subtitle. Repeated identical text has one translation across the patch. Resolve conflicting translations before exporting. This version does not infer a speaker, recover unvisited branches, draw over exclusive full-screen games or split multi-choice menus into separate options. Long translations need enough space beside the selection.

Pause and open **More options → View & history**. Adjust the font size, colour, opacity of the whole subtitle and preferred position. Turn on **Show the original too** to see the recognized text, including missed matches. A long line may leave room for the translation alone. **Apply for session** is temporary. **Save on this PC** keeps your preferences locally.

If a subtitle is missing, pause and choose **Check last OCR** for the most recent complete read. **View & history** shows up to 64 recent matches and misses, newest first. Identical consecutive reads appear once. History stays in memory and clears when you open a patch or close the player. Check the engine, language, selection, names and punctuation. The player never guesses the closest translation.

When exporting from Luna, the recorder or a project, ScriptNeko keeps original lookup keys and adds the screen form when the reader closes spaces around Japanese and other CJK characters. Latin word boundaries stay intact. The key count can exceed the number of translations. A patch holds up to 100,000 keys and 32 MiB. If two recorded lines collapse to one screen form, give them the same translation or leave both blank. The exporter cannot check lines you never recorded. Old patches still open. Re-export the recording to gain the extra keys and conflict check.
