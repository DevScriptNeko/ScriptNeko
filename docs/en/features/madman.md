# Madman: experimental project automation

[Manual index](../README.md) · [AI teams](ai-teams.md) · [Export and patching](export-and-patch.md)

Madman runs one finite project plan through existing ScriptNeko services. It can
prepare context, translate and review dialogue, localize graphics, check the
project, rebuild supported game files and create a patch. An administrator starts
it explicitly. Applying the patch and starting the game remain manual actions.

**Already finished translating?** You can [apply the saved work and start the game](export-and-patch.md#apply-translation-to-your-game) or [make a patch for players](export-and-patch.md#create-a-patch-for-players) without running Madman. A new plan may retranslate existing lines and replace team settings.

## Start a plan

For a first test, [back up your project](../operations/backups-and-updates.md) and work on a small copy. Save your custom team settings separately. Start with **Economy**, turn off research, graphics and patch creation, and use **Check plan** before authorizing any calls.

In the project wizard, choose **With AI assistance → Madman (Experimental)**.
Select/import files using the normal import steps, confirm any required format
mapping, then configure and approve the plan. Selecting Madman alone sends no
model request.

For an existing imported project, open **Translator → AI team** and select
**Madman** in the **Runs** header. You can also open **Graphics → AI team**
and look for **Madman** in **Runs**. If the project does not show shared run history, look beside **Workflow**. Select a configured provider
and model, review the scope and limits, then use **Check plan** before
**Start Madman**. **Check plan** reports blockers without calling a model.
With the default billing check, current providers cannot verify a maximum charge. A blocked plan has not started. Read [Limits and cost approval](#limits-and-cost-approval) before deciding whether an estimate is acceptable.
Select the approval checkbox only after reviewing the plan. Use **New run**
to return to the setup form from a previous run.
The dashboard keeps run history on the server and refreshes while it is visible.
Closing the panel or browser does not stop a run. Only an installation
administrator with project access and the required AI/module permissions can
start or control it. Configure providers and credentials before checking a plan.

| Workflow | Dialogue work |
| --- | --- |
| Economy | Translation and local technical checks |
| Balanced | Translation, proofreading and local technical checks |
| Thorough | Translation, proofreading, lore review and coordinator decision |

**Check your existing AI team settings first.** Madman saves workflow
settings to the project when it starts the corresponding work. For dialogues,
it uses default role prompts, the plan's provider and model, and one attempt
per active role. Record any custom settings you want to restore later.

With **Localize graphics** selected, Madman uses the project's saved graphics
models where configured. Empty detection and quality roles use the plan's
model. An empty image editor uses the first available image editor's default
model. Check these choices under **Graphics → AI team** before starting.
Madman enables localization for this work even if that workflow was disabled
or set to detection only. Graphics review requires at least **8,192 output
tokens per call**. Clear **Localize graphics** to exclude images.

### Check a small project first

To learn the flow, use a small test project with a few imported lines. Use **Economy** for a translation pass. Leave **Research game metadata online**, **Localize graphics** and **Build final patch** clear if you only need dialogue. Open **Advanced limits** to review input, output and runtime limits. Choose **Check plan** and read every blocker. You can stop here without authorizing calls.

| Blocker | What to check before another plan check |
| --- | --- |
| No supported content or missing source files | Confirm that import finished, the originals are available and the project has usable content. |
| Provider unavailable or output limit unsupported | Choose an enabled provider and a model that can enforce the output limit. |
| Graphics models unavailable | Configure detection, image editing and quality review in [Graphics → AI team](ai-teams.md#graphics-workflow), or leave images out. |
| Native rebuild required | Select a supported native project or clear **Build final patch**. |
| A verified billing bound is missing | Keep the plan blocked if you require a guaranteed maximum. Read [Limits and cost approval](#limits-and-cost-approval) before considering estimates. |

## What the plan does

1. Freeze project metadata, provider settings and the admitted source inventory and
   synchronize the normal import.
2. If approved, retrieve metadata using the profile's VNDB identity and active
   VNDB plugin, or an unambiguous title match from English Wikipedia.
3. Build bounded glossary, character and story-context additions from project
   evidence while preserving existing context and stopping on conflicts.
4. Run the chosen dialogue roles and, if selected, graphics detection, image
   editing and quality review through their existing services.
5. Run whole-project technical QA, then rebuild and package a patch if requested
   and supported by the imported game's plugin.

The plan includes unlocked, nonblank source dialogues, including lines with
existing translations. Locked translated lines are skipped. A locked line
without a translation needs manual attention. Work is divided into groups of
up to 50 dialogues per file and up to 100 active graphics per group.

The Wikipedia lookup makes at most two requests. It does not upload game scripts for
search. An absent or ambiguous match requires attention. Explicitly disabling
**Research game metadata online** permits a plan without this enrichment.
Research facts and selected project text may still be supplied to your approved
AI provider to prepare context. Image localization sends selected images or tiles
to the configured image-capable providers.

## Limits and cost approval

All stages share one plan allowance. A call by any role counts toward the
same limit. Pausing, restarting or resuming preserves existing reservations
and usage. Installation and account AI budgets also apply.

| Setting | Initial value |
| --- | --- |
| Workflow | Balanced |
| Maximum model calls | 1,000 |
| Token allowance | 2,000,000 |
| Cost allowance | USD 10 |
| Conservative allowance per call | USD 0.10 |
| Active runtime | 86,400 seconds |
| Maximum output tokens per call | 8,192 |
| Maximum input bytes per call | 262,144 |

Research, graphics and final patch creation start selected. Partial delivery
starts off. For ordinary document imports, clear **Build final patch** and
use file export. A patch requires a supported native game import.

**Require a verified provider billing bound** is selected by default.
Current adapters cannot supply that bound, so **Check plan** reports a
blocker. To accept an estimate, explicitly clear this option and review
the per-call allowance before approving the plan. At USD 0.10 per call,
the USD 10 allowance admits at most **100 calls**, even with the call limit
set to 1,000. Other limits can stop work earlier. The estimate cannot cap
the provider's invoice. Check billing controls at the provider.

ScriptNeko records a reservation before dispatch. A call whose outcome is
unknown keeps its reservation and is not repeated automatically. Stop, clearing
history or reopening the window does not refund a sent request. Starting a new
plan requires new approval and leaves earlier reservations in place.

## Read the dashboard

1. Open **Madman** again and select the run in **Runs**. Use its short identifier and stage count to distinguish similar plans.
2. Read **Progress** as completed stages out of the total. A stage can cover many dialogues. **Waiting for child operation** means a linked operation such as a translation team is still doing its part.
3. Compare **Model calls** with the cap. **Committed / reserved** separates the amount already committed from the amount held for requests. **Remaining allowance** subtracts both. These amounts describe the plan's internal accounting.
4. Open **Results and issues** and read the step with the reported problem. Expand **Technical details** for the recorded error and result. For specific dialogue changes, open the matching [AI team run](ai-teams.md#read-a-run-from-left-to-right).
5. For **Completed with issues**, inspect the skipped or failed work and test the delivered files. Check the actual patch result before distributing anything.

## Pause, stop and resume

- **Pause** prevents further eligible dispatch after current work reaches a safe
  boundary. It cannot recall an already sent model request.
- **Stop** stops the remaining plan. Completed edits and paid usage remain recorded.
- **Resume** continues the same saved plan with its remaining allowance. Check
  **Results and issues** first. An uncertain paid request blocks resumption.

Runs retain their scope, source identities, stages and outcome in the selected
installation data directory. Only one active plan owns a project. Paused, stopped,
limit-reached and attention states retain that history. Resuming keeps the
same caps. Changed inputs, permissions,
provider settings, unsupported output limits or failed native rebuilds stop
progress. Detail lists above 500 stages
are labeled as a preview. The progress totals cover the whole saved plan.

### Choose what to do next

| State | Next step |
| --- | --- |
| Paused | The plan still holds the project. Choose **Resume** to continue it or **Stop** to release the project. |
| Needs attention | Read the issue and fix the reported input or access problem. Resume only if the existing plan is still appropriate. |
| Limit reached | Check the call, token, cost and runtime limits. **Stop** the plan. To change the limits, use **New run**, review the full scope and approve the new plan separately. |
| Stopped | The project is free. If **Resume** appears, the existing plan can continue when no other plan owns the project. A stopped plan that used its budget needs a new plan. |
| Uncertain paid request | Compare the recorded stage with the provider's history. Keep the plan on hold while the charge or result is unresolved. |

A new plan can include previously translated lines again. Review the current project before approving another pass. Preserve a [project backup](../operations/backups-and-updates.md) before large changes.

## Delivery and current limits

### Collect a finished game patch

1. Open **Madman → Runs** and select the run you started with **Build final patch**. Check the stage list. A run ending at **Whole-project QA** can finish successfully without producing any installer.
2. Look for **Rebuild game files** and **Build patch**. When **Your patch is ready to download** appears, choose **Download ZIP**. If the run reports issues, review the skipped items before using that build.
3. Extract the ZIP. Keep **README.txt** with **ScriptNekoPatcher.exe**. Test the installer against a clean copy of the supported game edition and read a changed line in the game. Check [the installer and backups](export-and-patch.md#what-the-installer-checks-and-backs-up) before sharing.
4. To play directly from your own project, use [Apply translation](export-and-patch.md#apply-translation-to-your-game) in the editor. Choose the game executable and request launch after applying. Downloading a ZIP does not modify the installed game.

**No download button?** Confirm you selected the right run. If it ended without a patch step, keep your saved work and use [Create patch](export-and-patch.md#create-a-patch-for-players) in a supported game project. You can also use this path to choose a custom name, version and installer text. For a failed step, read **Results and issues** before retrying. You do not need to run translation again just to package saved edits.

A final game patch requires native import and a plugin that supports safe rebuild.
Text-only imports can still use normal file export. Failed mandatory QA or patch
creation does not produce a successful full delivery. Partial delivery requires
its separate option and is clearly marked.

Graphics currently use individual-asset/tile analysis. Packing unrelated images
into contact sheets is not implemented. Model quality checks do not certify every
line, font, branch or image. Test the exported translation in the actual game.
