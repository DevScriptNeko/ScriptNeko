# Glossary, characters and story context

[Manual index](../README.md) · [First project](../getting-started/first-project.md) · [Speaker links](#connect-a-speaker-to-a-character) · [Dialogue tags](#dialogue-tags)

Use the **Glossary** for consistent words, **Characters** for who is speaking
and how they speak, and **Story context** for facts about the world. Start
with one recurring term and one speaker. You can add the rest as you work.

## Glossary

In Moon Archive, the team agrees to use “the old lighthouse” in Mira’s lines and on the title card. A guest invitation lets a translator consult available terms. To change the shared list, sign in with an account that has **Glossary** access.

1. Open **Glossary**. Check the project’s source and target languages.
   Search for the term before adding it. Search also covers translations
   and notes.
2. Enter `vieux phare` in **Term**, `old lighthouse` in **Translation** and “Use this on the chapter title card too” in **Notes**. This shorter term matches both `le vieux phare` on the title card and `au vieux phare` in Mira’s dialogue.
   Choose **Add Term**.
3. Open **Editor → Glossary** on a relevant line. Look for **In this dialogue**
   or search and page through the terms. Select a term to check the translation
   and notes. A marker indicates a match in the source.
4. To change the shared entry, return to **Glossary**, choose **Edit** beside
   the term and **Save changes**. Use **Cancel** to leave the form.
   A glossary change leaves saved dialogue untouched. [Search across files](dialogue-editor.md#search-across-files) for `phare` in **Source** and `Beacon` in **Translation**. Review the matches and correct outdated wording. Check the [localized title card](graphics.md#work-on-one-asset) separately.

**Last added** reverses the saved list order. It does not sort by edit time.
Choose **Saved order** or either alphabetical direction when comparing lists.

Use **Delete** for a single term. For a batch, select rows and check the
**Delete selected** count before confirming. **Select all matching terms**
includes matches on other pages. Previously selected terms can remain checked
when you change the search. Export a copy first.

### Import and export terms

Use **Export** before replacing a glossary. The export covers the whole
list across pages. Choose JSON to preserve notes. Choose CSV to work in a
spreadsheet. A CSV must contain exactly two UTF-8 fields per row, term and
translation, separated by a comma or semicolon. Omit the header. To avoid
ambiguous delimiters, quote both fields and separate them with a comma.

```csv
"vieux phare","old lighthouse"
"lanterne","lantern"
```

1. Choose **Import** and check **Import mode**. **Append terms** keeps
   existing terms and notes. **Replace glossary** replaces the list for
   this project’s language pair. Replacing with CSV loses the old notes.
2. Select **Import** inside the dialog and choose the file. For JSON, start
   with a ScriptNeko glossary export. Its entries contain `term`, `translation`
   and `notes` as text.
3. Verify the count before confirming. The file limit is 4 MiB and the
   combined glossary may contain up to 10,000 terms. Remove empty terms
   and duplicates, including names already present when appending.
4. After saving, search for a new term and check a familiar one. If you use
   a translation provider, verify how it uses the terms in a short sample.

If the save was not confirmed, choose **Retry the exact last save**. If
someone changed the glossary in the meantime, **Export** saves the retained
import for you to keep. Choose **Discard import and reload** only after
keeping that copy. Compare with the current glossary and import the remaining
changes.

## Characters

**Character list** separates **Characters in dialogues**, the speaker labels
read from your files, from **Character database**, the profiles you create.
Each has its own search. Members can browse the cast. An administrator can
edit the database and connections.

1. Select a speaker to see its current profile. If the character already
   exists under another name, connect the speaker to that profile. Otherwise
   choose **Add context to draft** on the unlinked speaker. Use **Add character**
   to create a profile independently of the files.
2. Enter a name, grammar hint and **Description and voice**. A short example
   such as “Uses formal titles with strangers” helps distinguish voices.
   Enter one alias per line, including original-language variants when useful.
3. Review the [speaker connections](#connect-a-speaker-to-a-character).
   Choose **Save changes**. To remove an unwanted draft entry, use **Remove
   character** and check the remaining connections before saving.
4. After saving the character and its mapping, open **Character portraits**
   on the list tab. Choose **Upload** or **Replace** beside the character.
   The picker accepts PNG, JPEG, WebP and GIF. Verify the portrait and
   character details in the editor by hovering over the avatar.

The character list, connections and story share a project configuration
draft. If a save is uncertain, use **Retry the same save**. Keep a copy of
your edits before **Reload saved configuration**, which replaces the draft.

### Transfer characters with CSV

Use **Export CSV** for a sample of the current list. Character CSV has three
columns in order, `name`, `gender` and `description`. The header is optional.
Use `M`, `F` or `N` for the grammar hint. A neutral or uncertain hint uses `N`.

```csv
name,gender,description
Ari,N,"Avoids slang, speaks formally"
Mira,F,"Addresses Ari by surname"
```

**Import CSV** adds entries to the draft. Check for duplicate profiles
before **Save changes**. Use UTF-8 text with a comma or semicolon separator,
up to 4 MiB and 10,000 characters in the database. CSV does not carry
portraits, aliases or speaker links.

### Connect a speaker to a character

A profile can represent several speaker labels. For example, `Mira` and
`MIRA_02` may belong to the same person. Each label can belong to only one
profile at a time.

1. Open **Connections → Read speakers from files**. Review the sample lines
   and counts. Check the file formats if some files could not be read.
   Acknowledge an incomplete list only if you understand what is missing.
2. Select a character and its speaker label, or select the label first.
   Choose additional labels for the same character. Choosing a different
   character for a linked label moves the link. Use **Disconnect speaker**
   to leave a label unassigned.
3. For a large cast, **Match by name** connects unique, normalized name and
   alias matches in the draft. It preserves existing links and skips ambiguous
   matches. **Suggest automatically** also checks name parts and spelling.
   Read each page of proposals, deselect mistakes and choose **Apply selected**.
4. Review the remaining labels manually. An empty speaker label can represent
   the narrator. A missing speaker field is unknown. Link narration explicitly.
5. Choose **Save changes**. Check one line for each important speaker in the
   editor. If the files or formats changed, refresh and review the connections
   again before saving.

### Add story context

In **Story context**, record relationships, setting and plot facts relevant to translation. In the example, an earlier draft calls the landmark “the Beacon”. After checking with Jack, Grace changes the draft to “Mira calls it the old lighthouse. Use the same name on the chapter title card.” Choose **Save changes**. Keep a character’s personal style
in their own description. When using AI, only include material you intend
to share with the configured provider.

### Check grammar hints with AI

Administrators can use **Check gender with AI** on a saved character or
**Check characters** for a batch of up to 20. Click **Start checking** after
choosing characters and the number of dialogues per character (default 30,
range 1–30). Results appear in the list while the batch runs. Enable the
**Characters**, **Dialogues** and **Translation and AI team** modules.
Configure a translation plugin and model first. Assisted project creation places **AI setup** before
**Characters**. The checker uses the project’s provider and configured model.

The checker uses up to 30 random original dialogues for each character, matched
to its speaker links. An unlinked character may use a unique exact speaker-name
match. Confirm that mapping. Only the original dialogue provides evidence for
the grammar hint. Review the explanation and cited lines. Ambiguous evidence
stays **Unknown**. A grammar check leaves the speaker connections unchanged.

Each character uses at most one paid call. The existing approval lasts for the
current login, and shared account/installation token and call limits still
apply. **Cancel** stops queued checks. An already dispatched request may still
be charged. Restarting or retrying the same operation never silently repeats a
paid call.

**Use suggestion in draft** changes only the draft. Review it and use the normal
**Save changes** action. In the wizard, continue through its normal save flow.
Existing revision checks protect concurrent edits. A nonbinary suggestion uses
the neutral **N** grammar hint. An unknown result cannot be applied. AI never
automatically overwrites a saved hint.

## VNDB Companion

Enable this optional integration under **Global settings → Plugins**.
You can also create the cast, import CSV and connect speakers manually.

### During project creation

In **Game information**, check the prefilled VNDB ID or enter an ID such as
`v211` or an HTTPS VNDB page address. Open **Download options** before
**Fetch data**. Default choices include spoiler characters, descriptions,
available images and glossary proposals. Deselect anything you do not want.
A prefilled ID alone makes no lookup and the lookup sends no game archives.

Check the title, edition, selected characters and context before continuing.
The wizard applies the prepared selection as you continue. To proceed
manually, leave the field empty or choose **Clear VNDB data** before applying.
After changing the ID, fetch the new title again. Review speaker links in
**Character links**.

### In an existing project

1. Save pending changes to the project configuration. Open **Characters →
   VNDB Companion**. Enter the ID or address and choose **Find visual novel**.
   Use **Refresh VNDB cache** when you need updated data.
2. Check **Game edition** and select the characters to include. Link each
   one to an existing project character or choose **Create character**.
   Review the name, aliases, grammar hint, actual dialogue speakers and
   approved description.
3. Review the cover, portraits, story and glossary choices. Choose **Review
   changes**. Use **Edit selection** to revise the proposal. Choose **Replace
   listed conflicting fields** only if you intend to overwrite the listed
   local values.
4. Compare a conflicting field with the value you saved. For example, if the proposed name replaces the team’s wording, return to **Edit selection** and keep the local choice. Choose **Apply reviewed changes** and verify the imported profiles and
   glossary. For an expired preview, review again. If confirmation is missing,
   keep the same tab open and choose **Retry the same import**.

Several game editions can share one VNDB ID. A title match cannot verify
the build or archive fingerprints. Check the rights to external artwork
and descriptions before redistributing them.

## Dialogue tags

Use tags such as “Check in game” or “Item names” to collect related lines
without changing their translation. Sign in and open an unlocked dialogue.

1. Choose **Tags → Add / edit tags**. Search for an existing label or
   enter **New tag**, choose a color and select **Add**.
2. Select up to 20 tags for the dialogue. Deselect a tag to remove its link
   to this line. Choose **Apply tags** and check the labels beside the key.
3. Select **Tags → Browse tags**. Find a tag, choose it and search or page
   through the tagged dialogues. Select a matching row to open the dialogue.

If another person changed the tags, reload the dialogue before making a new
change. If the save is uncertain, use **Retry pending command**. Graphics
have their own tag catalogue. For codes embedded in text, see
[formatting placeholders](dialogue-editor.md#check-character-limits-and-placeholders).
