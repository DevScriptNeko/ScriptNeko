# Project AI assistant

[Manual index](../README.md) · [AI teams](ai-teams.md) · [MCP](mcp.md)

The assistant beside human chat uses an enabled provider plugin and your
installation's API credentials. It does not need MCP or public HTTPS.

**Already have access?** [Review one dialogue](#review-one-dialogue) in the editor. If you want to ask a teammate instead, use [human chat](collaboration.md). The assistant has a separate, private conversation.

## Enable and configure

1. As an administrator, open **Global settings → Translation → AI providers**.
   Enable a compatible provider, set its API key and model, then choose
   **Save plugin**. Chat lists enabled providers that support an output limit.
2. Open **Translation → AI chat**. Select **Enable AI chat**, choose a default
   provider and model, set budgets and save. Leave the model empty to use
   the provider's configured model.
3. Check that the **AI chat** module is available. Administrators have access
   by default. For another member, open **Project settings → Team and roles**,
   select **Allow AI chat**, review **Shared AI limits** and choose
   **Save AI chat permission**.
4. Open a project and look for the speech bubble with a sparkle in the header. Check that it opens **Project assistant**. The plain speech bubble opens human chat. Either button may be hidden independently. If the AI button is missing, check both [module switches and the member grant](../administration/users-and-sharing.md#check-a-teammates-access).

One login can approve chat costs for several messages. Each separate browser login needs its own approval. Messages can contain up to 4,000 characters.

## Review one dialogue

In this example, someone shortened the French line “Il fait chaud dehors.” to “It is hot.” The word “outside” is missing.

1. In the [dialogue editor](dialogue-editor.md), open a file, select one line and wait until your latest edit is saved.
2. Open **Project assistant** using the bubble with a sparkle in the header. Verify your provider and model in **AI chat options**. Check the message and approve possible charges for this login. Try “Compare this translation to the source. Restore the missing location and keep all control codes.”
3. Choose **Send** once. **Queued** means the turn is waiting. **Thinking** means a request is in progress. You can choose **Cancel turn**, although a sent request can still incur charges.
4. Read the explanation. If **Translation suggestions** appears, compare **Current translation** with **Suggested translation**. New suggestions are checked by default. Clear any you do not want before choosing **Apply selected dialogue changes**. Confirm the count. If you only wanted advice, skip **Apply**.
5. Check the saved line in the editor. If a teammate changed it or it became locked, review the current revision before asking again.

**For advice only**, read the reply and close the panel. You can compare the saved line in the editor without choosing **Apply**. The model request may still cost money.

A reply in ordinary text can be useful without any selectable action. For a larger automated pass, use the [AI team](ai-teams.md). Team results can be saved automatically.

## Ask useful questions

- “Open the file BAD_04.cst.json.”
- “Check the ten most recently edited dialogues for inconsistent terminology.”
- “What changed in this project this week?”
- “Find open tasks about this character and explain their latest replies.”
- “Find graphics tagged menu and suggest the next localization steps.”

The assistant can look up accessible dialogues, glossary terms, tags,
tasks, replies, activity and graphics. It sends relevant context to your chosen
provider. The built-in **This week's progress** shortcut uses the period from
Monday at midnight in your browser's time zone to the time you send the message.
Current totals and edits made during that period answer different questions.

When an answer includes a verified navigation target for a dialogue, document,
graphic, task or available project module, the assistant opens it automatically
after the server rechecks access. Reopening chat history does not repeat it.
Suggested edits still need your approval.
Unsaved dialogue, task or graphic work can block the move. Resolve that work
before requesting another navigation.

When sending from the dialogue editor, the assistant receives the selected
dialogue's saved source and translation, speaker, document and revision. It
reads these through the same project permissions as other dialogue tools.
The message keeps that selection even if you later navigate to another entry.
An unsaved edit must finish saving before its saved version is reviewed.

Use **AI chat options → Your buttons** to add up to 40 custom prompts and
edit or remove the built-in examples. Buttons are stored in this browser for
your account across projects. A button only fills the message. Review it
before choosing **Send**.

### Save a reusable question

Open **AI chat options → Your buttons → Add button**. Fill in **Button name** and **Message**, then choose **Save button**. For example, name it “Check speaker voice” and ask for a comparison with the character's approved context. Choose the button to fill the message, adjust the request and send it when ready. Use **Edit** or **Delete** to maintain this list.

For a quick starting point, choose **Review last 10 dialogues**. It refers to recently modified dialogues. To revisit an earlier reply in this project, use **Load older messages**.

## Working with images

- To discuss an existing image, select a version in **Graphics** and choose
  **Analyze with AI**. Check the selected model and prompt. Sending the
  message shares a reduced preview without metadata with a vision model.
- To prepare a new graphic or version, use the paperclip. Graphics editors
  can select one PNG or JPEG up to 32 MiB. Wait for verification. Unused
  uploads expire and a prepared file stays private until you approve an action.

### Approve an image edit in two steps

1. Check the selected version or wait for the prepared upload to show **Ready**. Use **Remove selected image** or **Remove prepared image** if you picked the wrong file. If image input is unsupported, change to a compatible model before sending.
2. Ask for the change. Inspect **Exact action details**, including the intended graphic, model and instruction. A text correction updates project data. **Edit image using AI** requests new pixels and can cost extra.
3. New permitted graphics actions can be checked already. Clear every action you do not want. Verify that only the image edit remains selected, approve its separate charges and choose **Approve selected actions**. Check the number of actions in the confirmation. Wait for **Ready for approval**. A provider outcome marked unconfirmed requires checking the existing operation and usage before starting another paid edit.
4. Compare the **Generated image preview** with the original. Check spelling, dimensions and background. Choose **Approve as a new localized version** only if you want to keep it. This saves the version without a second generation call. Use the normal [graphics review process](graphics.md) to review the saved version.

Other actions may change metadata, assign tags, link tasks, review versions or archive assets. Check each selected item. An action to permanently delete image data is irreversible.

## Suggested changes

| Action | Required decision |
| --- | --- |
| Answer a question | Approve bounded chat costs once for the current login |
| Save translation suggestions | Select the changes, choose **Apply selected dialogue changes** and confirm. This writes directly to the dialogues. |
| Change tags | Review the list and choose **Apply suggested tags** |
| Change graphics, add a comment or create a linked task | Check the selected actions and choose **Approve selected actions** |
| Generate edited pixels | Separately approve the declared image provider/model cost |
| Publish a generated image | Review the private preview and approve it as a localized version |

The assistant cannot independently approve its own suggestions, invent project
identities, choose arbitrary filesystem paths or execute SQL. Current roles,
locks, source versions and revisions are rechecked. If the text or image changed,
request a fresh suggestion.

## Budgets and privacy

Open **Limits** in the compact chat header to see the remaining call and token
allowances in a popover. Click outside it or press **Escape** to close it.

Limits reset at UTC calendar boundaries. Installation and account limits
apply across projects, including administrator use. A member can have an
additional project limit. The tightest applicable allowance wins.

| Scope | Calls per day | Tokens per day | Tokens per month |
| --- | --- | --- | --- |
| Installation defaults | 2,000 | 10,000,000 | 100,000,000 |
| Account defaults | 200 | 1,000,000 | 10,000,000 |
| New member defaults | 200 | 1,000,000 | 10,000,000 |

The default response cap is 2,048 tokens per call. Check the provider's
own billing controls separately. Paid image edits also use the shared
allowance and require additional permissions.

One message authorizes at most two model calls. Once a request is dispatched, closing or
cancelling the chat cannot undo its provider charge. Unknown outcomes keep their
reservation and are not automatically sent again.

If **Send** is unavailable, check the selected provider, session approval,
remaining limits and any pending turn. A request can exceed the remaining
allowance before a call starts because ScriptNeko reserves input and output
tokens together. Shorten the request or reduce the attached context. If a
save is unconfirmed, use **Check the same operation** to recover its result.

If the allowance is blocked by earlier unreconciled use, ask the installation administrator to check the recorded usage. Clearing the conversation will not release a reservation. If the provider is unavailable, choose an enabled alternative in **AI chat options**. A missing project module can independently prevent the assistant from retrieving its data.

Conversation history is private to its initiating account. It is excluded from
project packages and support diagnostics. Applied edits and published comments
become shared project content. **Clear private conversation** does not
erase usage obligations or another account's history.
