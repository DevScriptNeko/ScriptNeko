# Graphics localization

[Manual index](../README.md) · [Graphics AI](ai-teams.md#graphics-workflow)

Graphics is an optional project module. Enable it in **Project settings → General**
below the project cover. Folder import can select it during setup. Disabling
the module hides access but retains its content.

## Gallery

**Start with the original.** Open **Graphics → Gallery** and search by name, description or text. Combine a status, tag or assignee such as **Assigned to me** and click **Apply**.

- **Imported from a game.** Open the existing thumbnail. Keep the localized version on this asset so the game profile can identify the source. If it is missing, clear filters and check that the imported edition supports the image.
- **New standalone image.** If the original is missing, choose **Files → Import graphics**, select PNG or JPEG files and confirm **Import graphics**. You can also drop files on **Add a graphic**. The project supplies both languages. Adding an unrelated PNG does not link it to a game archive.

For older work, open **Filters**. Set **Archive** to **Archived** or change **Sort**. Use **Clear filters** and **Apply** to start over.

Use [one asset](#work-on-one-asset) to translate a title card,
[AI team](ai-teams.md#graphics-workflow) for a batch, or
[export a ZIP](#export-a-graphics-zip) to deliver approved files.

The gallery supports list/grid views, page size, numbered pagination, file size
and size sorting. Repeatedly click the grid control to cycle its density.
Tick individual images or choose **Select page**. Check the selection count
before exporting. **Clear selection** removes all checks across pages.

## Work on one asset

For this example, open **Lighthouse.png** in Moon Archive. The source says “Le vieux phare”. The agreed English chapter title is “The old lighthouse”.

1. Open a thumbnail. Use left/right arrows or the navigation buttons to move
   between assets. Keyboard navigation also works in the full-screen viewer
   when focus is not in a text field.
2. Choose a thumbnail or an entry under **Versions**. Verify the language
   and version number, then use **Quick actions → Download version** to edit
   that file on your computer. You can also use the [local Windows editor](#edit-in-a-windows-application)
   or [request an image edit](#edit-one-image-with-ai).
3. For a manually edited file, open **Translation → Upload a localized version**.
   Choose the file and click **Upload**. ScriptNeko saves a draft linked to the
   current original. Using **Import graphics** here would create another asset.
4. Select the draft. Open **Compare** and choose **Compare** for a side-by-side
   check, or alternate between **Original** and **Version** on a small screen.
   Use the zoom buttons or **Open fullscreen preview** to inspect fine text.
5. [Submit the draft for review](#work-status-and-approval). If the game
   needs a special image format, [test the conversion](#check-a-replacement-in-game-format)
   first.

### Edit in a Windows application

On the local Windows host, open **Edit in an application**,
use **Choose application** to select the program, then click **Open graphic**. Edit its private working copy and save
to the same filename and PNG/JPEG format. Return to ScriptNeko and click
**Import saved version** to add an unapproved localized version. Saving in
the external program alone does not update the project. Use **Discard working
copy** when you do not want to import it.

The executable is selected explicitly and remembered for your local account.
Use **Change application** to switch editors. If import confirmation is lost,
click **Check result** before importing again. If another user changes the asset
or its source, keep your edits separately and open a fresh working copy.
On a remote server, use the manual download and upload steps above.

### Edit one image with AI

Use **Analyze with AI** to ask about the graphic. To change the image itself,
you need an enabled image editing plugin and either administrator access or
both **Graphics editor** and **AI — image editing** permissions.

1. Choose **Edit image with AI**. Select the **Image editing provider** and
   **Model**. In **What should change?**, specify the replacement wording and
   the parts of the artwork to keep. Check **Keep the original dimensions**
   if the game requires a fixed size.
2. Choose **Check token limit**. Review the reservation and available budget.
   If you agree to the paid request, tick the confirmation box and choose
   **Prepare edited image**.
3. Check **Image editing runs**. If the response was interrupted, choose
   **Check saved operation** before requesting another edit.
4. Inspect the private preview. **Approve and save draft** adds a new version
   for normal review. **Discard private result** removes an unwanted result
   or requests cancellation. Completed paid calls still count.

### Record wording and assign work

In **Details**, fill in **Name**, **Category**, **Assignee**, **Context and
instructions**, **Original text in the image** and **Path in the game** as
needed. Choose **Save details**. To group assets, enter a tag under **Tags**
and click **Add**.

Use **Localized text and notes** to record the agreed wording and layout
instructions. Choose **Save text and notes** separately. The image pixels
stay unchanged until you upload or create a localized version.

Under **Comments**, tick **About the selected version** to attach feedback
to that revision. Choose **Send**, **Edit** to correct your comment or
**Load more comments** to read earlier feedback.

Use **Quick actions → Create task** or create a task from a comment. Give
the task a title, or choose **Link existing task** and use **Find a task**.
Tick **Link the selected version** if the task concerns this exact image.
Use **Details → Tasks** to return to the linked work.

If the saved state has changed, choose **Reload** and compare the restored
draft before saving. For a lost confirmation, retry the same operation.
If asked for the upload again, select the exact file you first submitted.

## Work status and approval

Choose **For review** in the status menu or **Quick actions**. The reviewer
selects the submitted version and chooses **Accept version**, or enters
specific feedback in **Review notes** and chooses **Request changes**.
After a correction, upload a new draft and submit it again.

| Key | Status |
| --- | --- |
| 1 | Untranslated |
| 2 | To do |
| 3 | In progress |
| 4 | For review |
| 5 | Approved |

Shortcuts work in the normal and full-screen image views when you have editing
permission and are outside a text field. They always change the current
localization, even when previewing an older version. **For review** and
**Approved** require an image based on the current original. Only reviewers
can approve it. A new draft can coexist with an earlier accepted version.

**Check what will ship.** If version 2 is approved and version 3 is a new draft, the accepted localization is still version 2. Compare the version number and language before sharing. Submit version 3 and have a reviewer accept it if that is the intended replacement.

Check **Details → Activity history** when a draft appears out of date.
Use **Add a new original** to replace the source on the same asset. If you see
**Original changed**, compare against the updated image and prepare a new
localized version before submitting it.

**Delete version** removes a localized version from the list and clears any
current or approved selection of that version. It preserves the original,
history and existing task attachments. Deleting an approved version also
requires review permission. **Archive graphic** retains the asset and history.
To bring it back, set **Filters → Archive** to **Archived**, click **Apply**,
open the asset and choose **Restore graphic**. An administrator can permanently
purge image data in a separate operation.

## Check a replacement in game format

For supported native images, select the current draft in the project’s target
language before submitting it for review. If **Preview in game format** appears,
open it to see the image after conversion by the game codec.

1. Compare **Uploaded version** and **Game-format preview** for every frame.
   Check text edges, colors and transparency. A frame labeled **Approved
   version retained** keeps its existing accepted version.
2. If the result is suitable, check the review box and choose **Save compatible
   draft**. The saved replacement still needs normal graphic review.
3. If interrupted, use **Resume game-format preview** to check the saved state.
   If the preview expired or the draft changed, close it and start a new
   preview for the current draft.

## Test an image in a game or send it to someone

| Goal | Next action |
| --- | --- |
| Test a supported game locally | Close the game and open [Apply translation](export-and-patch.md#apply-translation-to-your-game). Check the folder and **Include translated graphics**. Select **Run game** for a test launch. Load the scene and inspect the text, edges and transparency. |
| Give the translated game assets to a player | Open [Create patch](export-and-patch.md#create-a-patch-for-players), include translated graphics and check the installer on a separate clean copy. |
| Send image files to a teammate | [Export a graphics ZIP](#export-a-graphics-zip) and check the manifest. This is the path for the standalone Moon Archive exercise. |

If the game still shows the original, verify the approved version, source revision, target language and **Include translated graphics**. Check any conversion errors for the asset before building again.

## Export a graphics ZIP

Use **Export graphic** for one image or **Files → Export graphics package**
in the gallery. Check **Graphics to export**. Choose **Selected graphics**
for checked items only. **All active graphics** ignores gallery filters.

Under **Package contents** choose **Originals** or **Accepted localizations**
for the selected language.
By default, the latter skips assets with missing, unavailable or outdated
approvals. Enable original fallback only if you want the source images in
those positions. Click **Download ZIP** and check `scriptneko-graphics-manifest.json` for skipped files
and fallbacks.

Each graphics ZIP supports up to 5,000 assets and 600 MiB. Use distinct
relative game paths whose extensions match the delivered image formats.
For rebuilt game archives, see [Export and apply](export-and-patch.md).

## Discussion, formats and limits

Use `@` to mention a teammate and `$` to reference graphics where the reference
picker is available. Dialogue references use `#`. Comments and Details have
their own compact panels. Tasks, reviews and tags remain linked to the asset.

Each PNG or JPEG upload can be up to **32 MiB**,
**8192 pixels per edge** and **16 million pixels**. GIF, SVG, WebP and APNG are
not graphics-module inputs. Task attachments have a different policy.
Each retained version counts toward the quota, even if its data is a duplicate.

Game asset extraction has additional codec/profile limits. A gallery PNG does
not imply that the original engine's texture variant can be rebuilt.

## Large native projects

A project can store up to 100,000 graphic versions with image data and 16 GiB
of images. An administrator can raise the size limit to 24 GiB by adding
`"LARGE_GRAPHIC_PROJECTS": true` to `config.json` in the installation’s data
directory and restarting ScriptNeko.
The import checks available space on the graphics database volume before it
publishes the imported graphics and again as it writes each batch.

Allow room for the original game files, decoded workspace and native export in
addition to the graphics database. The separate portable project ZIP retains
its 16 GiB limit. Native patch export is available independently of project ZIP
export.
