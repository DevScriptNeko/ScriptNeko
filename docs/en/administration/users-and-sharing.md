# Accounts, permissions and sharing

[Manual index](../README.md) · [Server deployment](../operations/server.md)

Use individual accounts. Administrators configure the installation and project
access. Membership, modules and action roles determine a collaborator's work.

## Open a shared project

[Sign in and start translating](../getting-started/shared-project.md) with an invitation link. The guide covers member accounts, guest access and saving your first edit.

| I need someone to… | First choice |
| --- | --- |
| Edit a few lines without an account | Use a [private editing link](#share-a-project-link) with a short validity period. |
| Work on tasks and review translations over time | Create a **User** and [add them to the team](#give-access-deliberately). |
| Translate pictures or approve new versions | Grant the appropriate graphics role and check both Graphics module switches. |
| See progress without working in the project | Review the [public statistics option](#control-project-features-and-downloads) and the information it exposes. |

## Permission layers

| Layer | What it controls |
| --- | --- |
| Active account/session | Whether the signed-in identity can act |
| Project membership or explicit guest policy | Which project content can be reached |
| Account module ceiling | Which modules an account may use across its projects |
| Project module switch | Which modules are enabled for this project |
| Action roles/grants | Which read, edit, review or paid-AI actions are allowed |
| Current resource/revision | Whether this exact command is still applicable |

Effective module availability is the intersection of project and account
settings. A checked module box never grants membership or an editing role.
Administrators bypass ordinary account module ceilings but still encounter
disabled project modules and source/revision checks.

The module list covers Dialogues, Tasks, Translation and AI team, Characters,
Glossary, Statistics, Graphics, [Videos](../features/videos.md), Chat, AI chat
and Notes. Graphics and Chat use the same project switches as their feature
settings. When neither flag has been set, Graphics defaults off and Chat on.

Projects and accounts with a module list saved before Videos was available
keep it off until an administrator enables it. A project or account without
a saved list uses the default module permissions. Video files from native
imports are available only to administrators. Other members can attach the
same video locally and work with shared project subtitles.

## Give access deliberately

1. In **Global settings → Users**, choose **Create new account** and supply
   a username and initial password of 15–1,024 characters. Set **Account type** to **User** for a collaborator. **Admin** grants installation-wide privileges. Choose **Create**. Use **Activate** for an inactive account.
2. Inside the project, open **Settings → Team and roles**. Choose an active
   account under **Add user** and select **Add to team**.
3. Select the required roles and choose **Save roles**. Membership alone
   allows reading accessible dialogue data without granting text edits.
4. For assistant access, select **Allow AI chat**, review **Shared AI limits**
   and choose **Save AI chat permission**. These limits also cover paid image
   editing. The two features require separate permissions.
5. Under **Global settings → Users → Module access**, choose **Accounts**
   or **Projects**, select the subject, change the checkboxes and save.
   Check both sets of switches if a module remains unavailable.

| Role or grant | Effect |
| --- | --- |
| Translator | Translate dialogues and mark files up to **Translated** |
| Proofreader | Review dialogue and mark files up to **Edited** |
| Editor | Edit dialogue and mark files up to **Approved** |
| Graphics editor | Import graphics, add versions and edit localization data |
| Graphics reviewer | Approve versions or request changes |
| AI — image editing (paid) | Start paid edits within budget. The member also needs **Graphics editor**. |
| AI chat | Use the [assistant](../features/ai-assistant.md) with a configured provider. Saving changes still requires the corresponding editing permissions. |

Use **Revoke access** to remove a member from the project. Use **Deactivate**
in **Users** to suspend the account across the installation. Earlier edits
remain in the project.

### Check a teammate's access

Ask the teammate to sign in with their own account and open the project. Have them inspect a sample line, then try their intended action. Administrator access can hide restrictions that affect ordinary users.

| Problem | Check in this order |
| --- | --- |
| Project is missing | Account is active, correct installation, member appears under **Team and roles** |
| A tab is missing | Both project and account switches in **Module access**, then refresh the teammate's page |
| A line opens but cannot be edited | Saved project roles, dialogue lock and current revision |
| Graphics open but approval is unavailable | **Graphics reviewer**, the current localized version and its review state |
| AI chat is unavailable | Global **Enable AI chat**, enabled provider, project and account module switches, **Allow AI chat**, then remaining shared limits |
| File job buttons or team start are absent | These controls require administrator access. The human Translator role alone does not grant paid job controls. |

Use **View role descriptions** for the role list and **Refresh team** to reread it. **Retry access** resubmits the previous role selection after a missing response. AI chat access has its own **Confirm the pending permission change** action. If another administrator changed module settings first, compare the reloaded values before saving again.

### Manage roles from the account list

For several changes at once, use **Settings → Team and roles** inside the project. Review all six roles together, then choose **Save roles**. Saving an empty selection removes project access.

For a single change, go to **Global settings → Users** and select a project beside the account. Draft projects are omitted. **Every checkbox saves immediately.** The list includes three dialogue roles and three graphics roles. If you are switching someone's only role, add the new one before clearing the old one. Removing the last role revokes project access.

For example, to let an illustrator also translate dialogue, leave **Graphics editor** selected and check **Translator**. Wait for the account list to refresh. Check that both boxes are still selected. A paid image editor also needs **Graphics editor**. Manage **AI chat** separately in the project's **Team and roles** panel.

After **Revoke access**, earlier explicit project roles can still be present when the person rejoins. Recheck the complete selection and the separate AI chat grant before they resume work.

## Share a project link

Creating a project? [Invite translators through Cloudflare in the wizard](../getting-started/first-project.md#invite-translators-through-cloudflare).

For an existing project, an administrator opens **Share** in the editor header. Opening the dialog
only checks the current settings. Choose **Who can access** before saving.

| Choice | What the recipient needs |
| --- | --- |
| Project members with an account | Sign in with an assigned account. Use **Manage people** to change membership. |
| Anyone with the private link | The complete link. Choose 7, 30 (default) or 90 days of validity. |
| Anyone with the password | The project address and a password of 15–1,024 characters. Leave the field empty to retain an existing password. Send the password separately. |

### Invite a regular team member

Choose **Project members with an account**. Use **Manage people** to check the account and assigned roles. The recipient signs in with their own account. Ask them to verify a sample edit using the [shared project walkthrough](../getting-started/shared-project.md).

### Invite a guest for a short review

1. Choose **Anyone with the private link** and select **7 days** for a short review. Keep ordinary passwordless **Guest editing** off under **Settings → Access**. It would also let people edit through the ordinary project address.
2. Decide whether the recipient can reach your installation. A local address on your own computer will not work on a teammate's machine. Review the public address option below if you need it.
3. Choose **Save access and generate link**. Copy the full private link while it is visible. Send it only to your reviewer.
4. Ask the reviewer to open the invitation in a private window and check one saved edit. Verify that downloads are unavailable if you left guest downloads off.
5. When the review ends, use **Share → Revoke guest access** and test the old invitation again. Check that your signed-in project members still have access.

For a public address, you can select **Public HTTPS link through Cloudflare**
when the Quick Tunnel plugin is enabled. Choose **Save access and generate
link** and copy the result. A tunnel exposes the host publicly and its address
can change after restart. For ongoing hosting, use a stable HTTPS address
and the [team deployment profile](../operations/server.md).

**Copy a private link while it is displayed.** Its secret is shown only once.
Generating a replacement invalidates the previous link and its sessions.
**Revoke guest access** disables guest editing and revokes the private link
while preserving member access.

Guest links and passwords allow dialogue editing without granting paid AI or
administration. In **Settings → Access**, check **Guest editing** separately.
Enabling it without a password opens dialogue editing to anyone with the
ordinary project address. Review the separate download permissions before
sharing. A private editing link alone does not authorize file downloads.

### Replace a lost private link

Open **Settings → Access → People with the link**. Review the current expiry, set **Link validity** and choose **Generate link**. Copy the replacement immediately. Send the full address only to the intended people and tell them to stop using the old one. **Revoke link** disables that private link. To end guest editing altogether, use **Share → Revoke guest access** and check the resulting access state.

A temporary public URL changes how the server can be reached. The account, guest password or private link controls who can edit. If the tunnel address changes, check the current address and access option before sending a fresh invitation.

## Control project features and downloads

Open **Settings → Access** and review each of these separately.

- **Guest editing** allows dialogue work without an account. Use **Set** to save an optional guest password. Clearing a password while open guest editing remains enabled can leave the ordinary project address accessible to anyone who has it.
- **Stats page** can expose project statistics without a login. Check the [statistics view](../features/statistics.md) for names and progress before making it public.
- **Image uploads** allows signed-in users to upload images where supported. The [Graphics module](../features/graphics.md) and its editing roles are separate checks.
- **Chat** controls chat for signed-in users. Personal module restrictions still apply.
- **Downloading files** controls **Download files** for logged-in users and guests separately. Administrators retain download access. Check this setting before sending a guest link.

## Change a password

Use **Change password** in the account menu. Enter the current password and
the new password twice. Choose **Save password**, then sign in again on
your devices. An administrator can use **Reset password** under **Users**
for another account.

## Privacy boundaries

Human direct messages and private assistant conversations are not ordinary
project exports. Shared comments, task replies and published AI proposals are
project content. Public statistics can reveal contributor names. Review the
scope before sending a project package, report or patch.

## Forgotten administrator password

Recovery requires operating-system access to the host and the correct data
directory. It is deliberately unavailable through an anonymous web endpoint.

1. Stop ScriptNeko. Recovery refuses a data directory owned by a running process.
2. Back up the selected data directory.
3. Run the local recovery command. Enter the new password twice. It is hidden
   and is never a command-line argument. Use the actual administrator username.
4. Start ScriptNeko and sign in with the new password.

### Windows offline package

```powershell
.\ScriptNeko.exe --data-dir 'D:\ScriptNeko data' --reset-admin-password --admin-username admin
```

### Linux offline package or stopped team server

```sh
sh Start.sh --data-dir /srv/scriptneko/data --reset-admin-password --admin-username admin
```

### Source checkout

Use `.venv/Scripts/python.exe app.py` on
Windows or `.venv/bin/python app.py` on Linux with the same arguments. These
commands require the administrator's actual username, which may differ from
`admin`. Run recovery as the account that owns the installation data.

Passwords require 15–1,024 Unicode characters. The reset updates
only the selected administrator, revokes their old browser sessions and MCP
OAuth grants, and preserves projects, other accounts and memberships. An
inactive administrator requires the additional explicit `--reactivate-admin`
flag. Recovery never promotes an ordinary account to administrator and never
creates a replacement account when the username or data directory is wrong.

The dedicated `tools/reset_admin_password.py` exposes the same offline action
with `--username` and `--reactivate` flags. Keep host/data-directory permissions
restricted because control of these files gives control of the installation.
