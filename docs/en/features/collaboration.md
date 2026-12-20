# Collaboration, chat and notes

[Manual index](../README.md) · [Permissions](../administration/users-and-sharing.md) · [Personal notes](#notes-and-references)

Choose where to write based on who should see the message and whether it
needs follow-up.

| Goal | Where to write |
| --- | --- |
| Ask about a particular line | [Editor → Comments](dialogue-editor.md#discuss-a-line-and-attach-a-screenshot) |
| Discuss an image version | [Graphics → Comments](graphics.md#discussion-formats-and-limits) |
| Assign work, collect votes or track a decision | [Tasks](tasks.md) |
| Ask a person or group a quick question | **Chat** |
| Keep a private reminder on this device | **Notes** |

## Human chat

Sign in and choose the speech bubble beside the bell in the project toolbar. On a [phone](small-screens.md#open-project-tools), use **Menu → Chat**. A guest link does not give access to chat. The project determines which contacts you
can reach. **Direct messages follow the two accounts across projects.** If
you share two projects, both open the same direct conversation. Group
history belongs to one project.

### Agree on a line with a teammate

Grace is translating **Moon Archive**. Jack is checking the title card. They need the same name for a landmark in the dialogue and the artwork.

1. Choose Jack under **People**. If no groups exist, you may see just a list of names. To write to a project group, select a conversation under **Groups**. Check the recipient at the top of the window.

2. Give the project, file and key. Grace sends “Moon Archive · 01_Lighthouse.json · #54.660” and asks “Jack, should we use ‘the Beacon’ or ‘the old lighthouse’ here?” Press **Enter** or choose **Send**. **Shift+Enter** inserts a line break. **Emoji** inserts a character in your draft.

3. Jack checks the title card and replies “Use ‘the old lighthouse’. It matches the chapter title.” To check his answer in context, open **Editor → 01_Lighthouse.json**, then select **#54.660** in the message. Verify that **Mira** is speaking. A numeric shortcut searches the open list, even when a direct message came from another project.

4. Record the decision where the next translator can see it. Save the agreed wording in **Translation**. Under **Comments**, write “@Jack We agreed on ‘the old lighthouse’ for #54.660. Please check the title card too.” Choose **Send**. Add the term to the [project glossary](terminology-and-context.md#glossary). For a named reviewer and a checklist, [create a linked task](tasks.md#create-a-task-someone-can-finish).

### Find or recover a conversation

Choose **Older messages** for earlier history. **Minimize conversation** keeps a thread close at hand while translating. **Esc** dismisses the emoji picker first and then closes the active window.

If sending was not confirmed, choose **Retry the same message** to check the original send before typing a second copy.

Several windows can stay open. On a small screen, switch conversations
through the chat controls. Your own messages do not add to your unread count.
The sound control mutes or enables chat audio. Some browsers require a click
before they play sounds.

### Create or change a project group

An administrator can choose **New group** (the plus sign), enter **Chapter 1 review**, select **Jack** and choose **Create group**. Look for the new conversation under **Groups**. Open the group conversation, choose
**Manage group**, review **Members** and save changes. If another administrator
changed the group, check the current membership with **Reload current group**
before trying again. **Delete group** permanently removes the group and its
messages.

If chat is missing, check your signed-in account, project membership and
module access. An administrator can also check **Project settings → Access →
Chat**. Disabling chat preserves conversation history. The
[AI assistant](ai-assistant.md) has its own conversations.

## Notifications and activity

Open the bell to check **Notifications**. Select a notification to mark it read and open its target. When Jack selects the mention from Grace, the editor opens the corresponding dialogue. Select **Comments** to read the thread and send a reply. If an item is unavailable, check your access and
whether the task or dialogue still exists. Scroll for earlier notifications
or use **Load older notifications**. **Mark all read** clears your notification
count. Chat keeps its own read state.

If the connection drops, reopen the list. When offered, use **Retry previous
mark all** to confirm the previous request. New notifications may have arrived
in the meantime.

Open **Activity** in the project toolbar to see recent edits and comments across the project.
The cards show an author, a time and a short excerpt. For edits, compare the
old and new text. Select the file and key on a card to jump to the full line.
Scroll to load more. For all recorded changes to one dialogue, open
**Editor → Edit history**. For translation provider requests, see
[Translation](translation.md).

## Presence

The avatars in the project toolbar represent other participants. When
signed in, select a person’s avatar to see their name and current location.
Use **Wave** for a quick greeting or **Start chat** when available. Press
**Esc** to close the menu.

An AI role has its own icon while it works. A batch indicator can mean that
the current line is one of several under analysis. Human chat controls are
unavailable for those icons. Check **Filter → Being edited** in the editor
to find active work. Presence never reserves a line. If two people save
different edits, [compare both versions](dialogue-editor.md#resolve-a-save-conflict).

## Notes and references

Open **Notes** on the edge of the editor or use **Notes** on a small screen.
Type a plain-text reminder. The panel saves as you type. **Maximize** expands
the writing area. **Restore** or **Esc** returns it to its original size.
**Done** collapses the panel. **Clear** asks for confirmation before replacing
the saved text with an empty note.

A numeric reference such as `#12` or `#54.660` creates a shortcut below the
note. Open the intended file first. The shortcut looks for a matching key
in the open list. A whole number can also select the line at that position
if the exact key is missing. Verify the speaker and key before changing text.

### Keep a local note safe

Signed-in notes belong to this browser, installation, account and project.
Guest notes last only for the tab session. Clearing site data can remove
notes. They do not sync across devices or travel in a project package.

- If another tab changes the note, copy your draft before choosing **Load saved
  version** to discard it or **Save my version** to replace the other tab’s text.
- If the panel reports a storage problem, keep it open and copy your text.
  Use **Retry** after restoring storage. Sharing a saved note between tabs
  requires HTTPS or localhost and browser support for Web Locks.
- An administrator with an empty note may see **Import older browser notes**.
  Check the destination and the selected text carefully. Ownership of old
  records is unverified. **Copy text to my notes** keeps the original records.

### Mention a teammate or link a resource

| Where you write | What works |
| --- | --- |
| Chat | Select a numeric dialogue reference such as `#54.660`. Add the project and filename as plain text. Choose the recipient or group before sending. |
| Dialogue comments | Use `#54.660` for the open file, `@` to mention a teammate and the graphics picker where available. |
| Notes | Use `#54.660` to return to a line. Personal reminders do not notify teammates. |
| Task discussion | Use the mention picker or the graphics picker. For a permanent link to a dialogue, start the task on that line. |

For a dialogue reference in chat, dialogue comments or notes, open the correct file first. A dotted key must match exactly. A whole number can also open a position in the current list when no key matches. Check the speaker and key before editing. If the link cannot find a line, clear restrictive filters and use [Search across files](dialogue-editor.md#search-across-files).

In fields with a mention picker, type `@` and part of a name, then select the person. Use `@all` only for a message relevant to everyone.

To link a graphic, type `$`, search by name and choose the matching image.
Use **↑** and **↓** to move through suggestions, **Enter** to insert and
**Esc** to dismiss the picker. Keep the inserted reference intact even if
the stored identifier looks longer than the image name. A link does not
grant access to the project or the linked module.
