# Practice with a JSON file

**Outcome** — a translated JSON document that you can open in a text editor. If you want to play a translated game or build an installer, start with [an installed game](../getting-started/first-translation.md) or [a recognized game folder](../getting-started/first-project.md#choose-a-game-folder). A loose document has no game profile to rebuild.

Translate three lines from **Moon Archive** and download a working JSON file. You need a [local installation](../getting-started/installation.md#first-account) and its administrator account. The exercise works offline without a game or an AI account.

[Download moon-archive.json](../examples/moon-archive.json)

Keep the file as JSON. If the browser shows its contents, use **Save as**. Keep the original in a separate folder so you can compare it with your result.

## Tell ScriptNeko where the dialogue lives

A **recipe** tells ScriptNeko which fields contain the original words, who says them and where to write your translation.

1. Open **Settings → File formats** on the projects page. Choose **Create New**, then **Choose a local sample** in **Sample**. Open `moon-archive.json`.
2. In **Dialogue fields**, check **Record collection** under **Source structure**. Choose `["entries",{"each":true}]`. This reads one dialogue for each item in `entries`. On a narrow screen, switch between **Structure**, **Fields** and **Preview**.
3. Set the following fields. Type the paths even if a grey placeholder looks correct. Include the leading slash.

| Control | Value |
| --- | --- |
| Dialogue identity | Select **Field value**, then enter `/id` in the input that appears. |
| Text | `/text` |
| Speaker | `/speaker` |
| Gender | Leave empty |
| Translation destination | Keep **Overwrite original text** with no extra translation fields. The exported copy will put English in `text`. |

Select **Validate mapping**. **Read preview** should show three dialogues, with Sol, Mira and Sol beside IDs `01`, `02` and `03`. Click **1** beside the first row and expand **Dialogue details**. Its original text should be *Tu as vu la lumière ?*

| If the preview shows… | Check this |
| --- | --- |
| One item or no dialogues | Select the collection inside `entries`. The whole file is a single object. |
| A position or a path as the ID | Choose **Field value** and type `/id`. Keep the leading zero in the sample IDs. |
| Dialogue without a speaker | Enter `/speaker` in **Speaker**. Check capitalization. |

Verify the count of **3 dialogues** in **Read preview** now. Choose **Review and save**. The summary shows a single sample record. Enter **Moon Archive JSON** in **Format name**, confirm the extension is `.json` and select **Save format**. Confirm the save message. The format is now reusable. Loading a sample alone does not create the translation project.

## Create Moon Archive

1. Return to **Projects** and click **New project**. Name it **Moon Archive**, choose **French** as the source, **English** as the target and **Manually**.
2. Select **Next → Game folder or files → Files or ZIP** and pick the same `moon-archive.json`. Check the languages now. After importing dialogues, changing the language pair requires a separate project.
3. If the wizard offers a standard import, continue. This sample uses a saved JSON format. Select **Next**, tick **Moon Archive JSON** under **File formats** and continue. Leave **Glossary** empty and skip optional game information.
4. Under **Access and creation**, keep **Private** and click **Create project**. When **Project ready** appears, click **Open project**. You should see `moon-archive.json` and **1 / 3** in the editor.

## Translate three lines

Enter each line in **Translation**. Wait for **Saved!** before clicking **Next dialogue**.

| Key | Speaker | Type this translation |
| --- | --- | --- |
| 01 | Sol | Did you see that light? |
| 02 | Mira | Meet me at the old lighthouse when the last star falls. |
| 03 | Sol | What if the clouds never clear? |

**Unsaved…** means a change is pending. **Synced** beside the date describes the row. If you see **Save failed**, [keep a copy of your text](../operations/diagnostics.md#common-problems) before reloading. Once all three saves succeed, refresh the page. Return to the first line with **Previous dialogue** and check your entries. The file can still be marked **Untranslated**. Its workflow status is separate from the saved words.

## Download and verify

1. Click the download icon beside **Focus** and select **Corrected in the editor**. This exports saved edits for the entire project.
2. Extract the downloaded ZIP into a new folder. Open `moon-archive.json` in a text editor.
3. Check that the file still contains an `entries` array with three records. IDs and speaker names must match the original. Compare the first entry in both files.

**Original**

```json
{"id": "01", "speaker": "Sol", "text": "Tu as vu la lumière ?"}
```

**Extracted copy**

```json
{"id": "01", "speaker": "Sol", "text": "Did you see that light?"}
```

Check the other two keys against your translations above. **02** should still belong to Mira. **03** should still belong to Sol. Only their `text` values should change.

If the file still contains French text, confirm the editor finished saving all three entries. Check the extracted copy from the latest download and open the correct file. If the English appeared under a different key, [check the translation destination](formats-and-recipes.md#json) in the saved format.

You have a translated file. **Create patch** needs a supported game profile with a native export path. A loose JSON file has no game installation to patch. When you're ready, [check your game edition](../getting-started/game-compatibility.md) or [import your own files](../getting-started/first-project.md).
