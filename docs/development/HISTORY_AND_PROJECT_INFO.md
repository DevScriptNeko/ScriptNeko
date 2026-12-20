# Activity history and project information

## Two independent note types

F27 shared **Project Info** (`/api/v1/projects/{project_id}/info`) is project
metadata stored by the existing repository. Administrators edit in editor
settings; members/authorized guests read it in sidebar. Plain text, never HTML.
Personal **My Notes** is separate browser storage, not synchronized with Info.
Persistence/account-guest isolation/old-key compatibility:[PERSONAL_NOTES](PERSONAL_NOTES.md).

## Info panel lifecycle

loadProjectInfoSettings assigns a form generation every call; closing invalidates
it. Input/save disabled until successful read. Failure shows status/retry, not
pretend empty text. Writes serialize per tab, without automatic retry. Failed
save retains entered text. Reopening during save waits then rereads current
data; old acknowledgement never changes the new form. Save does not close settings.

Sidebar reads have independent response ordering. Writes invalidate old reads;
GET failure retains last valid text. Saved empty text hides Info. Other tabs
see changes on reread/reload, not realtime. Writes check read-value revision;
conflicts retain draft/require explicit saved-description reload.
[Full contract/retry rules](PROJECT_INFO.md).

PATCH requires `{info_text: string, revision: string}`. Missing/null/numeric/
boolean/list/invalid JSON returns400 instead of clearing notes. Empty string
deliberately clears; whitespace trim retained. Missing project404, member writes403,
anonymous guest writes401. Project/admin policy authorizes; SDK/DB schema unchanged.

## Recent activity history

Administrator-only GET `/api/v1/projects/{project_id}/activity` combines project
translation edits/entry comments. Sort: event_at DESC, kind DESC, id DESC. Ties are
stable, not exact cross-kind chronology within one second. Positive limit capped
at 200, with a nonnegative offset; invalid input returns 400, a missing project 404, and a member without access 403.

First/subsequent page reads have open-generation/request numbers. Close, reopen,
file selection/search invalidate old replies. First resets list; later pages
append. Page failure retains loaded cards; retry same offset. kind/id deduplicates;
empty page ends scroll. Offset pagination is neither snapshot nor cursor:
concurrent insertion/deletion may shift ranges. Reopening refreshes; not a full audit export.

Links use buttons/listeners rather than interpolated onclick. Apostrophes/HTML-
like names remain literal. Other-file navigation first fetches dialogues without
changing view; only a valid target ID/current open owner reaches shared selectFile.
Internal loaded option avoids duplicate GET. Missing entry/read errors retain
panel/retry. Late reads cannot close a newly reopened panel. History performs
no independent translation writes; existing drafts/selection own behavior.

## Evidence and limits

test_history_info_http.py: local/team, actual SQLite/session/CSRF, validation, ACL,
empty data, stable tied pages. Existing collaboration HTTP covers guest Info.
UI checks actual comment/link, retry, delayed first/next/navigation reads, close/
reopen, write failure/duplicates, literal/long/empty Info/member reads. R02/F23.1/
F27.1 includes9 history/Info scenarios+2 keyboard cases390/1280 px in 3 engines.
Actual menus, save/retry/focus, Space-close/Enter-link; description accessible name
matches visible heading. Focus remains/returns if user did not move it; read
retry focuses loaded input, failure focuses retry. Controlled network failures/
delays use no private projects/models. [Results](E11_RESULTS.md),
[remaining device acceptance](FUNCTIONAL_ACCEPTANCE.md).
