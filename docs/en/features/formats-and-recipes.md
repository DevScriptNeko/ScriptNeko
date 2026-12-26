# File formats and recipes

[Manual index](../README.md) · [First project](../getting-started/first-project.md) · [Plugins and profiles](../administration/plugins.md)

**Translating an installed game?** Choose [Installed games](../getting-started/first-translation.md) or [Game folder](../getting-started/first-project.md#choose-a-game-folder) first. If ScriptNeko recognizes the edition and supplies its formats, skip the recipe editor. If the wizard offers only unrelated text files, [check the game folder](../getting-started/first-project.md#resolve-a-folder-warning) before creating anything.

**Working with a document?** Start with [JSON](#json), [XML and XLIFF](#xml-and-xliff), [CSV](#map-a-delimited-file) or [a spreadsheet](#choose-a-worksheet). To follow a complete exercise, [download the Moon Archive sample](import-json.md).

A text recipe tells ScriptNeko where dialogue fields live in a document. A game
profile identifies an edition's files and binds them to engine codecs. An
appearance template changes the interface. These are separate extension types.

## Choose the right workflow

| Source | Use |
| --- | --- |
| JSON, XML/XLIFF or CSV | A text-format recipe with fields mapped to the real structure |
| XLSX, XLS or ODS | The spreadsheet adapter, a sheet and column mapping |
| SC messages or Unity text dumps | The matching structured-text adapter |
| A native game archive or script | [Check the game profile and engine](#native-game-recipes) |
| An installation with no matching profile | [Scan one complete game folder](game-detection.md#scan-your-game) to test supported formats locally on Windows |
| A `.ocr.json` recording from Screen OCR or Luna | Choose **Use OCR format** to [import the original lines and saved translations](screen-ocr.md#continue-in-scriptneko-and-share-a-zip) |
| PNG or JPEG | The [Graphics](graphics.md) module |
| MP4, WebM, MKV or Theora OGV | Add alongside dialogue or graphics for [subtitle editing](videos.md) |

A filename extension is only a selection hint. Arbitrary TXT, every JSON layout
and every variant of a game engine are not automatically supported. When an
existing adapter cannot represent a format safely, add an appropriate plugin
instead of flattening it into another format and expecting a reversible export.

## Create a text recipe

Start as an administrator in **Settings → File formats → Create New**. If the project wizard already has your files, choose **Create format from file** there. Both routes open the file format editor.

1. In **Sample**, set **Sample encoding** for a text file. Use **Choose a local sample** for a representative file up to 8 MiB. For **File from a project**, choose **Project** and **File**, then **Load**. A workbook uses its binary contents.
2. In **Dialogue fields**, choose the repeated records. Identify each dialogue by a unique key and select the field containing the original text. Add a speaker or gender only where available. SC and Unity dumps use automatic recognition.
3. Expand **Translation destination**. Decide whether translations replace the source in the exported copy or use another field. The latter is useful when your document already contains translated text.
4. Choose **Validate mapping**. Inspect several rows in **Read preview**, including a line with an empty translation and one with a speaker. Expand **Dialogue details** to inspect the selected record. On small screens, switch between **Structure**, **Fields** and **Preview**.
5. Choose **Review and save**. Enter a recognizable **Format name**, check the extension and summary, then select **Save format**. Saving makes the format reusable and leaves the sample unchanged.
6. In [New project](../getting-started/first-project.md#when-the-wizard-asks-for-a-format), check that the correct format is selected. Test a small file before importing the entire collection.

### Which file limit applies?

| Step | Check |
| --- | --- |
| Choosing a local sample | Up to **8 MiB**. A small representative sample is enough to create a format. |
| [Importing loose files](../getting-started/first-project.md#choose-files-or-a-zip) | Up to **63 MiB** for the ordinary upload. Native game profiles use a separate import route. |
| Reading a document | The general parser ceiling is **64 MiB** per document, 100,000 dialogue units and 1,000,000 characters per unit. XML and other formats may have smaller limits. |

The parser ceiling cannot increase the transfer or sample limit.

### Fix a preview

| Symptom | Action |
| --- | --- |
| Garbled text | Select **Change sample**, choose the source encoding, then load the original again. |
| No matching lines | Check the repeated collection, unit path or sheet. Remove optional filters temporarily. |
| Duplicate dialogue IDs | Select a unique field or use record positions if the order is stable. |
| The header becomes a dialogue | Check the header option and first data row. |
| Metadata appears as dialogue | Narrow the collection or add a filter. Test at least one record that should stay excluded. |
| Waiting for save confirmation | Keep the editor open. If **Save format** becomes available while the fields stay locked, retry that same save. |

### Change or copy a saved format

Open **Settings → File formats** and edit the existing entry. Keep its name to update the format while retaining project assignments. Give the changed format a new name to preserve the original for other projects. For a saved mapping without a sample, load a representative original to see the preview. Check project usage before confirming a deletion. If deletion is rejected, read the message in the format list.

## JSON

[Try the three-line JSON exercise](import-json.md) to practice mapping fields, saving translations and checking the exported copy. It works offline without an installed game.

Select dialogue records rather than every string in the tree. IDs, filenames,
commands and metadata may look like translatable text but must remain intact.
The mapping supports bounded traversal, filters and references to a record,
root or ancestor. Field references use JSON Pointer. Use the structure picker
when keys contain special characters.

Choose stable IDs from a real field, object key or record path. Check nested
arrays, optional speaker fields and mixed object types. A universal regular
expression cannot safely parse all JSON. Unknown or ambiguous mappings should
fail visibly rather than silently import the wrong strings.

Under **Translation storage**, **Overwrite original text** writes to the selected
source field in the exported copy. **Separate translation field** can read
existing translations. Destination pointers are relative to the record. A blank
pointer refers to the record itself. An intentionally empty translation can
stay empty on export.

### Choose an ID and a destination

| Dialogue identity | When to use it |
| --- | --- |
| **Field value** | Each record has a unique field. Use `/id` for `{"id":"line42","text":"Hello"}`. |
| **Object key / array index** | A parent object uses unique keys for its children. Array positions can change after insertion. |
| **JSON position** | The full path identifies each record. Moving it can change that identity. |

Start with the actual field path, such as `/text`. To preserve that source and write a separate translation, expand **Translation destination**, choose **+ Add translation field**, enter `/translation` and check **Separate translation field**. Verify the destination in **Dialogue details**. Removing all translation-field rows restores overwrite mode. A blank row targets the whole record, so remove an unused row.

### Select nested records

For a document with a `chapters` array containing `lines` arrays, choose the corresponding **Record collection** if suggested. Otherwise expand **Advanced parser options** and enter this **Record selector**.

```json
["chapters", {"each": true}, "lines", {"each": true}]
```

Each matching line is now the starting point for field paths. Add only the options your file needs.

- **Record filters** can restrict output to dialogue objects. For a field called `type`, try `[{"value":{"pointer":"/type"},"equals":"dialogue"}]`.
- **Required values** such as `[{"pointer":"/text"}]` exclude records where a reference is missing or null. Use an alternative text field for records whose main source can be empty.
- **Character lookup** can link a separate character collection to a speaker ID. Verify an existing and a missing ID in the preview. **Gender value mapping** can translate source labels to `M` or `F`. Unrecognized values remain unknown.

## XML and XLIFF

In **Dialogue unit XPath**, select the repeated element with an ElementTree
path such as `.//trans-unit`. Use an attribute such as `@id` or a child element
for the unique ID. Map the source path and any namespace prefixes. For a
namespaced document, use the same prefixes in the unit and field paths.

Enable **Save translations to the target element** to write to the target.
Otherwise the export replaces the source text. A missing target can be created
as a simple element. A nested target path must already exist. Preserve inline
tags and their attributes in the translation. XML input is limited to 32 MiB,
and documents with a DTD are rejected.

### Example with a default namespace

For this sample, the namespace belongs to the unit and its child elements.

```xml
<root xmlns="urn:workspace">
  <unit id="one"><source>Hello</source><target>Bonjour</target></unit>
</root>
```

Set **XML namespaces** to `{"x":"urn:workspace"}`, **Dialogue unit XPath** to `.//x:unit`, **ID** to `@id` and **Source Path** to `x:source`. Under **Translation destination**, enter `x:target` and enable **Save translations to the target element**. Check that the preview reads *Hello* as the original and the export writes to the target.

## SC, Unity and TXT

SC recognizes `.message` lines with unique numeric IDs. Keep each translation
on a single physical line. Unity text dumps need a separate numeric index such
as `[12]` before each `1 string text = "..."` value. The recipe editor checks
TXT samples for that Unity marker and otherwise tries XML. A plain list of
sentences needs a suitable adapter.

## CSV and spreadsheets

### Map a delimited file

Save this example as `harbor-dialogue.csv` in UTF-8. Choose it under **Sample → Choose a local sample**. The first line of dialogue contains a quoted semicolon that must stay inside one cell.

```csv
id;text;speaker;target
one;"Hello; friend";Alice;
two;Bye;Bob;Goodbye
```

1. In **Structure**, choose **Semicolon (;)** under **Column separator** and enable **First row contains headers**. If all the data appears in a single column, check the separator before mapping.
2. Use column `0` for the ID, `1` for source text and `2` for the speaker. Leave the optional gender column empty.
3. Enter `3` for the translation column. Leaving it empty replaces the source column in the exported copy. CSV can add a missing mapped target column during export.
4. Validate and check for two dialogue rows. The first must read *Hello; friend*. Keep **Values from the ID column** to preserve `one` and `two`.

For your own file, choose the separator used between fields. The presets include comma, semicolon, tab and pipe. Choose **Custom** for another single character. Wait for the preview to refresh, then check the headers and column numbers again.

Keep the translation column separate from the ID, speaker and gender
columns. If a translation exceeds the CSV reader’s field limit, check
the row and limit shown in the export error before trying again.

**Check the export.** Save the format, import this file and translate the first row as *Hello, my friend*. Download **Corrected in the editor** and open the extracted CSV. The first row should have the same ID, source and speaker, with your new text in the fourth column.

```csv
one;"Hello; friend";Alice;Hello, my friend
```

If *Hello, my friend* replaced the source, return to **Translation destination** and check that column `3` is set. If you see a single wide column, recheck **Semicolon (;)** before choosing the fields.

When there are no stable IDs, **CSV record positions** counts the header and blank records. Line breaks inside a quoted field do not produce additional records. Inserting a record can change subsequent identities.

### Choose a worksheet

To try the same exercise in a workbook, create a sheet called **Dialogues** and copy these three rows into A1 through E3. Leave E2 empty. Save as `dialogues.xlsx`.

| ID | Source | Speaker | Gender | Translation |
| --- | --- | --- | --- | --- |
| one | Hello, friend | Alice | F | |
| two | Bye | Bob | M | Goodbye |

1. Load the sample and choose **Dialogues**. Under **Sheet reading options**, enable **First row contains headers**, set **Header row** to `1` and **First data row** to `2`. Two physical rows of notes above the table would change these to `3` and `4`.
2. Columns start at zero. Map ID to `0`, source to `1`, speaker to `2`, gender to `3` and translation to `4`. The extra Gender column shifts the translation one place to the right compared with the CSV sample.
3. Validate two records. In the second one, check that *Bye* is the source and *Goodbye* is the existing translation. Save the format, import the workbook and translate row one.
4. [Export the edited workbook](export-and-patch.md#download-files). Verify the first translation is in **E2**, the source still occupies **B2**, and **E3** still reads *Goodbye*. Check other sheets before importing a full collection.

### Workbook compatibility and limits

The spreadsheet adapter supports XLSX, ODS and BIFF8 XLS (Excel 97–2003).
Preservation of other sheets or formulas does not mean macros are run or that
encrypted/unknown workbooks can be imported. In the format editor, choose the
workbook sheet and inspect its table preview before mapping columns. Column
indexes in the saved recipe start at zero. Physical spreadsheet rows start at
one. Check header and first-data-row settings when the sheet has introductory
rows above the table. The workbook grid preview supports up to 256 columns.

XLS uses ScriptNeko's own bounded BIFF8 reader and a writer that preserves
unrelated records, sheets and OLE streams. It reads plain/rich shared strings,
Unicode continuations, numbers, booleans, errors and cached formula results.
Dates use the workbook’s 1900 or 1904 system. Formulas are never recalculated,
and formula or covered merged cells cannot be overwritten by a translation.
Limits include 64 MiB per workbook, 1,000,000 cell records, 65,536 rows,
256 columns and 32,767 UTF-16 units per text cell. Older BIFF versions,
encrypted workbooks and legacy `RString` cells are rejected. Save such a source
as supported BIFF8 XLS or XLSX first.

## Native game recipes

Start with [the game folder](../getting-started/first-project.md#choose-a-game-folder) or an installed game. On an exact match, ScriptNeko can activate the bundled profile and required engines and choose the native formats automatically. A title, storefront or VNDB ID can cover several builds. Inspect the suggested edition and required files.

If your installation has no matching profile, [try the experimental scan](game-detection.md) before writing a recipe. The scan checks whether the existing readers and writers can handle this combination of files. If you see only menu text or skipped archives, [review the warnings](game-detection.md#when-the-story-is-missing) before starting a project.

If a required plugin was explicitly disabled or comes from a separate package, consult [Plugins and profiles](../administration/plugins.md#check-a-game-edition). If a file-format plugin provides a configuration field, enter the JSON object its guide specifies and verify the preview. A text recipe cannot supply a missing native codec.

Read the profile's supported scope before import. Some profiles expose only
verified graphics. Others include selected dialogue and graphics together.
For a combined profile, use the resource checkboxes in the file step to choose
dialogue, graphics or both. Opaque scripts, audio, fonts and other resources
remain unchanged during native export unless their own supported mapping is
explicitly present.

Only the profile's declared scope is editable. Other files can be retained as
opaque bytes without becoming supported dialogue or graphics. Missing codecs,
unknown variants and protected access layers are not bypassed by choosing a
different label in the wizard. Check the profile's README for actual supported
resources and export limits.

## Verify output

1. Import a small sample you are permitted to use. Check the dialogue count and [download an unchanged copy](export-and-patch.md#download-files). Compare it with the original.
2. Change a single line, wait for the save, then download another copy. Check the intended destination, identifiers, control codes, ordering and unrelated metadata.
3. Test a disposable copy of the matching game build for fonts, line fitting and branching before scaling up.
