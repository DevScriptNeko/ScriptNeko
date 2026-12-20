# Manage your projects

Start on **Projects** to find work, continue an import or check what still needs review. From the editor, choose **Back to projects**. Wait for any pending edit to finish saving first.

## Open the right project

1. Enter part of the project **name or folder** in **Search projects**. To find a line inside a project, use [Search in the editor](dialogue-editor.md#search-across-files) instead.
2. Select **All** if the project does not appear. A search and a filter can both be active.
3. Check the folder and progress, especially if two projects have similar names. Choose **Open project**. A row marked **Draft** opens the creation wizard through **Resume**.

## Narrow down the list

| Control | When to use it |
| --- | --- |
| **Recently opened** | Return to one of the ten most recent projects opened with this account in this browser. Drafts are excluded. A new browser may have no recent history. |
| **With open tasks** | Find projects with unresolved work. Open [Tasks](tasks.md) to check assignments. |
| **Drafts** | [Finish creating a project](../getting-started/first-project.md#resume-a-draft) after you have already uploaded files. |
| **Sort** | Choose **Name A–Z**, **Last opened**, **Progress** or **Status**. Progress sorts by translation coverage. |
| **List** or **Cards** | Compare many projects in rows or give each project its own card. The same work is available in both views. |

**With open tasks** shows work for the project. Open the task itself to see who is responsible. If clearing the filters does not bring back a project, check your account and ask an administrator to [check access](../administration/users-and-sharing.md#give-access-deliberately).

## Read the three progress bars

A project can show **Completed** with no reviewed dialogue. Each bar answers a separate question.

- **Translation** shows how many lines have a saved, nonempty translation different from the source.
- **Dialogue review** tracks lines at the edited or approved stage. Use [Pass forward](dialogue-editor.md#hand-a-line-to-a-reviewer) according to your role and the team's process.
- **Tasks** counts resolved work. A project with zero tasks can still need editing or review.

For example, the sample has two saved translations and zero reviewed lines. The next step is a review pass. Use [Statistics](statistics.md) for a more detailed breakdown.

### What can I do now?

**Completed** refers to translation coverage. A fully translated document project may still have no native game export.

| Goal | Start in Projects |
| --- | --- |
| Fill the last gaps | Choose **Open project → Editor** and use [Without translation](dialogue-editor.md) to find missing lines. |
| Hand off reviewed text | Open the file and [pass the line forward](dialogue-editor.md#hand-a-line-to-a-reviewer) according to your role. |
| Play the latest edit | Choose **Open project**. In the header select [Apply translation](export-and-patch.md#apply-translation-to-your-game). Choose the game EXE, check **Run game** and click **Apply** on the local Windows PC. |
| Prepare a release | Open the project and choose [Create patch → Create package → Download ZIP](export-and-patch.md#create-a-patch-for-players). |

The last two actions require administrator access and a supported native game import. If you have a loose script or workbook, [export the translated document](export-and-patch.md#download-files).

## Create, move or remove a project

| Goal | Start here |
| --- | --- |
| Start from a game or original files | [New project](../getting-started/first-project.md) |
| Continue someone else's editable project ZIP | [Import project](export-and-patch.md#portable-project-packages) |
| Bring changed source files into the current project | [Project settings → Tools → Review import](../administration/settings.md#review-source-changes) |
| Invite another translator to the same copy | [Share a project link](../administration/users-and-sharing.md#share-a-project-link) |
| Give the finished translation to a player | [Build a player patch](export-and-patch.md#create-a-patch-for-players) and include [installation steps](export-and-patch.md#install-a-player-patch) |

### Before you delete

Only use **Delete** after checking the project name and folder. Export a project package if you need an editable copy. For recovery of the whole installation, [make and verify a backup](../operations/backups-and-updates.md#create-and-verify). **Delete draft** discards unfinished setup. Closing or filtering the list leaves your projects in place.

An administrator deleting a finished project sees a separate **Also delete the ScriptNeko project folder** choice. Leaving it clear keeps the folder, but the project record and its work are still removed. Cancel the confirmation if you are unsure which copy you selected.

## Your account and language

Open the initials at the top of the page. Check the account name and role before signing out, changing the interface language or [changing your password](../administration/users-and-sharing.md#change-a-password). The language of these menus is independent of the [language you translate into](../reference/interface-languages.md#ui-language-is-separate-from-project-language).

For **project** languages, cover and file formats, open the project and choose [Settings](../administration/settings.md#project-settings). For defaults across the installation, an administrator opens [Settings on the Projects page](../administration/settings.md#global-sections).
