# Project statistics

[Manual index](../README.md) · [Workflow stages](dialogue-editor.md#hand-a-line-to-a-reviewer) · [AI progress questions](ai-assistant.md)

Open **Statistics** in the project. Start with **Workflow stages** to see
what needs review, or expand **Translation details** to find a file with
missing text. The counts come from saved dialogue entries and edit history.

## Check progress and find gaps

1. Read the six totals for dialogues, files, edits, source characters,
   completed files and words.
2. In **Workflow stages**, choose **By dialogues** for individual lines or
   **By files** for a handover between teams. A file has its own stage.
   Approving its dialogues does not automatically advance it.
3. Check **Project completion** for the share of files marked complete.
   The percentage here uses files as its denominator. To check a specific file, switch to **By files**.
4. Expand **Translation details** in the project workspace. Compare
   **Translated** with **Remaining**, then look at **Progress by file**
   and **Progress by speaker**. Source and target character totals help
   estimate the amount of text.
5. Copy a filename from the table, open **Editor** and find it under
   **Files**. Use **Filter → Without translation → Apply filters** to
   inspect individual gaps.

### Why does completion still show zero?

A project can have approved dialogues and **0/4** completed files. Each line and the file have separate stages. After checking every line in **01_Lighthouse.json**, an editor or administrator can open that file in **Editor** and select [Workflow stage → Whole file → Approved](dialogue-editor.md#hand-a-line-to-a-reviewer). Choosing **Approved** above the **Whole file** heading affects just the current dialogue.

Reopen **Statistics**. In the example, one of four files is now complete, so **Project completion** shows **25%** even though the files have different lengths. Changing the file to an earlier stage removes its completion mark. Use **Translation details** to estimate how much dialogue remains. You can [check your work in the game](export-and-patch.md#apply-translation-to-your-game) while the project is in progress.

## Understand the counts

| Metric | What it counts |
| --- | --- |
| Non-empty/different translation | A target containing text that differs from the source |
| Workflow status | The saved stage of each dialogue or file |
| Completed files | Files containing at least one dialogue and marked complete via Whole file → Approved |
| Edit events | Each recorded change, including repeated edits to a line |
| Current total | The project’s present state across all dates |

ScriptNeko counts source words by splitting on whitespace, which can
undercount languages written without spaces. An unchanged name or an
intentionally empty target will not increase the content-based translation
count. Check these cases before asking a translator to fill a gap.

A 100% counter cannot verify terminology, formatting, game fonts, branches
or localized graphics. Check [export validation](export-and-patch.md) and
play representative scenes in the game.

## Read the activity chart

**Team activity** shows the last **30 days** by default. Choose **7 days**
for a shorter view. Both include today and use UTC calendar days. Expand
**Daily edit count** to read the values. The period applies only to the chart.

**Translator activity** ranks up to ten contributors by all recorded project
edits. When signed in, **Your activity** shows your edits and dialogue
comments. Your activity level reflects the number of edits. It starts at
**New**, then changes at 1, 100, 500, 2,000 and 10,000 edits to **Beginner**,
**Translator**, **Veteran**, **Expert** and **Legend** respectively.
Changing level does not change your permissions.

An empty chart can simply mean no edits were saved during that period.
Try the longer period. If loading failed, choose **Retry** in the affected
section. If the project has no files, [import files](../getting-started/first-project.md)
before checking progress.

## Share a progress page

An administrator can open **Project settings → Access → Stats page** and
follow the displayed URL to inspect the separate statistics page. Review
contributor names before sharing.

Private statistics require membership or administrator access. The
**Statistics** module must also be available. A guest editor link alone
does not grant access to private statistics.

For an audience without accounts, enable **Make stats page publicly visible**
only if the displayed data may be shared. Check the URL in a signed-out
browser that can reach the installation. Verify the project name and the information visible to readers before distributing the URL. If the address points to localhost, it works only on the host computer. Switch the option off to restore
private access. This setting changes the visibility of the statistics page
without granting editing rights.
