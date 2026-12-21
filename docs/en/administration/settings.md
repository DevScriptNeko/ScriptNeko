# Global and project settings

[Manual index](../README.md) · [Accounts and permissions](users-and-sharing.md)

Global settings group installation configuration and personal preferences.
Interface language is a browser preference and spellcheck belongs to your
account. Administrator settings such as providers and appearance apply to the
installation. Project settings configure one project. A display preference
does not change its translation language or
grant module access.

| What do you need to do? | Where to start | Who is affected? |
| --- | --- | --- |
| Make the menus readable | [Interface language](#interface-language) | This browser |
| Check spelling | [Spellcheck](#spellcheck) | Your account across projects |
| Connect a model | [Translation and providers](#translation-and-providers) | The installation. Check the provider selected in each project. |
| Change project instructions | [Project settings](#project-settings) | The current project |
| Review changed source files | [Review source changes](#review-source-changes) | The selected import |
| Edit saved dialogue in bulk | [Replace a term](#replace-a-term-in-saved-translations) or [copy originals](#fill-empty-translations-from-the-original) | The replacement scope or the entire project, respectively |

## Global sections

Use the section rail on desktop or the section selector on narrow screens.
Signed-in members can open **General**, **Spellcheck** and their own
**MCP / AI integrations** connections. The administrator manages the server
and the other sections.

| Section | Purpose |
| --- | --- |
| General | Interface language, server port and restart |
| Translation | Translation parameters, AI providers, prompt presets and AI chat |
| Spellcheck | Available dictionaries and spellchecking preferences |
| MCP / AI integrations | [Connect or revoke an external AI client](../features/mcp.md) |
| Plugins | [Utilities, engines, game profiles and package installation](plugins.md) |
| Appearance | Template, colors and decorative images |
| Users | [Accounts, project access and module permissions](users-and-sharing.md) |
| File formats | [Create and test a dialogue format](../features/formats-and-recipes.md) and check which projects use it |
| Project packages | Portable project import/export |
| Diagnostics | [Review support reports and optional checks](../operations/diagnostics.md) |

### Change the port and restart

In **General → Server & integrations**, enter the **Server port** and choose **Save settings**. Check the current port and the saved value. A different saved port takes effect on restart. Ask collaborators to finish their work, then choose **Restart now** if available. Reconnect using the new port. For a hosted installation, check the [server configuration](../operations/server.md) as well.

Changing your display language or light and dark mode does not require restarting the server.

## Translation and providers

- **Translation parameters** sets parallel jobs, batch size, retries, timeout
  and delay between batches. Zero delay removes the pause. The **Technical
  prompt** describes the data format. **Default project prompt** supplies
  instructions to projects that inherit it.
- In **AI providers**, choose **Configure** beside the provider. Enter the key
  and model as required, select **Enabled** and choose **Save plugin**.
  Leave an already configured key blank to retain it. To delete it, select
  **Remove the saved key** and save.
- Select **Default provider for new projects** and choose **Save default
  provider** separately. Existing projects can select a specific provider
  or use **Installation default provider**.
- Under **Prompt presets**, save reusable instructions. In a project's
  **Translation** section, choose a preset and **Apply to draft**. Review
  the resulting instructions before saving the configuration.

**Check both saves.** After **Save plugin**, reopen **Configure** to check the enabled state and selected model. To use it by default, select that provider above the list and choose **Save default provider**. For an existing project, check **Settings → General → Translation provider** before starting a job. Configuring a provider does not by itself enable [the project assistant](../features/ai-assistant.md).

### Tune file jobs

Change one value at a time, choose **Save settings** and test a small file under [Files and logs](../features/translation.md). Check the displayed effective limits. If the provider rejects long requests, try smaller batches. For rate limits, reduce parallel work or increase the delay.

| Field | What it changes | Accepted setting and effective limit |
| --- | --- | --- |
| Threads (Max Parallel) | Concurrent jobs | 1–32, effective maximum 16 |
| Batch Size | Units grouped into a batch | 1–1,000 |
| Max retries | Retry allowance for eligible failures | 0–20, effective maximum 5 |
| Timeout (seconds) | How long to wait for a response | 1–3,600, up to 300 for a batch and 120 for a dialogue |
| Delay between batches (s) | Pause after a batch | 0–3,600, effective maximum 300 |

### Reuse a prompt

Choose **Translation → Prompt presets → New preset**. Enter a recognizable **Preset name** and a **Project prompt** describing tone, terminology and style. Choose **Save Changes**. Use **Edit** or **Delete** on a saved preset to maintain the list. To change the installation default, open **Translation parameters** instead.

In a project, applying a preset replaces the draft instructions. Check the result using **Load sample** before choosing **Save configuration**. **Translate sample** makes a separate potentially paid request. To follow future changes to the installation's instructions, choose **Use the default project prompt**.

## AI chat

In **Translation → AI chat**, configure its independent enable switch, default
provider/model and installation/account budgets. An empty model uses the
provider's configured model. The chat uses the key saved under **AI providers**.

Installation and account budgets apply across projects, including administrators.
Member grants can impose additional limits. Periods reset at UTC calendar
boundaries. Paid image editing and [Madman](../features/madman.md) also
use the shared budgets. Unknown usage keeps its reservation even after you
clear history. See [assistant limits](../features/ai-assistant.md#budgets-and-privacy)
for the defaults. Translation jobs and team workflows have separate controls.

Check the confirmation after saving. If another administrator has changed
the same settings, reload, compare and save the intended values.

## Interface language

Choose a language in **General** or your account menu. The first-run wizard
offers the same [50-language catalogue](../reference/interface-languages.md),
including right-to-left layouts. This browser preference does not change the
project's source/target languages, model, dictionary or imported file encoding.

## Spellcheck

Open **Spellcheck**, enable **Check spelling**, choose **Project language**
to follow each target language or select a specific dictionary, then choose
**Save settings**. These preferences apply to your account across projects.

The web editor uses dictionaries enabled in your browser. The native overlay
uses local Windows dictionaries. On a local Windows installation, choose
**Download in Windows**, install the language's **Basic typing** feature
and return to **Refresh dictionaries**. Remote users manage dictionaries
on their own computer.

## Appearance

Choose a base theme and customize its light and dark colors. The available
palettes are Sakura, Ocean, Forest, Amber, Rose and Graphite. Choosing one
preserves your decorative images. Manual edits produce custom colors.
Sidebar and topbar images are public decoration. Upload a static JPEG, PNG
or WebP up to 8 MiB. Choose **Save theme**, then refresh open pages.

Use **Restore theme colors** to undo palette changes or **Restore default** beside an image to return to the supplied decoration. Check both display modes before saving. For an uncertain save, use **Retry theme selection**. **Reload available themes** replaces your draft selection with the current one.

**Export theme** includes the current form changes, colors and images in a
ZIP. The recipient needs the base theme installed. **Import theme** replaces
the form contents. Review them and choose **Save theme** to apply the result
for everyone.

Transparent PNG/WebP uploads retain their alpha channel without adding a
white background. Opaque pictures are stored as JPEG. Exports preserve these
processed images without further recompression. JPEG-only presets use version 1
and presets containing PNG use version 2. Both versions can be imported.
For an image flattened by an older release, upload the original transparent
file again. ScriptNeko does not remove a background already painted into a file.

Custom pictures/fonts need documented rights before public redistribution.
Template exports cover appearance settings and decorations only.

## Project settings

Open **Settings** inside the project. Sections depend on your permissions.

| Section | What to check |
| --- | --- |
| General | Cover, Graphics switch, translation provider, source and target languages, parser priority. Once dialogues are imported, use a separate project for another language pair. |
| Translation | Inherited or custom instructions, presets and translation sample. **Translate sample** can make one paid call using the form values. It leaves the dialogue unchanged. |
| Tools | Scan source file changes, organize file groups, preview replacements or copy originals into translations. Copying originals applies across the project regardless of replacement filters. |
| Team and roles | Membership, human roles and individual AI chat permissions. Configure model roles separately under [AI team](../features/ai-teams.md). |
| Access | Guest editing, private links, project features and download permissions. |
| Project packages | Transfer project data. |
| Info | Project information. |

Check **Global settings → Users → Module access** if a feature is missing.
Disabling a module retains its data.

### Preview project instructions

Under **Translation**, select **Harbor scenes** if you saved the example preset. Choose **Apply to draft**. Use **Load sample** to inspect the prompt without making a model request. Only use **Translate sample** if you approve a potential charge. Check the result before saving. The sample leaves your saved dialogue unchanged.

### Change the cover or parser order

- In **General → Project cover**, choose **Choose an image**. Use a PNG, JPEG, WebP or GIF up to 5 MiB. Check the preview and select **Save cover**. Return to the project list to verify it. Use **Remove cover** to clear it. If somebody changed the cover, use **Reload cover** and compare before saving again.
- Under **File parsers**, select the formats this project needs. Use the up and down buttons to put the most specific match first. Choose **Save configuration**, then check the result with a small source file. Create missing parsers under **Global settings → File formats**.
- Under **Info**, write a short instruction for everyone who can open the project. Check **Information preview** and choose **Save**. The message appears above the editor's file list. Keep passwords, private links and API keys out of this shared text.

A cover, an info message and a configuration each have their own save control. If **Retry the same save** appears, use it to settle the earlier operation before changing anything else. **Reload saved configuration** replaces local form changes. Copy any unsaved instructions you want to keep first.

## Use project tools

### Review source changes

1. Open **Settings → Tools → Source file changes** after replacing source files while the editor is open. Choose **Scan source files**. **Stop after current batch** keeps work already saved.
2. Choose **Review import**. Check the filename at the top. If several formats match, select the appropriate recipe and choose **Show import plan**.
3. Compare the database and file versions on each page, including the speaker and line order. New entries are added. Choose **Import file version** for intentional changes and **Keep database version / skip** to preserve saved work. When a changed source also has a translation in the file, you can import just the source or just the translation. The speaker and line order follow the source. Keys missing from the file remain in the database and history.
4. Choose **Import new entries and selected changes**. If only the recipe changed, review it and use **Confirm recipe** for subsequent exports. Check the affected dialogues after the save. If confirmation is missing, use **Retry import confirmation**.

**Example.** A teammate changed the wording of a line in the source file while you were editing its translation. Compare its key and the two versions. Choose **Keep database version / skip** if the project holds the version you want. Choose **Import file version** only for an intentional replacement. After the import, open that same key and verify the source and saved translation together.

### Organize files by chapter or person

Under **Create group**, give the group a name, select its files and choose **Save Group**. Look for the group above the file list. In **Existing groups**, edit the name or selection and save, or delete an obsolete group. Grouping files helps navigation. Manage a person's permissions separately in [Team and roles](users-and-sharing.md#give-access-deliberately).

### Replace a term in saved translations

1. Open **Bulk operations → Bulk find & replace**. Choose **Files** and **Entry status** here. Filters in the dialogue editor do not limit this operation.
2. For a literal change, enter the term in **Find** and the new term in **Replace with**. In this one-file exercise use **Whole project** and **All statuses** to change “hot” to “warm” with **Whole word** selected. In a larger project, start with a single file. Check **Case sensitive** if capitalization matters.
3. Select **Regex** only for a pattern. This uses Python regular expressions and ignores **Whole word**. A replacement can reuse a captured group with `\1`. An empty replacement deletes matching text.
4. Choose **Preview**. Check the total and the sample of up to 20 entries. If the scope is too broad, narrow it and preview again. Choose **Apply** and confirm only after checking the count.
5. Check the updated entries in the editor. A conflict cancels the entire operation. Review the current data and make a fresh preview. A missing confirmation calls for **Retry** on the original operation.

### Fill empty translations from the original

**This action covers the entire project.** File, status and search filters used for replacement do not limit it. Clearing **Only fill empty translations** allows originals to overwrite completed translations across all files.

1. Make a [backup](../operations/backups-and-updates.md) and ask teammates to pause editing.
2. Open **Copy originals as translations** and keep **Only fill empty translations** selected.
3. Preview the changes and check the total. If you expected one file, stop here.
4. Apply only after confirming the project-wide scope. Check an empty entry and a previously translated entry to make sure the latter is unchanged.
