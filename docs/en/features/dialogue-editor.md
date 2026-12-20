# Dialogue editor

[Manual index](../README.md) · [Search all files](#search-across-files) · [Recover text](#resolve-a-save-conflict) · [Bulk changes](#bulk-changes)

Open a project and select **Editor**. To translate your first line, you only
need a file, the source text and the translation field. The tools below help
you find related lines, agree on wording and pass work to a reviewer.

## Everyday workflow

1. Under **Files**, select a file. On a narrow screen, open **Files** first.
   Check **Project information** for instructions from the project owner.
2. Select a dialogue. Check its **Key**, the speaker and **Source (reference)**.
   Two identical sentences can have different speakers or lead to different
   branches. Use the key when discussing a specific line.
3. Type in **Translation**. Preserve control codes and placeholders. Wait for
   **Unsaved…** to change to **Saved!**. **Synced** by the date describes the row.
4. Choose the [workflow stage](#hand-a-line-to-a-reviewer) if your team uses
   one. Use **Previous dialogue** or **Next dialogue** to check the surrounding
   conversation.

**Check the example.** Grace opens **01_Lighthouse.json**, selects Mira at **54.660**, types “Meet me at the old lighthouse when the last star falls.” and waits for **Saved!**. Zoom in on the line below to see where confirmation appears.

Saving updates the project. For a supported game, decide what you want to do next.

- **Play your translation.** On the local Windows host, close the game. Open [Apply translation](export-and-patch.md#apply-translation-to-your-game), check the installation and enable **Run game** to launch after applying. Load a scene you recognize and check the wording on screen.
- **Give players a patch.** Open [Create patch](export-and-patch.md#create-a-patch-for-players) and test the installer on a separate clean copy of the supported edition.
- **Review a shared project.** Other members see the saved line. Leave a [comment](#discuss-a-line-and-attach-a-screenshot) or assign a review task. The Moon Archive exercise uses standalone files and has no game executable.

If a line is read-only, look for a
lock and its reason, then check your [project role](../administration/users-and-sharing.md).

## Find your assigned lines

Use **Search files** for a filename and **File status** for a file stage.
To narrow the dialogues as well, open **Filter**, choose the criteria and
select **Apply filters**. Changes to the switches wait for that last step.

| Goal | Filter to use |
| --- | --- |
| Work through your own files | **Assigned to me** when signed in |
| Find gaps | **Without translation** |
| Review context left by others | **With comments** or **With images** |
| Check whether a line fits | **Character limit exceeded** after setting a positive whole number in **Character limit** below the translation |
| See where others are working | **Being edited** for live activity or **Edited by** for a contributor’s saved work |

Use the navigation arrows to step through matches. If a file disappears,
choose **Clear filters**, empty the filename search and set **File status**
to **All**. Clearing the advanced filters keeps the filename and file stage.
If the file still fails to open, read **Error details** and ask the project
owner to check the [file format](formats-and-recipes.md).

## Search across files

1. In the dialogue search field, type at least three characters of a key
   or phrase and press **Enter** or choose **Search**.
2. In **Results**, choose **Source**, **Translation** or both. For example,
   use **Translation** to find every use of a name you want to standardize.
3. Select one result to inspect it. For a longer review, choose **Open as queue**
   and use **Previous dialogue** and **Next dialogue** to move across files.
4. Choose **Exit queue** when finished. Search again to check the saved wording
   after your edits.

For the lighthouse example, search the source for `phare` and check whether Mira’s translated lines use the agreed term. This queue is a reading order. Opening it does not start a translation job.

## Hand a line to a reviewer

In **Workflow stage**, choose an entry above **Whole file** to update just the
current line. **Pass forward** advances the line one stage and moves on after
a successful change. The button disappears at the last stage you can set.

| Project role | Highest available stage |
| --- | --- |
| Translator | Translated |
| Proofreader | Edited |
| Editor or administrator | Approved |

To hand over an entire file, open **Workflow stage** and select an entry under **Whole file**. This leaves the individual dialogue stages unchanged. **Whole file → Approved** marks the file complete in [Statistics](statistics.md#check-progress-and-find-gaps). Choosing any earlier file stage removes that completion mark. Check the whole file before approving it, even if the current line looks correct. If the file workflow changed elsewhere, use **Reload file workflow**
and check the new stage before trying again.

### Assign and organize files

An administrator can open **⋯** beside a file to **Assign file**. The list
depends on the file stage. An untranslated file needs a translator, a
translated one needs a proofreader and an edited one needs an editor.
Administrators can also take these assignments. If nobody qualifies, check
the team’s roles and active accounts. Choose **Unassign** to remove the owner.

To organize chapters, open **Project settings → Tools**. In **Create group**,
name the group, select its files and choose **Save Group**. Use **Existing groups**
to change the list later. Groups appear above the files in the editor.
To share instructions for the whole project, use **Project settings → Info**,
edit **Project info** and choose **Save**.

### Protect a finished line

An administrator can click the padlock beside **Translation**, enter the
reason and choose **Lock**. Check the reason before unlocking a line with
the same control. Locking a line prevents edits even when its workflow stage
would otherwise allow them.

## Evidence below the editor

Expand **Dialogue resources** if the tabs are hidden. The available tools
depend on the project modules and your access.

| Tab | What to do |
| --- | --- |
| Memory | Compare the stored wording with the speaker and context before selecting it |
| AI Translation | Request one suggestion and decide whether to use it |
| Comments | Write a shared note, mention a teammate and choose **Send** |
| Edit history | Check earlier wording and who changed this dialogue |
| Attachments | Add a screenshot, mark the relevant area and view earlier images |
| Glossary | Check terms found in the current dialogue or search the project glossary |

### Reuse a translation

**Memory** distinguishes exact matches, matches after case and whitespace
normalization, and similar sources. A high similarity percentage can hide a
changed name or number. Selecting a suggestion replaces the current translation
and starts normal saving. Copy any draft you still need first.

In **AI Translation**, an administrator can choose a provider and click
**Translate with AI**. The request may incur a charge. Check the suggestion,
then choose **Use this** to put it in the translation field. For file jobs
and their requests and responses, see [Translation](translation.md).

### Recover earlier wording

Select the dialogue and open **Edit history**. Each entry shows the saved
text, contributor and time. To bring back an earlier sentence, copy it
into **Translation** and wait for confirmation. This creates a new revision
while keeping later edits in the history. Check the current speaker and
any changes to placeholders before saving.

### Discuss a line and attach a screenshot

Use **Comments** for a question about this dialogue. Check earlier comment
pages first. If the read marker fails to save, reopen the tab. If a comment
fails to send, retry with the exact same wording so the app can check the
original request. Use
[mentions and references](collaboration.md#mention-a-teammate-or-link-a-resource) to direct
a question to a teammate. In Moon Archive, Grace writes “@Jack We agreed on ‘the old lighthouse’ for #54.660. Please check the title card too.” Jack opens the notification, selects **Comments** and sends his answer. To give the check an owner, choose **Task** on the line
and check its [linked tasks](tasks.md) before creating another.

1. Sign in and open **Attachments → Upload image**. Choose a PNG, JPEG, WebP
   or GIF. An administrator can control uploads under **Project settings → Access**.
2. In **Draw on image**, draw with **Pen** or choose **Text**, click the image
   and type a label. Set the color and brush or font size. Press **Enter** to
   place the label or **Esc** to cancel typing. **Undo** reverses an annotation.
3. Choose **Upload image** to attach the result as a PNG. If confirmation is
   missing, use **Retry upload** before selecting a new file to avoid duplicates.
4. Open a thumbnail and use the arrows to compare images. Use **+** and **−**
   to zoom, drag a zoomed image and press **0** to fit it. **Esc** closes the
   gallery. **Delete this image** permanently removes the selected attachment.

An attachment is a reference for the team. To replace artwork in the game,
use [Graphics](graphics.md).

## Check character limits and placeholders

Set **Character limit** below the translation. A highlighted count warns that
the translation exceeds the chosen limit. Test the line in the game as well,
especially when different letters occupy different widths.

Choose **Tags → Highlight formatting tags** or **Toggle tag highlighting**
to make codes such as `{name}` and `[pause]` easier to see. If the editor warns about mismatched brackets when you move to the
next line, go back and compare the brackets with the source. A balanced pair
can still contain a mistyped code. Check each placeholder before export.
Use [dialogue tags](terminology-and-context.md#dialogue-tags) separately to
label lines for the team.

## Resolve a save conflict

If saving fails, keep the tab open and copy your draft. Check the connection
and browser storage before [troubleshooting](../operations/diagnostics.md#common-problems).
In **Save conflict**, check the key and compare **Your unsaved text** with
**Current server version**.

| What you want to keep | Action |
| --- | --- |
| Parts of both versions | Choose **Continue editing**, combine the text yourself and wait for confirmation |
| The other person’s version | Copy any local text you need first, then choose **Load server version** |
| Your complete version | Choose **Keep my text and retry the save** after checking what will be replaced |

If the line changes again while you decide, review the new comparison.
Browser drafts belong to the current installation, account and project.

**Recover old draft text** appears next to the save indicator when the tab
contains older records. Select an unlocked dialogue first. Check the destination
key and the recovered text carefully because its owner is unverified.
Choose **Copy text to current entry**, review the local draft and finish
editing it. The original record stays in the tab and old commands are never
replayed.

## Bulk changes

Only administrators can change many lines at once. Make a
[backup](../operations/backups-and-updates.md) before a large replacement.

1. Open **Project settings → Tools → Bulk find & replace**. Choose the file
   scope and **Entry status** here. Editor list filters do not limit this operation.
2. Enter **Find** and **Replace with**. An empty replacement removes the matches.
   For example, replace `the Beacon` with `the old lighthouse` in a chapter after the team agrees on that name. For a short name such as `Ann`, use **Whole word** to avoid changing `Anna`.
   Use **Case sensitive** if capitalization matters.
3. For patterns, **Regex** uses Python syntax and ignores **Whole word**.
   A replacement can reuse a captured group with `\1`.
4. Choose **Preview**. Check the total and the sample of up to 20 changes.
   Apply only if the scope and wording are right. A conflict cancels the entire
   operation. Refresh and preview again after resolving it.

**Copy originals as translations** applies to the whole project and skips
locked lines. Leave **Only fill empty translations** checked to protect
existing work. Turning it off can overwrite translations in every file.
Verify the number of updated entries and spot-check a few files.

## Context, presence and display

Hover a character avatar for a larger portrait and character details.
[Presence](collaboration.md#presence) shows who is working on a location.

| Control | Effect |
| --- | --- |
| **←** and **→** | Move between dialogues outside text fields, selectors and open dialogs |
| **Focus** and **Esc** | Enter and leave the focused editor |
| **Decrease font size** and **Increase font size** | Adjust text size for reading |
| **Collapse files** and **Collapse dialogue resources** | Make more room for the translation. Expand the panels to restore them |
| **Spell check** in **Editor options** | Toggle underlining. Install the target language dictionary in your browser if needed |

On [small screens](small-screens.md), open **Options** for display and dialogue tools.
The icon-only **Download files** action sits beside **Focus**.
[Luna and overlays](luna-and-overlay.md) control live text and display.
[Apply translation](export-and-patch.md) manages local game files and launching.
