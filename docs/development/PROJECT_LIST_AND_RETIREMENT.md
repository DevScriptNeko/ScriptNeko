# Project list and retirement

## Browser reads and actions

`fetchStatusSnapshot` uses the shared HTTP client, returns a Promise and binds
the read to a change generation. Concurrent reads coalesce; a mutation invalidates
an earlier snapshot. Every valid read of the current generation is rendered
so frequent polling does not prevent refresh. During
status changes/deletion in this tab, snapshots are not applied; completion
invalidates old reads and, on success, fetches a new list.
There is no optimistic card removal or status change before acknowledgement.

`projectActions` blocks overlapping status/retirement changes for the same
project ID in a tab. Buttons stay disabled during requests. Errors appear
in host `projects-status` (role=status); read failures have
a retry button, and the last valid list stays visible. The next
successful read clears the message. Mutations are not retried automatically.
There is no cross-tab CAS; a transport failure may mean an uncertain outcome,
resolved by reading current state.

Name searches, expanded projects and file filters survive
refresh. Filters are reapplied after the translator tree/table is rebuilt.
State lives in tab memory, not a new DB preference.
Project/draft names are escaped; card actions use listeners
closing over IDs instead of interpolating data into onclick code.
Status/retirement actions, settings and export retain IDs from rendered
snapshots without another folder lookup. Editor URLs encode folders;
My projects uses url_for.

Deletion keeps its two confirmations: the first cancels the entire operation;
the second chooses deleting the folder or retaining files. Answering the second
question negatively does not cancel the whole operation. Draft deletion clears
localStorage only after successful DELETE, provided the stored draft has not meanwhile
been replaced. A draft without a folder is local only.

## Service and adapters

HTTP `PATCH /api/v1/projects/{id}/status` accepts `{"status":"paused"}`
(or active/draft) and returns the public project representation. `DELETE /api/v1/projects/{id}`
requires JSON `{delete_folder: true}` or `{delete_folder: false}` and returns
204 without a body. The client uses explicit `responseType:'empty'`, not a success envelope.
Both require an active administrator, CSRF and valid origin.
Missing flag, unknown fields or incorrect types yield 400; unknown/retired project
404; missing role 403; no session 401. DELETE has no default file decision.
Repeated retirement returns 404. OpenAPI contains `RetireProject` schema.

POST `/project/set_status/<folder>/<status>` and POST
`/project/delete/<folder>` were removed without aliases. Dashboard, translator, draft deletion
and tests use the current API. M03b moved the list/file/queue aggregate to
GET `/api/v1/dashboard` and removed GET `/status`; [contract](DASHBOARD.md).
The paginated Projects API list alone does not replace this aggregate.

`ProjectsService.retire(actor_id, project_id, delete_folder=...)` is the correct
entry point. One write transaction checks active administrator,
project existence and absence of unfinished jobs. Every state except
completed/cancelled blocks retirement with 409, including paused/uncertain/failed
and export_pending. Finish/cancel jobs first;
project deletion does not itself cancel provider calls or costs.

The `RetirementStorage` port wraps the transaction. `ProjectRetirements`
writes a durable intent before the database change and renames the folder into
`project-retirements/{project_id}/files` within the data directory. Intent contains
version 1, project ID, folder and directory identity (device/inode). It is not
a manual-editing interface. A missing folder does not block retirement.
Preparation/move failure yields 503 and retains registration/grants.
Superseded `DocumentStorage.remove_project` was removed without an alternative
direct-deletion path.

After leaving the transaction, the adapter reads committed SQLite state:
an active project recovers its folder; a retired project permits deletion only
of its matching quarantine directory. A commit exception is not assumed
to mean rollback. SQLite failure yields 503; the client checks the current list before retry.
Repeated DELETE of a retired project still returns 404. 204 means
committed retirement; a file lock may defer physical quarantine
cleanup. Intent remains, an event is logged and the next
start retries cleanup. This does not restore access to the retired project.

Factory recovers intents under the exclusive data-directory lease before
exposing the application or starting jobs. Recovery needs no
new user: it completes a previous authorized administrator's intent,
with direction determined by committed database state. Every new request still checks
active administrator role before storage and again in the write transaction.
An unresolved operation is also repaired before the next retirement of that
project; choosing “keep files” cannot bypass an unfinished rollback.

The repository sets metadata=NULL and removes current grants/project roles.
It preserves project ID, documents, history and jobs. The folder stays
reserved in the database and cannot be registered again under the same
alias (409). This is project retirement with optional file deletion, not full
erasure of historical data. LegacyProjectCatalog.delete was
removed in M06.3b3; retirement uses ProjectsService.retire and its policy.
After successful commit, the service calls optional `invalidate_project(folder)`
injected by factory. The current callback removes dashboard file projections
only under that project's prefix; rollback does not clear them. The service imports
neither legacy nor transport. A post-commit callback exception does not undo
the write; the client treats it as uncertain and reads current state.
No public project-deletion SDK interface was added.

## Concurrent administrator actions

SQLite write transactions order mutations. Two DELETEs for the same
project are additionally serialized by the retirement adapter. The first
committed file decision prevails: the second request reads a retired
project and receives 404 regardless of its delete_folder flag. It cannot
delete files retained by the first administrator.

If status committed before retirement, its 200 response is
valid even if delivered after deletion. The client refreshes
the dashboard instead of recreating a card from the mutation response. A status write
obtaining its lock after retirement yields 404 and restores no metadata.
Permission changes between the initial DELETE check and transaction
are checked again before file preparation.

Individual translation start rechecks the project after source preparation
in the job-publication transaction. If retirement wins, start yields
404 without entry import, job or receipt, even if files were retained.
If the committed job wins, retirement yields 409 and retains project,
files and grants. Global start has the same publication condition. A stored
global-start scope alone does not block retirement; a later attempt to start
a retired project records item rejection without creating a job.
Retrying that operation neither restores the project nor invokes a model.

Each tab has its own read counter. After applying a newer dashboard,
an older GET cannot show the project again. A delayed local-status
acknowledgement also leads to a current read. Another administrator's changes
arrive through the next read/poll every 5 seconds in a visible
tab; we claim no instantaneous cross-device synchronization.
Timing also depends on network/server availability; hidden tabs do not poll.
Missing responses do not trigger automatic mutation retry.

## Operation boundaries

SQLite transactions do not cover the filesystem. The journal recovers state
after a process crash; we claim neither atomic file reads during rename
nor resilience to power/storage loss. rmtree runs after the transaction
closes and holds no SQLite writer lock. Rename requires the same
filesystem; failure does not fall back to copy-and-delete.
Quarantine is technical staging, not trash supporting restoration
of committed deletion. DB history remains under the contract.

Mismatching identity, damaged intent, collision with a new folder or
unknown files require review. Restore neither overwrites an occupied location
nor deletes a source folder recreated by the user.
Nested links/junctions are also checked before rmtree. If an active
project cannot be restored or its state determined, startup stops
instead of exposing a project without files. Failed cleanup of a known retired
project leaves quarantine/message but does not block other projects.
Hostile concurrent filesystem changes by external processes are unsupported.

Controlled migration/backup copy quarantine/intents. Under the source lease,
they check directory identity and the copy's full inventory (names, types,
sizes, hashes, empty directories). Intent is reconciled only in private
staging against the copied database before manifest computation. They open neither
the source database nor modify source files. Invalid evidence aborts copy
publication. The archive contains already-reconciled state; at this checkpoint backup format remains 2,
SQLite V30. Journals reject duplicate JSON keys and NaN/Infinity. Manual
copying does not automatically transfer permission to delete another
inode. Decision details: [ADR 0051](../adr/0051-project-retirement-recovery.md).

A project's paused status remains an existing scheduler preference,
not a command interrupting an active model call. Status changes do not
revoke editor grants. My projects is server-rendered:
revoking a grant updates the list after reload, while new editor requests
check current access. Drafts are absent from a member's list.

## Evidence

`test_project_retirement.py`: local/team, real database/sessions/temp folders,
flag types, unrelated unregistered folder, member, unfinished job,
cancellation, storage failure, retry, retained/deleted files, grants,
job history and no reregistration, CSRF/origin, v1 status,
SQL rollback of roles/grants/file projections, old entry points returning 404 and OpenAPI.
`test_project_retirement_recovery.py`: local/team, os._exit in a separate process
before rename/commit, after commit, during/after rmtree; restart,
retry/retain, uncertain commit, no writer lock, file lock,
replaced directories, damaged intent, Windows junction, migration and
backup/restore without source changes, and rejection of an invalid copy transfer.
`test_project_concurrency.py`: 20 local/team cases, two accounts/sessions over
HTTP, controlled overlap of real transactions/preparation, both
DELETE/status/job orderings, opposite file decisions, administrator revocation
and global start/replay of a rejected item. No provider calls.
`test_project_list_ui.cjs`: real test projects, literal names,
apostrophe/# folder, navigation, status/error/duplicate/old snapshot,
search/filters, deletion with files, draft and member list/revocation.
A 101-project stub test checks selecting an ID beyond the first page, then
commands retaining that ID without another lookup. Write failure preserves state
and literal message. Actual deletion uses a real fixture.
`two administrators:` scenarios use two independent contexts,
second-account creation through Users API and a real login form.
Chromium/Firefox/WebKit: older GET after newer GET, delayed status ACK after
remote DELETE, and automatic polling without local mutation—9 PASS.
No private 20133 instance, models or tunnel is used. Full results and
device-matrix limitations: E11_RESULTS / FUNCTIONAL_ACCEPTANCE.
