# Project membership — M02b

The access panel uses only Projects API v1 and Accounts API v1. It identifies
a project by durable ID. ProjectsService enforces rules; ProjectsRepository writes
in one Unit of Work. K07a/V26 stores memberships in
`translator_project_access.project_id` with an FK to `projects.id`. The repository
accepts only IDs for access, membership and project-retirement operations;
the folder remains a label/storage locator. The old `project_folder`
is removed without dual writes. Migration preserves grant IDs,
times and authors, including historical projects.

## Contract

| Method and path | Result |
|---|---|
| GET `/api/v1/projects/{id}/members` | `items`: explicit memberships, account fields `id`, `username`, `role` |
| PUT `/api/v1/projects/{id}/members/{user_id}` | Grants membership, 204 with no body |
| DELETE `/api/v1/projects/{id}/members/{user_id}` | Revokes membership, 204 with no body |

An active administrator is required, including for listing. CSRF/origin applies
to writes. A member receives 403; unauthenticated/guest receives 401. An absent or
retired project and missing account return 404; an invalid positive account ID
(0) yields 400. Nonnumeric segments do not match the route and yield 404.

PUT requires an active account. DELETE permits an inactive account. Repeating
grant/revoke is idempotent. An administrator has access without explicit
membership; deleting their grant does not revoke administration.
The list shows grants, including inactive accounts, not everyone with
effective access (administrators/guests have separate rules).

DELETE preserves explicit project roles and history. Roles alone without membership
grant no access. Another PUT restores access with preserved roles or
the current global-role/translator fallback. To clear roles and revoke
access together, use PUT `members/{user_id}/roles` with `{"roles":[]}`—the
[PROJECT_ROLES](PROJECT_ROLES.md) contract. Migration preserves this existing behavior.

Writes check current actor/project/account in the transaction. SQL failure
rolls back the operation; tests propagate the exception, while the server returns 500.
Revocation applies on the next ACL check; it does not undo an already
authorized response. The account can remain logged into other projects.
There is no CAS or automatic retry. Concurrent administrative changes
follow commit order. After an uncertain outcome, the UI rereads state.

Machine-readable specification: `schemas/projects.openapi.json`. Account/project lists
are paginated (100 per page); the member list covers the entire project.
Successive pages and separate GETs are not one snapshot; large teams require
separate performance measurement, not confirmation from a 101-item test alone.

## Panel and removed entry points

GET `/admin/access/<folder>` and POST
`/admin/access/<folder>/grant` and `/admin/access/<folder>/revoke` were removed without aliases.
V26 migration changes existing grant/role relation keys to project IDs,
preserving their semantics and folder names. Project retirement
removes current memberships/roles by ID; other projects remain unchanged.

`openProjectAccess(folder)` remains a frontend/theme action: it resolves the folder
to an ID from the v1 list. It is not an old endpoint. The panel and global roles share
the paginated project-list read. Names/errors are literal DOM text.
Retry repeats a failed read. Read generation and project identity
protect against late responses after closing/switching. A write lock
prevents duplicates, including after reopening the same project.
A completed write refreshes that project if it remains open.

Keyboard: during reads/writes, focus can remain on a stable list
container; after refresh, it returns to Grant/Revoke for the same account ID.
This requires the user to remain in that panel. Moving to another field or
closing/switching the panel prevents an old response from reclaiming focus.
We depend on neither button labels nor account position in the list.

The HTTP client requires explicit `responseType:'empty'` for 204 and returns null.
Error responses still throw ApiError. Default JSON mode does not treat an
empty body as success. Types/details: [FRONTEND](FRONTEND.md).

## Evidence and further scope

`test_project_members_http.py`: local/team, real session, permissions,
CSRF/origin, missing/inactive/retired, role preservation, repeats, SQL rollback
and removed routes returning 404. `test_admin_workflows_ui.cjs`: real grant/revoke,
error/duplicate, closing during a write, late list for another project,
literal data and pagination. The 101-item test uses stub responses.
R02/F14.1: Grant/Revoke and error/retry keyboard checks at 390/1280 px,
plus existing pagination/late-read cases, in Chromium/Firefox/WebKit.
These tests open the access panel through host action openProjectAccess;
Neko currently has no separate button for that action. Visible project-role management
is in the global accounts tab. We do not claim another
UI entry point merely because a function/modal exists.
Collaboration, query, workflow and notification tests also use the new API.
R02/F14.2: `test_account_concurrency.py` runs opposite grant/revoke
and replace/clear-roles commands from two administrators in local/team. It checks
commit-order results, DELETE role preservation, actual member
access and rejection after actor role/activity changes or target deactivation
between HTTP checking and writing. Role UI additionally reconciles a late ACK
with current state after another administrator's change; [PROJECT_ROLES](PROJECT_ROLES.md).
Results: [PROGRESS](../implementation/PROGRESS.md). Physical devices and
sustained multi-administrator load remain separate acceptance. M03–M06 migration is complete;
current release gates are described in [RELEASE_READINESS](RELEASE_READINESS.md).
