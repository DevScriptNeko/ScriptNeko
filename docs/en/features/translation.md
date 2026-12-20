# Translation providers and file jobs

[Manual index](../README.md) · [AI teams](ai-teams.md)

Open **Translator → Files and logs** for the file/batch translation pipeline. It is
separate from an assistant conversation or a role-based AI Team run.
**Administrators manage AI jobs and view their logs.** Other members with
access can view project files and saved translations. Finish the file format
and settings of a draft project before starting jobs.

## Choose the right tool

| Goal | Start here | What happens |
| --- | --- | --- |
| Test a prompt on a line | **Settings → Translation → Translation sample** | One potentially paid test. The dialogue stays unchanged. |
| Translate a whole file or a selection of files | **Translator → Files and logs** | File jobs save translations in batches. |
| Check a passage with several roles | [AI team](ai-teams.md) | The last enabled role can save changes automatically. |
| Review changes one by one | [Project assistant](ai-assistant.md) | Select and approve the suggestions you want. |
| Automate several stages including a patch | [Madman](madman.md) | Approve a bounded project plan with its own limits. |
| Work without a model | [Dialogue editor](dialogue-editor.md) | Edit the selected translation directly. |

## Configure once

1. Open **Global settings → Translation → AI providers**. Choose **Configure** for the provider, enter the required credentials and model, select **Enabled** and click **Save plugin**.
2. Open **Project settings → General** to check the provider and language pair. A native profile may set the languages for you. Set up [characters, story context and glossary](terminology-and-context.md) in the project. Open **Project settings → Translation** for instructions and the sample.
3. Select **Use the default project prompt** to inherit the installation default,
   or write your own instructions. Loading a preset replaces the draft prompt.
   The technical prompt and required response format apply separately.
4. Under **Translation sample**, enter an optional key and click **Load sample**.
   **Translate sample** makes one potentially billable provider call with the
   form’s instructions and languages. It leaves the dialogue unchanged. Review
   the result, then click **Save configuration** before running jobs.

Only enabled providers with the required capabilities appear in the project.
Check the provider account for access and billing. Administrators can review
batch delay, timeouts, retry limits and parallel jobs under **Global settings →
Translation → Translation parameters**.

## Run and monitor

**Before starting a job, protect your existing work.** A file job can send lines that already have a manual translation and replace those translations with a provider response. A fresh run can incur charges. Save a [project package](export-and-patch.md#portable-project-packages) or make a [backup](../operations/backups-and-updates.md) before processing files you have edited. To try the model without changing dialogue, use **Translate sample** above.

The file bar counts saved lines, including manual edits. **Not started** refers to the translation job. A file can already contain translations before you start the first AI batch. Check the job status and batch history to see whether a run is in progress.

**Choose one scope.** Each option below can start a separate job. Check for **Source missing** first. Restore missing originals or inspect [Project settings → Tools](../administration/settings.md#use-project-tools) before continuing.

### One file

1. Use **Search files** and **AI job status** to find a short file. Check the provider and your backup.
2. Select **Start file** once in the row. Watch the status on that row. **Running** means work is still in progress, even if all units have returned.
3. In the example, **04_Starlight.json** has six of twelve lines saved. Open **View AI history** from that file’s actions menu. Compare the sent text with the result in a completed batch.
4. When the job shows **Completed**, choose **Open in editor** and verify a saved line, its speaker, names and control codes. Stop here if that was the only file you wanted.

### A selection of files

The header checkbox selects eligible files on the current page. Selection can survive filtering and page changes. Choose **Clear selection** to start with an empty list. Select the required files and check the count. Deselect any completed or cancelled files you want to preserve. Including them can start fresh jobs after a cost warning.

Choose **Start selected** once. ScriptNeko submits the file commands in order. If the operation stops early, inspect the first unconfirmed file and the remaining selection before retrying.

### The whole project

**Start translation** uses the project scope even with a filtered table. Choose it only if you intend to run the project queue. Read the project, provider and file count in the confirmation window. Cancel if the scope is wider than intended or the provider is missing. In the example, searching for Starlight narrows the rows on screen. The confirmation still counts all four files, and the empty provider field means you should stop and check the project settings.

### Pause or cancel

Use **Pause file**, **Pause selected** or **Pause translation** to stop further
work in that scope. **Cancel job** lets an active provider call finish before
stopping. A provider may still charge for a dispatched request.

### Match the action to the job status

| Status | What to do |
| --- | --- |
| Queued or Running | Let the job progress or pause it. Refresh the list if updates stop. |
| Paused | Choose **Resume file** for that job or **Resume translation** for the project. |
| Export pending | Use **Resume file** to continue the pending work. Check the result before starting over. |
| Failed or Response unconfirmed | Read the attempt details and check possible charges before **Retry AI job**. |
| Completed or Cancelled | Open the file in the editor. **Translate again** starts a fresh job and may incur new charges. |

## Read a batch and its attempts

The example below shows a separate English-to-Polish test file with a simulated response. **Running** and **100%** can appear together while the job finishes. Wait for the final job status before starting anything else.

A batch contains a group of dialogues. One batch can have several requests if a call was retried. To see which text went out and which answer came back, follow one batch through its attempts.

1. Open a file's actions menu and choose **View AI history**. Check the file filter under **Translation history**. Use **Errors** to narrow the list, then **All batches** to see successful attempts in context.
2. Expand a batch. Compare **Character**, **Sent** and **Translation**. A row still waiting for a response or being saved may have no translation yet.
3. Open **Batch details**. Under **Request attempt**, select the attempt by number and state. Compare timestamps, provider, reported token use and any error code before retrying.
4. Inspect the available system message, sent dialogue, provider parameters, response text and parsed translations. Use **Copy** only for the section you need. **Reload details** reads the existing record without making another provider call.

Older attempts can lack response text or detailed exchanges because of history retention. Check the saved translation in the editor. Review copied logs or screenshots for game text and instructions before sharing them.

## If the connection drops

- **Confirm pending command** repeats the same file command to check whether
  the server accepted it. For a pending project start, use **Continue confirmed
  scope**. Discarding a local command cannot undo work already accepted.
- **Response unconfirmed** means a provider may have processed the request.
  Check job history and provider billing before choosing **Retry AI job** or
  **Translate again**. Both may trigger another paid request.

If a pause was unconfirmed, use **Confirm pending pause**. Finish pending file commands before a project-wide action. When a pending command belongs to another project, return to **Projects** and reopen the affected project. **Discard local command** removes the local record only. If browser storage is blocked, restore access to it and check the existing job before sending anything new.

## Quality and scope

- Preserve control codes, placeholders and protected tokens required by the
  format/profile. A natural-language result can still be invalid for the game.
- Context and terminology improve consistency but do not prove correctness.
- Token counters show reported use or reservations. Check the provider account
  for the remaining balance. Limits differ across AI workflows.
- Review names, UI strings, branches, line limits and fonts in the actual game.

Use [AI Teams](ai-teams.md) to assign translation, proofreading and context
review to separate roles. [Madman](madman.md) combines those services and
delivery in an experimental plan. Ask the [assistant](ai-assistant.md) about
project data or review its proposed changes. Check files and versions before
[exporting](export-and-patch.md).
