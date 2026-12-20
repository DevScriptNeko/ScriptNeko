# Project AI translator

The signed-in project workspace includes **Translator** after **Editor**. It lists the current project's real source files and saved translation counts. Administrators also see the latest AI job for each file, provider configuration, progress, errors, and project start/pause/resume controls. Members have a read-only file view and can open a selected file in Editor. Guest navigation does not expose this administrative workspace.

The workspace has a file table and a separate translation-log panel. Project start/pause/resume controls sit immediately to the right of the job-status filter, including on mobile. There are no summary KPI cards. The table becomes readable file cards on mobile.

Search and the administrator's job-status filter affect the displayed rows. The file table offers 10, 25 or 50 rows per page; changing the filter resets the page and preserves explicitly selected files. **Select files on this page** selects only the current visible page, including on mobile. The selected-file action bar appears when at least one file is selected. **Clear selection** changes local selection and does not cancel server jobs. Project-wide commands affect all eligible files in the project; filtering the list does not change their destination.

## Configuration and progress

Use the project's Settings to configure its provider, file recipes, locales, and prompt; API credentials belong to global Settings. Ordinary manual project creation does not start this translation pipeline
automatically. An explicitly approved Madman wizard plan is a separate workflow
that can begin after import.

Saved translation counts come from the file catalogue and may include human edits. AI progress comes from the job's `completed_units`, `total_units`, and `progress`; the panel displays these separately. A missing source file is marked explicitly and cannot be opened through its row button. Failed and uncertain provider jobs are shown with their error messages. Starting a project does not silently authorize costly retries of those jobs.

## Command ownership

The panel reuses `ScriptNekoQueueStarts.createClient` and `ScriptNekoQueueControls.createClient`. The account storage namespace and `queue-start`/`queue-pause` version-1 keys are identical to the Projects page. There is one current protocol, with no private copy of the home-page script or compatibility wrapper.

Every start and pause uses the canonical project ID from the server-rendered editor bootstrap. If a response is lost, reloading the page preserves the original operation ID and destination. A pause additionally preserves its reviewed revision. Retrying a retained command never discovers a new scope or changes another project's status. A pending global/other-project command blocks this project's controls and links back to Projects.

Pausing calls the actual queue pause API; it is not merely a metadata change. Project status changes to `paused` only after a matching durable pause receipt. A new resume makes a paused project `active` before issuing a new scoped start. A retained command always takes precedence over these metadata changes. A running provider call with the public boolean `cancel_requested` is shown as **Pausing…**; new commands remain disabled until the call reaches its safe stopping point. A retained, same-project pause still permits exact receipt replay while that call is stopping. Likewise, a failed catalogue read blocks new commands but does not block confirmation of an already owned start or pause. Neither exception creates a new operation, changes scope, or bypasses server authorization.

## File actions and selected commands

File actions reuse the existing `ScriptNekoJobControls.createClient` and the same account-scoped `job-controls` version-1 storage key as Projects. A new action first reads the canonical `/translation-job?file_key=...` snapshot, captures its actual job ID and CAS revision, then persists its immutable command before POST. A pending action replays its stored job ID, file destination, operation ID and revision without resolving a newer job. Confirmation remains available after a failed catalogue read; project-wide and new file actions are blocked until pending file commands are confirmed or explicitly discarded.

The row button starts a file without a job, pauses queued/running work, resumes paused/export-pending work, or opens a completed file in Editor. Failed or uncertain jobs require explicit confirmation of a potentially paid retry. The More menu exposes real editor/history actions, cancellation, and a new translation job where supported. Cancelling a running job requests a safe stop. A new job after completion/cancellation, or an explicit **Translate again**, requires cost confirmation and goes through the existing submission API; dismissing the confirmation sends no mutation.

**Start selected** and **Pause selected** perform real per-file commands in sequence against the fixed selection captured at click time. This is not an atomic batch. An already satisfied state is skipped, earlier confirmed commands remain applied, and the first failure or declined confirmation stops the remaining sequence. Leaving the tab stops subsequent commands after any in-flight operation; it does not undo server work. Selection is local to the presenter and is not restored after reload. Only uncertain command identities are durably restored.

## Actual batch and attempt history

The right-hand panel reads the administrator-only
`/api/v1/projects/{project_id}/translation-batches` endpoint, with 20 batches per
page and all/error/success filtering. **All files** omits `file_key`; selecting a
file pins its explicit key. The response echoes the project/file/page/filter
scope. Each batch shows its actual file, latest attempt and state, with saved
source/translation rows when retained. Opening a batch loads its bounded detail;
technical details page through up to 100 attempts at a time.

An administrator can explicitly open an attempt's request/reply evidence through
`/api/v1/jobs/{job_id}/attempts/{attempt_id}`. It can contain the system/user
prompts, provider/model parameters, raw reply and parsed translations. These are
private diagnostic records containing project text; review them before sharing.
Compacted or unavailable evidence is labeled rather than invented. A received
response is not proof that translations were saved.

Project realtime hints invalidate metadata; they do not carry credentials,
prompts or provider replies. Reads consume only the applicable dirty scope and
preserve invalidations that arrive in flight. Hidden/suspended views stop reads.
With a healthy live connection, a 60-second reconciliation read protects against
missed hints. Disconnected active jobs reconcile at five seconds; idle fallback
settles from 30 to 60 seconds. Failed reads back off, and manual refresh remains
available. The old unconditional one-second attempt polling is no longer used.

Changed file/filter/page scope clears obsolete records; same-scope failures
retain accepted data and expose retry. Unchanged batch rows preserve DOM and
scroll state. Interface-language changes rerender accepted data without a read.
Abort/generation ownership prevents late results from an old scope or closed tab
from replacing the current view. A saved attempt may expose only the evidence
actually retained by its canonical service.

## Reads, authority, and lifecycle

All readers are scoped to the bootstrap project ID:

- `/api/v1/projects/{project_id}/files` for accessible files and saved translations;
- administrator-only `/api/v1/projects/{project_id}` for configuration summary;
- administrator-only `/api/v1/jobs?project_id={project_id}&page=N&per_page=100` for latest jobs;
- existing scoped queue and project status commands for actions.

No global dashboard dataset is requested. Members do not request the administrative jobs endpoint and do not instantiate queue command clients. Server authorization remains authoritative for every read and mutation.

Job pages are validated before rendering; duplicate job identities caused by changing pages require a fresh read rather than presenting an ambiguous combination. The canonical API orders newest insertions first; the presenter preserves the first job for each file, including historical jobs without document identities. The reader is bounded at 1,000 pages and reports an error rather than truncating the list as if complete. The open panel follows realtime invalidation and the bounded reconciliation
schedule described above, with an explicit Refresh button. Read failures retain the previous visible snapshot, disable new commands, and expose retry instructions; exact confirmation of an owned pending operation remains available.

Tab changes, `pagehide`, document hiding, and disposal abort reads and stop polling. Late responses cannot render into a closed/reopened panel. Returning to a visible document refreshes the selected Translator panel. A mutation already sent to the server is not cancelled or discarded on a tab change; its durable receipt remains owned by the queue client. A suspended start stops advancing a pending manifest after its current response. BFCache restoration reopens only the selected Translator panel. Disposal removes the presenter's DOM and host lifecycle listeners.

## Integration

`appearance/neko/translation-workspace.html` defines `#v3-translator-panel` and `data-v3-panel="translator"`. The shared navigation owner selects the panel; the translator reacts to `v3:tab-changed` and sends `v3:show-tab` only after the public `ScriptNekoEditor.actions.openFile(fileKey)` action confirms success. A failed read or rejected/stale selection keeps Translator open and reports the error. The editor's sole catalogue owner refreshes a newly imported file that is absent from its cache; a superseded refresh is retried with the same selection and lifetime guards. Merely adding a raw source file does not import its dialogue units: use the existing compare/accept document import workflow to populate them.

`static/workspace-translator.js` exposes `create(ports)` and idempotent `init()`. Its checked contract is `docs/workspace-translator.d.ts`. Load the existing browser scope, scoped draft store, queue clients, job-control client and workspace localization before this module. Runtime styling and localized text live in the canonical Neko `theme.css` and shared 50-language workspace catalogue. The refinement fragments in `.artifacts/v3-ui-refinement/translator.css.txt` and `translator-i18n.json` are integration provenance, not runtime dependencies.

Targeted acceptance is defined in `tests/test_workspace_translator_ui.cjs` using a fresh synthetic fixture, disposable imported projects, and stopped provider workers. It covers real scoped mutations, lost response replay, unrelated-project isolation, running pause presentation, filters, member authority, read retry, late tab responses, and mobile light/dark layouts. Actual test receipts are recorded separately after execution; fixture-only state projections are identified in the test source and do not claim a paid provider call.

The completed scoped receipts, historical failures and final mobile images are recorded in [Translator acceptance](TRANSLATOR_ACCEPTANCE.md). This module's verification is independent of the full application release gate.
