# AI translation teams

[Manual index](../README.md) · [Assistant](ai-assistant.md) · [Madman](madman.md)

An administrator can run several AI roles in sequence over selected dialogues
or graphics. **Starting a workflow can save changes automatically.** Use a
small selection first. For suggestions you can accept individually, use the
[project assistant](ai-assistant.md). Neither feature requires MCP.

| I want to… | Where to go | What changes |
| --- | --- | --- |
| Learn the controls with no charges | [Show example runs](#try-the-preview-without-spending-tokens) | Nothing is saved |
| Check a few translated lines | [Translator → AI team](#dialogue-workflow) | The last enabled role can save edits |
| Tag images or generate localized versions | [Graphics → AI team](#graphics-workflow) | Tags, work status or new versions can be saved |
| Compare originals with my own artwork | [Translator → AI team → Graphics](#review-a-few-graphics-with-the-translation-team) | The team can publish a prepared version |
| Translate files in bulk | [Files and logs](translation.md) | Separate file jobs save translations |

## Try the preview without spending tokens

1. As an administrator, open **Translator → AI team** in a project with imported dialogue. Pick a file if you want to give it priority.
2. In **Runs**, choose **Show example runs**. Look for **Interface preview**. The eight examples use real filenames, speakers, original lines and saved translations. The dates, model calls, token counts, decisions and provider messages are simulated.
3. Select a completed example, then a paused or failed one. Open **Requests, responses and usage** and expand an attempt to see how a recorded exchange would appear. Editing, starting runs and creating tasks are unavailable here.
4. Choose **Return to project history**. Check the real selection and approve costs again before starting paid work. A new real run can close the preview automatically.

An empty preview means the sample contains no usable dialogue. Try another file with nonblank source lines. If reading the sample failed, check project access and use **Retry preview**. The preview never sends text to a model.

## Dialogue workflow

**Leave the example history first.** The **Demo** badge belongs to the practice view. Check one saved translation and note its file and key before authorizing a real run. A real team can write directly to the project.

1. [Configure a provider](../administration/settings.md#translation-and-providers) under **Global settings → Translation → AI providers**.
   In the project, open **Translator → AI team**.
2. Select **Enable the team for this project**. Choose a preset **before**
   customizing the roles. Switching presets resets the roles, prompts and
   limits in the form. A new team starts disabled with **Review existing
   translation** selected.
3. Check each enabled role's provider, model and instructions. The team uses
   the project languages, prompt, character information and glossary. The
   optional **AI coordinator** runs last and costs another call.
4. Review **Limits** and choose **Save workflow**. The initial limits are
   6 model calls, 2 rounds and 20,000 reported tokens. Rounds limit attempts
   per role. Token reports can be delayed or missing.
5. Under **Passage**, choose one file and select up to **50 dialogues**.
   Confirm possible charges and choose **Start team workflow**.

| Preset | Default roles in order |
| --- | --- |
| Fast translation | Translator |
| Review existing translation | Proofreader |
| Full localization | Translator, proofreader, lore and terminology reviewer |

The last enabled role decides what to save. Earlier drafts stay in the run.
Local technical checks always run without a model call. An unresolved issue,
a failed check or a conflicting edit can leave one dialogue unchanged while
other valid results are saved.

### Start with one translated line

For a first proofreading pass, select **Review existing translation** and leave only **Proofreader** enabled. Expand its settings to check the model and the dialogue instructions. Graphics instructions apply separately. Save the workflow and choose **Dialogues** under **Content**. Expand **Choose individual items** and select one line with a saved translation. **Select this page** can include many more lines. Check the selected count before approving charges.

Check that **1 selected** appears. Only then approve the calls and choose **Start team workflow**. Open the new run without a **Demo** badge. If only **Proofreader** is enabled, expect the proofreader and automatic technical checks. A preview with all roles enabled will show more stages.

If **Start team workflow** is unavailable, check your administrator access, the enabled workflow, provider availability, selection, cost approval and any pending command. Finish or resolve the pending operation first.

## Read a run from left to right

1. Choose a row in **Runs**. In **Run details**, check its status, call count and reported token usage. A completed run can include skipped lines.
2. In **Full run scope**, select a dialogue by its key and speaker. The original and previous translation are snapshots from the start of this run. **No AI result** means this line has no proposal to inspect.
3. Follow the icons in order. On narrow screens read down the list. Only enabled roles appear. A single provider and model below the steps applies to all AI roles using that configuration. Different models appear beside their roles.
4. Compare the earlier translation with the AI result and read **AI decision**. **Saved automatically** means the change was written. **No changes needed** leaves the line as it was. For **Changes were not applied**, read the reason, then check the current line in the editor. Use **Create task** when offered to send the issue to a teammate.
5. For an unexpected result, expand **Requests, responses and usage**, then the attempt. Check its role, sent text and response. Review any project text or instructions before sharing a screenshot.

| Symbol | Role | What to look for |
| --- | --- | --- |
| Speech bubbles | Translator | First translation from the source |
| Pencil and checklist | Proofreader | Meaning, spelling and style |
| Open book | Lore and terminology | Names, glossary and story consistency |
| Connected nodes | AI coordinator | Final decision after the other roles |
| Shield | Technical QA | Local checks that use no model calls |

**Verify the outcome.** Return to the [dialogue editor](dialogue-editor.md), open the same file and locate the key you noted. Compare the saved translation with the run's decision. If it was skipped after a conflicting edit, inspect the current wording and use **Create task** in the run when available. Starting another paid run is a separate decision.

The call count under a role includes its attempts. A waiting role may have no result yet. If another person changed the line during the run, compare the live text before selecting it again in a new run.

## Graphics workflow

| Your starting point | Where to work | First check |
| --- | --- | --- |
| You have an original image and want to find text | **Graphics → AI team → Detect text only** | Inspect the language and detected words before generating anything. |
| You need a new image | **Graphics → AI team → Detect and localize** | Verify the image model and generation limit. |
| You already have a localized image to compare | **Translator → AI team → Graphics** | [Review the prepared image](#review-a-few-graphics-with-the-translation-team). The final decision may publish it. |

For automatic detection or localization, open **Graphics → AI team**. An
administrator selects **Enable automation for this project** and a mode.
The project supplies the source and target languages.

| Mode | Setup and result |
| --- | --- |
| Detect text only | Choose a vision model for **Text detection**. The workflow records detection results, tags qualifying source-language text and marks eligible graphics **To do**. |
| Detect and localize | Also choose an image editor for **Image localization** and a vision model for **Quality check**. A verified result can be published as a new localized version. |

Under **Detection and limits**, check the tag (initially **Text to localize**)
and minimum confidence (0.85). The initial limits are 100 assets, 300 calls,
2,000,000 reserved tokens and 100 image generations for the entire run.
Choose **Save** before starting.

Choose **Selected graphics**, **Current gallery filters** or **All active
graphics**. Confirm charges and choose **Start workflow**. The server fixes
the selection at startup. If it exceeds the saved limit (at most **100
assets**), narrow the selection or filters. The server rejects the oversized
selection without silently trimming it.

Originals, dimensions and existing localizations are preserved. Inspect skipped
items and failed checks in the run history. Manually check small text, unusual
fonts, clipping and background artwork even when quality checks succeed.

### Inspect a graphics result

1. Select the run and choose an item under **Assets in this run**. Check its stage and status. Detection can skip an image when the source language is absent or uncertain.
2. Compare **Detected text**, the language and confidence with the original. If the result missed lettering, check the project source language and detection settings before another paid attempt.
3. In localization mode, compare **Generated candidate** with **Published version** when available. A failed quality check can leave a candidate unpublished. A private or imported candidate may be unavailable even when the recorded analysis survives.
4. Choose **Open graphic** to inspect the saved versions. Use the [graphics editor](graphics.md) for a manual correction or a review request.

If a provider or limit was changed in another window, review the saved settings before restarting. **Reload saved** replaces the draft in this panel. If a command was unconfirmed, use **Retry saved operation** to recover that command first.

### Review a few graphics with the translation team

Under **Translator → AI team**, choose **Graphics** as the content type for
up to **5 graphics**. Each enabled role needs a vision model that can handle
the supplied images. Optionally attach a **Prepared localized image** (PNG
or JPEG up to 32 MiB) for comparison. The final decision can apply actions
and publish the prepared version automatically. A new paid image edit falls
outside this workflow's approval and is skipped. Use **Detect and localize**
for automatic image generation.

## Presence, recovery and permissions

Only administrators configure and start team runs. Other authorized members
can inspect results. Active roles appear at the location where they are working.
Closing the view leaves server work running.

**Pause** blocks the next eligible call. **Cancel run** cannot recall a sent
request. If a response was saved, **Finish saved response** can process it
locally. If the provider outcome is uncertain, check the request and billing
before approving **Resume**. Another attempt can incur a charge. Imported
history cannot resume paid work.

| What you see | Next step |
| --- | --- |
| No reply after pressing Start | Read **Runs**. If prompted, use **Retry the same operation** to recover the original command. A new start could create another run. |
| Paused or failed | Read the last attempt and check the remaining limits. Use **Finish saved response** when available. A normal resume can send a new request. |
| Response unconfirmed | Check whether the provider processed the request. Decide whether an additional charge is acceptable before resuming. |
| Budget exhausted | Inspect saved results. If there is no saved response to finish, reduce the selection or adjust limits for a separately approved run. |
| Cancelled | Check any changes already saved. Cancellation leaves previous provider calls and saved edits in place. |
