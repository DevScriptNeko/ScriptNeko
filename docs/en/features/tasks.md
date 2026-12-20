# Tasks

[Manual index](../README.md) · [Polls](#polls) · [Discussion and files](#attachments-and-replies) · [Change history](#check-who-changed-a-task)

Use **Tasks** for work that needs an owner, a deadline or a decision. If the
issue concerns one dialogue or image, start there so the reviewer can return
to the original in one click.

| Starting point | What to choose |
| --- | --- |
| A project-wide job | **Tasks → New task** |
| A specific line | **Editor → Task** on that line. Check **Linked to this dialogue** for existing tasks first |
| An image | **Create task** in [Graphics](graphics.md#work-on-one-asset). Check which version is visible |
| A team decision | **New task → Thread type → Poll** |

## Create a task someone can finish

In **Moon Archive**, Grace and Jack have [agreed on a landmark name](collaboration.md#agree-on-a-line-with-a-teammate). They need to verify that the title card and the spoken line match.

1. Open **01_Lighthouse.json** at **54.660** and choose **Task**. Choose **Task** as the thread type. Enter “Check the lighthouse name” as the title. In **Description**, ask Jack to compare Mira’s line with the English title card and confirm that both use “the old lighthouse”.
2. Choose a **Category**, **Priority** and optional **Due date**. Assign it to **Jack** so it appears in his personal queue. Choose **For everyone** to share the check across the team or **Unassigned** to leave the choice of reviewer open.
3. Enter one label at a time and choose **Add label**. You can use up to 20
   distinct labels. A comma inside a label stays part of that label.
4. Type one checklist item, then choose **Add item** for each step. A single
   item can span several lines. A task can contain up to 50 items.
5. Check the files waiting to be sent, then choose **Create task**. Open the
   resulting task and verify the owner, due date and any linked context.

In the example, use “Read Mira’s line” and “Compare the English title card”. Mark each one as you test it.
Set **Progress (%)** separately from 0 to 100. Checking an item only changes
the checklist count. **Resolved** sets progress to 100%. File and dialogue
stages stay independent.

## Find and update work

As Jack, open **Tasks → All assignees → Assigned to me**. Select **Check the lighthouse name**. For a task assigned to the whole team, choose **Everyone** instead. **Assigned to me** only shows tasks assigned to your account. Clear the assignee filter to include unassigned tasks too.

Search titles and descriptions, then narrow
by status or category. Under **More filters**, combine priority, due date
and label. **Overdue** finds missed deadlines. **Unscheduled** finds tasks
that still need a date. Choose a sort order and use **Refresh tasks** to
keep the current filters while retrieving changes.

- **List** shows compact rows or cards. Use the controls on a row to change
  status or category, or open the row menu to view or edit the task.
  Choose **Tasks per page** to change the page size.
- **Board** groups work by status. Each column has its own pages. If the
  board is unavailable while **Unread** is selected, switch to another
  status first.
- **Project task summary** shows totals across the project. Collapse it to
  fit more tasks on the screen. The sidebar counts open tasks across the
  project, so the count can differ from a filtered list.

Opening a task marks it read for you. In list view you can also check
individual rows or **Select tasks on this page**, then choose **Mark as read**.
Selection only covers the current page. Changing the query or page size
clears it. If the read marker fails to save, reopen the task.

Use **Edit task** to update the title, instructions, assignment, labels,
progress or files, then choose **Save changes**. Use **Set due date** or
**Change due date** for a deadline. Set the status to **In progress** when
you start and **Resolved** when finished. A resolved task remains linked
to its dialogue. In the example, Jack opens the linked line, compares it with the title card, ticks both items and posts “The title card and Mira’s line match.” He sets **Status → Resolved**, returns to the board and checks the **Resolved** column. Use **Delete task** only when authorized and you mean to
remove the record permanently.

## Polls

1. Use the title as the question. Enter 2–10 nonempty, distinct answers.
   Use **Add answer** or **Remove answer** before creating the poll.
   The answer list is fixed after creation.
2. Open the task, select one answer and choose **Vote**. Check **Total votes**
   and the count and percentage beside each answer.
3. Each signed-in participant has one vote. While the poll is open, select
   a different answer and choose **Change vote**, or use **Withdraw vote**.
4. The creator or an administrator can use **Close poll** and **Reopen poll**.
   Summarize the resulting decision in **Discussion** so teammates know
   what to implement. For example, “The Last Beacon won. Use it as the opening scene title.” Closing a poll leaves the original dialogue and artwork unchanged. Assign the actual change to a teammate.

If the result is unconfirmed, use **Retry the same action**. If the results
cannot be verified, refresh the task before relying on the counts.

## Attachments and replies

Open **Discussion**, read the latest replies and use the reply pages for
older messages. Type a response, add an emoji or
[mention a teammate](collaboration.md#mention-a-teammate-or-link-a-resource)
and choose **Send**. A pending reply stays with its task as you move through
the list. Keep the tab open until the send is confirmed.

Click the reaction control on a post to react. To choose another reaction,
hover, tap on a touchscreen or press **↓** on the control. Use the arrow keys
and **Enter** to choose, **Esc** to close. Activating your selected reaction
again removes it. Open the reaction count to see who reacted.

### Include a file or screenshot

Sign in with upload permission. Use **Add JPG/PNG/GIF images**, **Attach files**
or the drop area when composing a task or reply. Remove unwanted files from
the pending list before saving. To add files to the initial post later,
use **Edit task**.

The general file picker also accepts WebP with image previews. Use **Play GIF**
to view an animation. If a preview is unavailable, download the file.
Open **Attachments** to see which files belong to the initial post and which
arrived in replies. **Download all** on the initial post collects its files
and available linked graphics. Check later replies separately.

| Limit | Maximum |
| --- | --- |
| One uploaded file | 8 MiB |
| Task and all replies together | 20 uploaded files and 32 MiB, subject to project quota |
| One image frame | 8,192 pixels per edge and 16 million pixels |
| Animation | 100 frames and 64 million pixels in total |

A linked project graphic uses its existing version. [Graphics](graphics.md)
accepts PNG and JPEG uploads. Task and dialogue permissions do not grant
access to restricted graphics. Inspect **Links** or the linked dialogue
beside the title to return to the source.

## Check who changed a task

1. Open **Activity** inside the task. Search for a user or change value,
   choose an author or specify **From** and **Through** dates. The dates
   use your local time zone. Choose **Apply**.
2. Set 10, 25 or 50 entries per page. Use **Show saved changes** to compare
   **Before** and **After**. Description history contains a preview, length
   and checksum. Read actual reply text under **Discussion**.
3. Use **Clear dates** to remove a date range and **Refresh history** to
   check the latest entries. Recording of activity began in V3.

## Recover after a failed save

If confirmation is missing, keep the draft and use **Retry the same save**
or the retry action for that post. Creating another task or posting again
could create a duplicate. If a newer version conflicts with your edits,
copy your text and keep the original files before choosing **Reload current
version**. Reloading replaces unsaved form fields. Compare the saved state,
reapply only the missing changes and check **Activity**.
