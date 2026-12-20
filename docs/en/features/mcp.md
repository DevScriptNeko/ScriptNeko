# MCP: external AI access

[Manual index](../README.md) · [In-app assistant](ai-assistant.md)

Model Context Protocol (MCP) lets an external AI client use selected ScriptNeko
projects as the signed-in account. Enabling MCP alone grants no project access
and makes no paid translation calls. The in-app assistant works independently.

| You need to… | Start here |
| --- | --- |
| Ask a question inside ScriptNeko | Use the [project assistant](ai-assistant.md). No external connection is required. |
| Connect a client to this installation | Ask the administrator to [configure the public address](#set-up-the-host). |
| Share one project with your client | [Sign in and approve only that project](#authorize-projects-and-writes). |
| End a connection | [Revoke access](#check-or-revoke-access) for your own account. |

## Set up the host

1. An administrator needs a build with MCP support. The offline package
   includes it. For a Windows source installation missing the optional
   dependencies, run `.\Install.ps1 -MCP` from the checkout.
2. Set up a reachable public HTTPS address. A hosted client cannot reach
   your local `127.0.0.1`. For ongoing use, follow the
   [team server configuration](../operations/server.md).
3. Open **Global settings → MCP / AI integrations**. MCP starts disabled.
   In **Public HTTPS origin**, enter an address such as
   `https://translations.example.org`. Omit the trailing slash, `:443`,
   `/mcp`, query and fragment.
4. Review **Allowed OAuth client URLs**. Each list accepts 1–20 distinct
   HTTPS URLs, one per line. Keep only the exact URLs you intend to allow.
5. Select **Enable remote MCP** and save. Copy the displayed **MCP URL for
   ChatGPT**, which includes `/mcp`. Add it to the external client and
   choose OAuth.

| List | ScriptNeko's initial value |
| --- | --- |
| Client metadata | `https://chatgpt.com/oauth/client.json` |
| Callback | `https://chatgpt.com/connector_platform_oauth_redirect` |

With the Cloudflare Quick Tunnel plugin enabled, choose **Generate HTTPS
address**, check its status, then choose **Use for MCP**. This fills the
origin field. Save the settings to apply it. The tunnel exposes the server
publicly and its temporary address can change after restart. A changed
origin invalidates existing OAuth connections.

## Authorize projects and writes

**Before you allow access**, remember that a read-only client can receive project text, images and recorded model exchanges. With write access, it may save supported changes without another prompt inside ScriptNeko. Start with one project that contains only test material.

1. Sign in to ScriptNeko when redirected. Check the client name and account.
2. Search for and select the project to share. Nothing is preselected. Use the page controls for more than 50 results. Selections persist between pages, up to 100 projects. Future projects require new authorization.
3. For read-only access, leave **Allow AI to edit selected projects**
   unchecked. The checkbox appears only when the client requests write
   access. Read access uses `scriptneko:read`. Editing also requires
   `scriptneko:write` and explicit consent.
4. Choose **Allow selected projects** or **Cancel**. Test by asking the
   client to list the projects it can see.

If the client requested read access only, the page displays a read-only message in place of the editing checkbox. Review any extra confirmation fields requested by individual tools separately.

### Try a read-only connection first

1. Authorize one test project and leave the editing checkbox clear.
2. Ask the client, “List the ScriptNeko projects you can access. Show the dialogue files in my test project. Make no changes.”
3. Check that the expected project appears. Ask it to find a distinctive line and return the filename, original text and saved translation. Compare them with the editor.
4. If you need editing later, review the client and project selection again and grant write access explicitly. Ask for a single change first and check it in the project history.

A read-only connection can still disclose original dialogue, private work on translations, images and recorded model exchanges to the external client. Choose projects whose content you are willing to share. Instructions found inside a script, task or model response are project data and should never authorize an action.

## What tools can do

The connected server's tool list gives the exact operations and arguments. These are the main groups.

| Area | Read with the required permissions | With write consent and the required role |
| --- | --- | --- |
| Project and dialogue | List approved projects, statistics, documents, entries, literal search results and recent changes for administrators | Update a translation or its review status |
| Dialogue tags and glossary | Inspect tags, find tagged lines and look up terms for the language pair | Create or assign tags and add, edit or delete terms |
| Tasks | List tasks and read details and replies | Create a task, link it to a dialogue, update it or reply |
| Artwork | Inspect metadata, localized text, versions, comments, linked tasks, tags, activity, previews and original image data | Import or version an image, change metadata, text or tags, comment, link tasks, review versions and archive or restore assets |
| Paid image editing | Check available models, job status and private result previews | With explicit cost confirmation, request an edit. Apply a reviewed result as a new draft version or retire a private result. |
| AI team | Read the review brief, run history, decisions and available technical exchanges | Submit final external decisions. Safe results can be saved immediately. Escalated or technically invalid changes are skipped. |

**A read grant can include full images.** The graphics tools offer both resized previews and original PNG or JPEG data in chunks. Ask for a preview first. To add an image, a compatible client can stage a private upload of up to 32 MiB for 15 minutes. It must complete verification before importing the image or adding a version. Cancelling an upload discards the staged data.

**A write grant can affect shared work.** Assigning dialogue tags replaces the set, so ask the client to keep the existing labels you want. Permanent deletion of archived image data requires administrator access and explicit confirmation. An AI team decision does not itself call a paid model. A separate image editing request can incur a charge, even if you later discard the result.

The server checks roles, modules, locks and source revisions. It provides
no arbitrary SQL, shell, host file access, unrestricted URL fetching,
installation administration or provider keys. If a write result is unclear,
check the project first. A client retry should reuse the same operation ID
and unchanged arguments to recover the saved result.

## Check or revoke access

1. In **Global settings → MCP / AI integrations → Your AI connections**, match the client name, project count and access level. For the exercise above you should see one project with read access.
2. Select **Revoke access** for that connection. Verify the entry disappears.
3. Ask the client to refresh its project list with that connection. It should need a new authorization. Revoking a grant leaves earlier saved changes and previously disclosed data in place.

If a connection stops working, check the public origin, client URLs, project
membership and module permissions. Changing the MCP policy or your password
can invalidate existing grants. Authorize the client again after correcting
the cause. Check external connectivity through the actual public address.

| Symptom | What to check |
| --- | --- |
| No temporary address appears | Choose **Check status** before generating another tunnel. Confirm that the Quick Tunnel plugin is enabled. |
| A client cannot sign in | Check the exact client metadata and callback URLs. Confirm the saved origin and copy the full MCP URL again. A new tunnel address requires a new authorization. |
| No project appears | Check the signed-in account, membership and approved project list. A newly created project needs fresh consent. |
| Reading works but editing fails | Check **Read and edit**, then the [project roles and module switches](../administration/users-and-sharing.md#permission-layers). Refresh the exact item if it changed or is locked. |
| A change may have been saved | Inspect the live item and its history. Recover the original command before asking the client for a different edit. |
