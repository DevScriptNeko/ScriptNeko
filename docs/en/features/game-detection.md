# Scan a game without a profile

If a game is missing from the [compatibility list](../getting-started/game-compatibility.md), you can still try its files. The experimental scan checks whether ScriptNeko can read, edit and rebuild text from your installation. It runs locally on Windows, works offline and leaves the original files untouched.

If the wizard already shows **Verified files** for the right edition, use the [matched profile](../getting-started/first-translation.md#check-the-files) for its tested content. For a switchable Ren’Py translation, [check the add-on requirements](export-and-patch.md#add-a-language-in-renpy) before importing.

## Scan your game

1. Close the game. Open ScriptNeko locally on the **Windows PC with the game installed** and sign in as an administrator. The local scan is unavailable over a shared project link.
2. Choose **Projects → New project**. Name the project, set **Source language** to the language of the lines you want to read and choose your **Target language**. Choose **Manually → Next**.
3. On **Game files**, use one of the two buttons below. For a folder, select the directory containing the game executable. Keep the original subfolders, language files and patches together.

| Where is the game? | Which button should I use? |
| --- | --- |
| Listed under **Installed games** | Select the title. If the edition check fails or remains ambiguous, click **Try VN formats · Experimental** below the results. |
| In a folder on this PC | Select **Game folder or files → Scan VN folder · Experimental**. For Ren’Py, choose the parent of `game` and `renpy`. |

Large archives can take several minutes. Leave room for a temporary copy of the largest archive and for the imported project. For common layouts, the scanner can find a single installation up to three folders below your selection. If it finds several, select one game directly.

## Read the scan results

Look for **Use detected files**. If it appears, check the line count and warnings before choosing it. A scan can find just the menus or part of a story. A successful result stays **Unverified** and applies to this installation and language pair only.

| Result | What to check |
| --- | --- |
| **Lines** | Editable text entries can include choices and labels. If you see **Only interface text was verified**, the story is unavailable. |
| **With speaker** | Counts entries linked to speakers in the files. A dynamic or conflicting definition can leave a line unassigned or unavailable. |
| **Images** | Only recognized artwork is counted. Some files hold multiple editable frames. Images alone cannot start a project through this scan. |
| **Skipped** | Counts issues encountered during this check. There may be more missing content in files the reader could not interpret. |
| **Possible engines** | File clues help identify the format. A matching extension alone cannot establish that the text can be written back. |
| **Loose fonts** | Shows how many separate TTF or OTF files contain the sample characters. The game may use a different font. |

For a supported archive, ScriptNeko checks that an unchanged export matches the original byte for byte. It then tries sample edits in temporary storage and reads the rebuilt archive again. It checks the changes and the other entries without starting the game. Font rendering, loading order and player patch installation still need testing in your edition.

## Import and test one line

1. Click **Use detected files**. This enables the required bundled engine. Review [which resources to import](../getting-started/first-project.md#choose-what-to-import) and choose **Next**. The scan itself does not start the import.
2. [Finish setup](../getting-started/first-project.md#set-up-the-project) and open the project. Find a line you recognize from an early scene. Check its language and speaker.
3. Translate that line, keep any control tags and include characters you expect to need. Wait for **Saved!**. Choose [Download files → Game files (original format)](export-and-patch.md#download-files).
4. Try the output on a separate copy of the same edition. Check that the right line appears, the characters display correctly and the next choice still works. If you need artwork, test a small edit before redrawing the whole interface.

Scan again if you change the language pair or update the game. The project keeps the detected settings locally. The scan leaves the public compatibility list unchanged.

## When the story is missing

| What you see | Next step |
| --- | --- |
| **Possible source languages** | Choose the track and click **Rescan using this source language**. This changes the source and keeps your target. Select the same folder again if prompted. |
| Several game folders or conflicting versions | Select one complete installation. Keep your mods and backups separate from the test copy. |
| **Duplicate names in archives** | Two files claim the same path. If the reader cannot establish which one wins, it may leave both out. Check the remaining text and artwork. |
| The test translation cannot be stored | Check your target language. Older encodings such as CP932 may accept Japanese but reject Polish. See [Unicode for KiriKiri](#check-an-xp3-archive) for the formats that offer it. |
| **A file failed the export and reimport check** | Check the edition and restore any incomplete source files from a known good copy. Preserve existing work before trying another import. |
| No compatible dialogue or only artwork | Check whether your edition has a [dedicated profile](../getting-started/game-compatibility.md). If you have separate dialogue documents, use [Files or ZIP](../getting-started/first-project.md#choose-files-or-a-zip). |

**Still no story?** Return to **Game files**. On Windows, choose [Screen OCR](screen-ocr.md) to draw a box around visible dialogue, or [Luna](luna-and-overlay.md#record-directly-from-luna) if LunaTranslator already captures the lines. Open the native overlay, click a line and type your translation.

Both routes save a local `.ocr.json` recording. You can [share a subtitle patch](screen-ocr.md#translate-and-export) for the lines you encountered. The game files stay unchanged.

## Formats the scanner can try

| Family | What the scan can try |
| --- | --- |
| Ren’Py | Selected loose scripts and images, and supported RPA 3 archives. Compiled scripts require a recognized runtime and script format. |
| KiriKiri | Supported XP3 archives with KAG scripts and selected PNG, JPEG, BMP or TLG5 images. Some exact editions also support multilingual SCN scripts, JPEG, TLG6 or layered artwork. Choose the source language before scanning multilingual games. |
| ONScripter and PONScripter | Selected `0.utf` scripts, or a single plain `0.txt` using backtick text and Windows code page 932. Keep matching NSA or SAR archives beside the script. Select the unpacked folder. |
| Tyrano on Electron | A narrow packed `resources/app.asar` format on Electron 7.1.2 with an explicit English script track. |
| BGI, Entis and Artemis | Selected ARC20 archives with DSC1 scripts, NOA with XScript, and standalone plain PF6 archives with English AST fields. |
| NekoNovel and Circus | Selected NKPACK script and image pairs or loose MES scripts and CRX images. Dynamic character names can limit which lines are available. |
| HuneX | The Japanese CTD text table in a recognized four-language HFA archive. |
| RPG Maker | Selected MV/MZ event lists in plain JSON and some XP translations in a `lang.dat` ZIP. |
| Amaterasu | Selected SCR text and GRP images inside the [separate data.ami archive](#muv-luv-and-amaterasu). |
| Other bundled formats | The scanner can try additional layouts, including NSP script sets, linked GameMaker strings, STSC in PCK archives, IGA archives and loose GMD files. Each requires a successful file check. |

### Games with several languages

Select the language you want to translate **from**. For example, a folder with separate English and Korean STSC scripts will use only the selected track. Empty translation templates and compiled language packs can appear in the list even when the scanner cannot edit them.

For plain Ponscripter scripts with separate Japanese and English chapters, choose the source language before scanning. Only confirmed chapter ranges are imported. Shared menus, uncertain commands and lines tied to text measurements are skipped. The existing language options stay unchanged.

For Ren’Py, the scanner can check loose `game/tl/<language>/` scripts with matching translation blocks and some paired language files. If the track is unavailable, choose **Rescan the base script** when offered. This preserves both language settings. Check the first few lines because the base script may be in a different language. For a new [language switch in Preferences](export-and-patch.md#add-a-language-in-renpy), use the original loose base scripts.

### Muv-Luv and Amaterasu

The checked Steam edition of **Muv-Luv** (App ID 802880, build 10364493) keeps its scenario in RIO archives. ScriptNeko can identify this layout. Neither a manual file selection nor the Director’s Cut patch makes those lines available. The DVD’s RIO archives are also unsupported.

If you have the original Amaterasu patch for the corresponding DVD edition, scan the folder containing its separate `data.ami`. Only this archive is checked. Keep it separate from other installations. For Polish or Turkish, a failed encoding test may offer **Rescan with Neko Latin Bridge v1**. This option needs a matching font and the original `data.ami`. In-game display remains unverified.

## Check an XP3 archive

KiriKiri games can store dialogue, artwork and later changes in separate XP3 files. Scan the complete installation. If the scanner cannot read a patch index, it stops because the patch might replace older text or artwork. Removing the patch could give you outdated lines.

| Scan message | What it means |
| --- | --- |
| **Detected XP3 index** or a valid standard notice | The reader recognized part of the archive structure. Include the index label, edition and language when reporting a problem. Keep the game files private. |
| A protected entry was skipped | The reader could not verify a supported layout. A flag or notice alone does not establish whether the contents are encrypted. |
| File size, name or checksum warning | The reader cannot safely reconstruct a file or confirm its contents. Keep the archive intact. |
| Missing header or a file starting with zero bytes | Check the download and verify the installation through the store before scanning again. |

Some XP3 archives mark individual files as protected. The general scan requires each marked file to already read as a supported KAG script, PNG or TLG5 image and pass the integrity checks. For a few exact editions, the scanner can also recognize an entire known archive and offer specific readable files while preserving everything else. ScriptNeko keeps the flags on export. It skips unrecognized layouts and does not decrypt files or apply game-specific filters.

If the first record is a known authoring notice, the scanner keeps it intact and checks the rest of the archive. A standard **File** directory can pass if the files, unchanged export and trial edit all check out. The scanner can identify **Hxv4**, **hnfn**, **sen:**, **yuzu** and **eliF** directories for troubleshooting. It cannot yet rebuild those layouts.

The reader accepts some layouts with an extra UTF-16 terminator after each filename. It also recognizes a consistent eight-byte time field with or without that terminator. A recognized layout still needs a successful file check.

If the wizard offers **Rescan with Unicode** for a CP932 scenario, it lets the writer switch that script to UTF-16LE with a BOM when a translation needs characters outside CP932. Unchanged files keep their original bytes. Test a short translation in your copy of the game before committing to a full project. An engine build may still expect a different encoding or lack the right font.

Try a small artwork change before redrawing a whole interface. JPEG compression can change colors and edges. For supported XP3 images, select the uploaded draft and choose **Preview in game format**. Compare both images, confirm the preview and choose **Save compatible draft**. Submit the new draft for review and approve that version before exporting. If the preview is unavailable and export rejects the edit, revert that image and export the other changes.

## Notes for specific KiriKiri editions

### The House in Fata Morgana and Hashihime

For **The House in Fata Morgana**, **A Requiem for Innocence** and **Hashihime of the Old Book Town**, select the folder with the full set of original XP3 files. Choose one of the source languages reported by the scanner. It reads story text from that language and artwork from the selected and shared archives. Files with unresolved path conflicts stay out of the project. Keep the originals for future exports. A different edition or an extra patch archive can prevent detection.

Both Fata Morgana titles also include editable window titles, separate history entries, a hint for closing the history window, and menu button descriptions.

- Keep descriptions on one line and avoid control characters, brackets and double quotes. The French archive of the first game uses English for these descriptions.
- Centered captions appear without a speaker in all eight tested languages for the first game and all five for Requiem. A history entry appears only when the game records it.
- When the game refers to an image by name alone, the scanner can include the confirmed language-specific copy and leave the shared image unchanged.

### Kunado Chronicles

For the recognized edition of **Kunado Chronicles**, select English, Simplified Chinese or Traditional Chinese as the source language. The scanner checks the exact files for this edition before offering a project. It cannot confirm Japanese dialogue for this installation. Choose **Rescan language menu** to edit the five labels shared by all three language options. Changing these labels keeps the original language choices.

### Seven Days and The Chrono Jotter

For **Seven Days**, choose Japanese or English. The scanner follows the language branches and uses speaker labels present in the script. Japanese choice labels also act as history keys. To translate the buttons separately from a source checkout, use `python tools/xp3_seven_choices.py --help`. The optional tool keeps the history keys in Japanese. It requires explicit permission to change two button drawing expressions in the exported copy. Keep the ordinary project export for further editing.

For the recognized edition of **The Chrono Jotter**, choose English. Mixed-language files that the scanner cannot reliably separate are skipped. A successful export test checks file contents. Test your fonts, line breaks and in-game display separately.

### WORLD END ECONOMiCA episode.03

For the original English KiriKiri edition of **WORLD END ECONOMiCA episode.03**, choose English. The scanner checks the story, Tips, 14 menu labels and artwork, and keeps the movie intact. To also edit the 35 track titles, choose **Rescan music titles** before creating the project. Most titles are in Japanese. These are music metadata and their in-game display is unverified. Keep menu labels and track titles on a single line. The HD edition uses a different engine.

### The Princess, the Stray Cat, and Matters of the Heart

For **The Princess, the Stray Cat, and Matters of the Heart**, select Japanese, English, Simplified Chinese or Traditional Chinese. Pauses can split a line into several editable segments. One script without language branches and a tall JPEG stay outside the editor. Shared PIMG layers are read-only. TLG6 previews show each image separately. The original positioning and image links stay in the file. The game ships with separate signature files. Check the exported files on a copy before sharing a patch.

### Marco & The Galaxy Dragon

For **Marco & The Galaxy Dragon**, choose the full installation and the language you want to translate from. The tested edition includes Japanese, English, Simplified Chinese, Traditional Chinese and French in the updated scripts. Four French lines have no source text. The wizard leaves these out. One Japanese line exposes only the part after the pronunciation guides.

You can edit independent PIMG layers. Shared images, empty placeholders, some large images and conflicting paths stay outside the project. JPEG edits use lossy compression and preserve the original metadata. ScriptNeko can reopen the exported archives. The game ships with separate signature files, and in-game loading is unconfirmed. Keep exports separate from the installation.

To reopen a mixed **Marco** export, make a working copy of the complete XP3 set. Replace the matching archives in that copy with your ScriptNeko exports. Keep every filename and select the original language track. You can also reopen an exported `patch.xp3` on its own.

Changes to shared artwork can affect more than one language. Keep the original project for further work. A first export can be too large for a new scan. For reimport, keep `patch.xp3` within 256 MiB. Each edited art archive must stay within 1,952 MiB and grow by no more than 1 GiB, including its new index.

**Advanced PNG review from a source checkout.** Two PNGs share a path and differ in parts of the image. The scanner omits both. Leave this review until the end. You cannot reopen the two resulting archives in the wizard as a normal edit.

1. Use separate absolute paths for the game, output, edited PNGs and any previous export. Create an empty output folder outside the game, then run `python tools/xp3_marco_pair.py GAME OUTPUT`.
2. Copy the two PNGs to a separate edits folder. Keep only `evimage.png` and `patch.png` there. Change only pixels that match across both images.
3. Run `python tools/xp3_marco_pair.py GAME OUTPUT --edits EDITS` to rebuild from the originals. To keep an earlier export, append `--exported EXPORT --language en`, replacing `en` with the source language of that export. The export directory needs both `patch.xp3` and `evimage.xp3`.
4. Review both output files before using them.

### Prepare older KAG releases from packages

For **io [ChristmasEve]**, **Collage**, **Midsummer Haze**, **Soremata** and **Summer Cicadas Girl**, the source checkout includes a preparation tool. It reads packages as data without launching them. NSIS packages require a trusted local 7-Zip installation on Windows.

From the project root, run `python tools/prepare_kag_archive.py PACKAGE NEW_FOLDER --pair` when both archives are in one package. For separate packages, add the path to the English patch package after `--pair`.

Choose English and scan the new folder. You get the English patch text and artwork plus base images with distinct names. The export contains two XP3 files. It does not rewrite an executable with embedded data. To translate the original Japanese text instead, prepare a separate folder with `--part data`. Keep keyboard shortcuts in labels that use an ampersand. For example, `&Menu` can become `&Options`. Avoid assigning the same shortcut twice in one menu.

| Title | Additional text in a fresh scan |
| --- | --- |
| io [ChristmasEve] | Two link hints in each language and three Japanese readings |
| Midsummer Haze | Save and load prompts, plus speaker labels for dialogue split by timed commands |
| True Remembrance | Controls from seven menu scripts and one initialization file |
| Summer Cicadas Girl | Four pairs of base text and readings, plus three ending titles in an English scan |

Older projects keep the fields they originally imported.

### Reopen an edited KAG release

A fresh project treats existing translations as source text. Keep the original project for its history. Choose the original language slot even if the current text is already translated.

**Single archive.** Reopen an edited XP3 from the [five package releases](#prepare-older-kag-releases-from-packages) or English True Remembrance. For Soremata you can reopen the English patch alone, and for Summer Cicadas Girl you can reopen the Japanese base alone. Keep the entire exported file, including the original data inside it. Put the archive in its own folder and keep its original name. ScriptNeko checks scenario structure, speaker labels, artwork and other files.

**A pair of archives.** For the same five package releases, put only the matching `data.xp3` and `patch.xp3` in a new folder and choose **English** as the source. Either file or both may contain edits made in the joint project.

Keep Japanese scripts and any base images covered by the patch unchanged. If either file fails validation, the scanner rejects the whole pair. In Soremata and Summer Cicadas Girl, keep the full archive from the paired export, including the original data inside it. A shortened or repacked copy may fail validation.
