# Create and import a project

Choose a route by what you have. Start on **Projects → New project**. You can try your first line before deciding whether to [apply the translation](../features/export-and-patch.md#apply-translation-to-your-game).

| Source | Start here | What happens next |
| --- | --- | --- |
| Steam, GOG or Epic installation on this Windows PC | [Installed games](#check-the-detected-game) | Select your title. A match can start the import immediately. |
| A standalone game, trial or a game missing from the list | [Game folder](#choose-a-game-folder) | Choose the installation once and wait for recognition. |
| A game without a matching profile | [Experimental scan](../features/game-detection.md) | Check which files you can edit and export from this installation. |
| Documents, a spreadsheet, images or an archive of loose files | [Files or ZIP](#choose-files-or-a-zip) | Import the documents and choose a text format if prompted. |
| Dialogue visible in a Windows game without a supported file format | [Screen OCR](../features/screen-ocr.md) | Record lines from a selected region, translate them and export a subtitle player. |
| Original lines already available in LunaTranslator | [Luna](../features/luna-and-overlay.md#record-directly-from-luna) | Connect the native overlay, click a line to translate it and import the saved recording. |

**Already started?** [Resume a draft](#resume-a-draft). To open an existing editable project ZIP, choose [Import project](../features/export-and-patch.md#portable-project-packages) on **Projects**. A [teammate’s invitation](shared-project.md) opens their project. A ZIP with ScriptNekoPatcher.exe is a [player patch](../features/export-and-patch.md#install-a-player-patch).

## Choose the right source

1. Sign in as an administrator. On **Projects**, choose **New project** or **Create first project**.
2. Enter a unique name. In **Source language**, search for the language actually used in the original dialogue. Choose the language you will write in under **Target language**. A different pair needs a separate project once dialogues have been imported.
3. Choose **Manually** for a first translation or [set up optional AI assistance](#choose-the-automation-level). Select **Next**. On **Game files**, use the matching route below.

## Check the detected game

On a direct local connection to the Windows host, **Installed games** lists the Steam, GOG and Epic installations it could read. Search by title, filter by store and use **Show more** if available. To refresh, choose **Scan again**. If the scan skipped entries, open **Library scan notes**. A remote browser can still use the manual panel to select files on its own device.

Read these indicators separately.

- **Possible recipes** lists candidates. Filenames alone cannot confirm the edition. Expand **Other games** to see additional installations and incomplete checks.
- **Profile · Full** covers dialogue, graphics and source-based speaker links on a tested Steam edition. **Partial** means a smaller confirmed scope. The [compatibility list](game-compatibility.md) shows editions with confirmed coverage and their video preview ratings. For any other title, select the [original folder](#choose-a-game-folder) to check which resources the wizard recognizes.
- **Verified files** confirms a match for the files on this computer. An update or mod can change this result.

Review your language and content choices before selecting the game. A confirmed selection can start importing immediately. If the wizard remains on **Game files**, check the edition, language and video options, then choose **Next**. For several matches, use **Choose this edition** beside the correct one. If the selection expires or the installation changes, scan again.

After import, [finish setup](#set-up-the-project). For a complete walkthrough from choosing a Steam game to testing your first translation, see [Translate a game from your Steam library](first-translation.md).

## Try a visual novel without a game profile

If **Installed games** cannot confirm your edition, choose **Try VN formats · Experimental** below the results. For a folder, select **Game folder or files → Scan VN folder · Experimental** on the Windows PC running ScriptNeko. Select one installation and keep its subfolders and patches together.

Read the [scan results](../features/game-detection.md#read-the-scan-results) before you choose **Use detected files**. Check the counts and warnings, then choose **Next** to import. This check applies to your files and language pair. The wizard labels the result **Unverified**.

If you cannot import the story, [capture visible lines with Screen OCR](../features/screen-ocr.md) or [record dialogue from Luna](../features/luna-and-overlay.md#record-directly-from-luna). Both let you translate in the overlay and save your work for a subtitle patch.

## Choose a game folder

Choose this for a standalone release or a game missing from the library. The illustrations use **Harbor Lights**, a fictional French demo with two required archives. Your edition will show its own title, filenames and counts.

1. Choose **Game folder or files → Game folder**. Select **one installation**, usually the folder with the game executable and its data folders. Keep the original subfolders intact. Avoid selecting an entire games library, a backup collection or an unpacked script directory.
2. Let **Reading folder** and **Checking fingerprints** finish. The check compares file contents with known editions. Large archives can take time. Choosing a folder in the browser does not give the app permission to write to the installed game.
3. Look for **Recognized** with the correct title and required file count. On an exact match, ScriptNeko can enable the required bundled plugins and supply the formats for you. It takes the files listed by the profile. Unrelated documents such as a license text are outside the native import.
4. Review the languages and [content selection](#choose-what-to-import). A profile with one source language can fill it in. Confirm the target before choosing **Next**.
5. The wizard advances to the next applicable step after import. A confirmed game with its own formats skips **File formats**. Continue to [Set up the project](#set-up-the-project). For problems, [match the warning](#resolve-a-folder-warning) or [check progress](#progress-cancellation-and-failures).

## Choose what to import

Keep at least one source of dialogue or graphics. Before submission you can clear optional categories. A recognized game keeps your choices where supported. If none are available, review the supported categories that the wizard selected.

| Category | Check before continuing |
| --- | --- |
| **Dialogues** | The source language matches the original text. The profile can require a specific language. |
| **Graphics** | Check for a warning about skipped images. Images outside the profile will be absent from the patch. |
| **Videos** | Select available clips for subtitle work. A video alone cannot create a project. |

The numbers count source files. A single archive containing dialogue and artwork can count once under both headings. Check the actual lines or pictures in the editor after creation.

For manual input, add MP4, WebM, MKV or OGV files alongside your sources, inside the folder or in a ZIP. ScriptNeko keeps the videos in this browser. Installed games can also offer verified Steam clips. If browser storage fails after project creation, open the original files from [Videos](../features/videos.md) in the existing project.

## Set up the project

For a first manual project, you can leave **Glossary** empty and skip optional details. On **Access and creation**, check the file count and language pair, leave **Private** selected and choose **Create project → Open project**. [Translate one line](first-translation.md#translate-your-first-line), then [test it in the game](first-translation.md#play-the-translated-scene) or [build a patch](../features/export-and-patch.md#create-a-patch-for-players). For loose documents, [check the exported copy](../features/export-and-patch.md#check-a-download).

### Follow your chosen workflow

After the files are ready, follow the step names. The numbers change with the selected workflow and available content.

| Workflow | Remaining steps |
| --- | --- |
| Manually | Glossary → Game information → Character links → Access and creation |
| Assisted | Game information → Translation instructions → AI setup → Characters → Character links → Glossary → Access and creation |
| Madman | AI setup and plan → Access and creation |

**Game information** appears when an enabled plugin provides it. **Character links** appears when dialogue and characters are available. Graphics-only projects skip character setup and file formats.

### Add a glossary or cast

You can leave these lists empty. Choose **Add term** for an original expression and its translation. In **Characters**, use **Add character** for a name, grammar hint and speaking style.

**Import CSV** adds entries to the list. Use a UTF-8 export from [Glossary or Characters](../features/terminology-and-context.md). The glossary uses original term and translation. Character rows contain name, gender hint (`M`, `F` or `N`) and description. Review the resulting count and use search to check a familiar entry. If a row is rejected, correct the source and retry. Each collection supports up to 10,000 entries and 4 MiB.

### Configure assisted translation

- Leave **Translation instructions** blank to inherit the global default project prompt. If that is empty, the built-in prompt applies. You can also choose a preset or describe the game's style.
- In **AI setup**, a blank provider uses the global default when you request translation. Use **Configure providers and API keys** to choose a model and set credentials.
- In **Characters**, an administrator can use **Check characters** and **Start checking** to review up to 30 sampled lines per character. Check the [costs and grammar hints](../features/terminology-and-context.md#check-grammar-hints-with-ai) before starting. Review each suggestion before applying it to the draft.

### Connect characters and choose access

On **Character links**, select a character and a speaker label. Several labels can belong to one character. **Match by name** connects unambiguous exact matches. **Suggest automatically** lets you review similar names. Deselect incorrect proposals before **Apply selected**. Disconnect a wrong link, then select its replacement.

Leave uncertain speakers unlinked. A line with no speaker field does not automatically belong to the narrator. After a format change, choose **Read speakers again**. Review any files that could not be parsed before acknowledging the warning.

On **Access and creation**, check the file counts, language pair and project access.

- **Private** allows server administrators only.
- **Selected people** opens a list of accounts. Search, select each person, assign at least one [project role](../administration/users-and-sharing.md#give-access-deliberately) and choose **Apply**. **Create and select** creates a server account immediately. Access starts when you finish the project. If account creation is uncertain, use **Refresh accounts** and check for the name before trying again.
- **People with the link** creates a private dialogue editing link for 7, 30 or 90 days. Anyone with the link can edit dialogues until expiry or revocation. For access outside your network, follow the [Cloudflare steps below](#invite-translators-through-cloudflare).

Choose **Create project**, then **Open project**. A Madman plan uses **Create and run plan** after your approval. If creation stops after saving the configuration, check the message and select **Retry creation** to finish the same project.

## Choose files or a ZIP

This route is for loose documents and images. A game with its own archives normally belongs under [Game folder](#choose-a-game-folder).

1. Choose **Game folder or files → Files or ZIP**. Pick individual files together or select **one ZIP** by itself. To keep the layout of a folder full of documents, use **Game folder** instead and continue with standard import.
2. Check the number of selected sources and any skipped files. Add videos alongside your documents or images if needed. Click **Next**.
3. At **File formats**, [choose or create a format](#when-the-wizard-asks-for-a-format). For an example you can follow from start to finish, [practice with Moon Archive](../features/import-json.md).

You can also drop one folder, one ZIP or a group of files into the manual panel. Switching source panels keeps the current selection. Use **Clear selection** to replace it before submitting. If your browser has no folder picker, use another browser with directory selection or select individual files where the profile allows it.

The ordinary upload limit is 5,000 selected files totaling 63 MiB. One ZIP can be up to 63 MiB before extraction. Large game archives need a matching native profile. Video files have [separate requirements](../features/videos.md).

## When the wizard asks for a format

**Upload complete** means the project received files. A format tells ScriptNeko which fields to read as dialogue and where to write translations.

1. If your files are loose documents, select a saved format for each applicable file type. If the list is empty, the main button changes to **Create format from file**. If the list contains only unrelated formats, look for the same action beside the upload summary.
2. Choose a representative uploaded document and select **Load**. [Map and validate the fields](../features/formats-and-recipes.md#create-a-text-recipe). Confirm a few real lines, their IDs and the translation destination. Save the format.
3. Back in the wizard, check that the correct format is selected and choose **Next**. [Practice with a small file](../features/import-json.md) if you are unsure which fields to use.

If you expected a recognized game and only see incidental text files, stop here. Check the original [game folder](#choose-a-game-folder) and edition. Uploaded sources can already be bound to this draft. Leave it intact until you know which files it contains.

## Structured text and spreadsheets

Recipes map source text, target text, speaker, gender, keys and context to the
actual file structure. JSON arrays, nested objects and mixed records can require
different recipes. A universal regular expression cannot safely interpret all
JSON or preserve its structure.

Use the recipe preview to confirm selected records, ignored metadata, identifiers
and target fields. For spreadsheets, check sheet and column mappings. Keep a
small original sample and verify an unchanged export before importing a corpus.
Unknown or ambiguous formats should be rejected or configured, never guessed.

## Resolve a folder warning

| What you see | Next step |
| --- | --- |
| Several matches | Compare the edition, store, language and supported content. Choose the matching edition shown below the message. |
| Multiple game folders | Select **Choose folder** and pick one installation without its copies. |
| Missing file or mismatched file | Check the named file and the selected folder level. Compare with clean files from the same build. Keep your modified copy separately. |
| A plugin cannot be enabled | A manually disabled plugin stays disabled. Review [Plugins](../administration/plugins.md#check-a-game-edition), enable the matching dependency if appropriate, then select the folder again. |
| Read-only profile or import unavailable | This import needs support for both reading and rebuilding the files. Check the installed profile and codec versions. |
| No matching edition | On the Windows host, [scan this installation for known formats](../features/game-detection.md#scan-your-game). A successful scan covers only the files and languages it checked. |
| Standard import offered | For ordinary text or images, continue with [file formats](#when-the-wizard-asks-for-a-format). For an installed game, make sure the selection contains the actual game resources before continuing. |

### Choose an edition in Expert mode

Use **Expert mode** when the suggested edition is ambiguous or a profile must be selected manually. Enable **Use a game profile**, search by game, engine or store, and select **Game / edition**. Compare the required paths and source language. When asked, choose the root folder or supply each required file. If two archives share a filename, use their individual selectors to match the paths.

A tentative match still needs your decision. If the required files differ, choosing a similar name cannot make them compatible. See [Game compatibility](game-compatibility.md) for exceptions and editions requiring extra setup.

## Progress, cancellation and failures

During a native import, read the current stage above the progress bar. You may see upload, checksum verification, extraction, preservation of originals and saving. The percentage can restart when the stage changes. Large archives can take time even if you selected only a few resources.

- To stop a running import, choose **Cancel import** and wait for confirmation. **Close** can leave the operation running. If confirmation is lost, use **Retry cancellation**. The final save can finish before cancellation takes effect.
- If the connection drops, [resume the same draft](#resume-a-draft). An uploaded archive may already be on the server. Select the same original files again only if requested. Keep the languages and content selection unchanged.
- For an interrupted upload of ordinary files or a ZIP, reselect the identical files and use **Next**. A locked name or folder helps keep the retry attached to the original project.
- If an import has definitively failed, check the named cause. Use **Start a new import** only when offered and after fixing it. For an exFAT project-data warning, check ScriptNeko's [data directory](installation.md#keep-data-separate-from-application-files) and use a supported filesystem such as NTFS or ext4.

## Resume a draft

On **Projects**, select **Drafts**. Check the title and click **Resume**. The button’s tooltip says **Finish creating in the wizard**. You might also see a **Resume** prompt when reopening the wizard. Use the same account and browser for local work. A server draft can be available even when the browser no longer has the local draft.

If a different tab changed the draft, reopen it to read the saved version. If the browser cannot save it, check site storage and use localhost or HTTPS with a browser that supports Web Locks. **Recover text from an old draft** copies text into a new draft. You must select the files again. The old draft is retained.

**Delete draft** can remove uploaded files from disk. Use it only to abandon work you no longer need. A failed or slow import alone is not a reason to delete the draft.

## Find a project later

[Manage projects](../features/projects.md) shows how to reopen a project, read its progress bars, find remaining work and check what you are deleting. From your project, choose the [dialogue editor](../features/dialogue-editor.md), [Graphics](../features/graphics.md) or [Videos](../features/videos.md).

## Choose the automation level

On **Basics**, choose **Manually** to start without AI. **With AI assistance** offers two workflows.

| Workflow | What happens after import |
| --- | --- |
| Manually | Open the project and translate by hand. You can configure AI later. |
| Assisted | Start translation or review yourself when the project is ready. |
| Madman (Experimental) | A plan can start once you review its limits and explicitly approve the calls. |

Selecting a mode alone sends no model request. Madman needs configured models, finite limits and any necessary format mapping. The default verified billing mode blocks providers without a verified bound. See [Madman setup and cost limits](../features/madman.md).

## VNDB metadata

The optional VNDB Companion panel appears in **Game information**. In
Assisted mode it comes before translation instructions. In Manual mode
it follows the glossary. Madman uses its own plan. When the selected
profile contains a canonical VNDB ID, the wizard can offer that title directly.
Fetching and applying metadata remains an explicit choice. Review the imported
characters, context, cover and terms before applying them. The lookup sends no game files. A profile without a VNDB ID does not prevent
manual search.

## Invite translators through Cloudflare

Use this option to let a friend translate dialogue from another computer. They only need a browser. If you have already created the project, [use Share in the editor](#share-an-existing-project).

Sign in as an administrator. Under **Global settings → Plugins**, check that **Cloudflare Quick Tunnel** is enabled. You need internet access. On first use, ScriptNeko downloads the tunnel helper. No Cloudflare account or domain is required.

1. In the last step of **New project**, open **Access and creation** and select **People with the link**.
2. Set **Link validity** to **7**, **30** or **90 days**. The default is **30 days**.
3. Check **Create a Cloudflare Quick Tunnel**, then click **Create project**.

Cloudflare makes this ScriptNeko server reachable over the internet. **Anyone with the complete link can edit this project’s dialogue.** Send it privately. For individual permissions or access to graphics and tasks, use [named accounts](../administration/users-and-sharing.md#give-access-deliberately).

### Copy the editing link

Wait for **Project ready** and **Cloudflare address is ready.** Select **Copy link** before closing the window. Send the entire HTTPS link, including the part after `#`, to the translator. They can [open it and start editing](shared-project.md#join-as-a-guest). A local address beginning with `127.0.0.1` or `localhost` only works on your own computer.

If the tunnel fails, use **Retry tunnel**. The project and editing key already exist. Keep ScriptNeko running and the computer awake during the session.

### Share an existing project

In the editor header, click **Share**. Under **Who can access**, select **Anyone with the private link** and set **Link validity**. Check **Public HTTPS link through Cloudflare**, click **Save access and generate link**, then **Copy**.

The editing key is displayed only once. Generating a replacement invalidates the previous link and its guest sessions. If you already have a working link, send the saved copy to the next translator.

### End the session

- To end guest editing for this project, select **Share → Revoke guest access** and confirm. Members keep their account access.
- To close the public address for everyone using this tunnel, choose **Global settings → Plugins → Cloudflare Quick Tunnel → Stop tunnel**. Stopping the tunnel leaves project permissions in place.

The link’s expiry date and the temporary address are separate. After a restart the address can change. For a permanent workspace, use a [server with a stable HTTPS address](../operations/server.md). See [Cloudflare’s Quick Tunnels guide](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/) for service limits.
