# Project roles — current F28 contract

The Users panel in Global Settings uses Projects API v1. The editor no longer has a separate roles panel, and the former role-write endpoints are unsupported. This implements the owner's decision of 23 September 2026: migrate consumers and remove replaced entry points while preserving functionality and data.

## API

`GET /api/v1/projects/{project_id}/members/{user_id}/roles` returns `{"roles":["editor","proofreader"]}`. These are explicit project roles, without inherited global defaults. An empty list does not imply that the user has no global roles or independently granted membership.

`PUT` at the same address requires `{"roles":[...]}`. Allowed values are `translator`, `editor`, and `proofreader`. The server deduplicates and sorts the result. The field is required; null, strings, unknown roles, incorrect JSON types, and unsupported fields return 400 without changing data.

A nonempty list replaces the roles and grants membership in one transaction. An empty list removes explicit roles and revokes membership in the same transaction. A database exception rolls back both changes. Global roles remain unchanged. Roles have no CAS/revision: the last committed operation wins.

An active administrator account is required. Reads and writes verify that the project and user exist; a deleted project returns 404. An inactive user can be inspected and have roles removed, but cannot receive access. Guests receive 401 and members 403. Shared CSRF and origin checks apply. Public projects do not give guests an exception for role administration.

The machine-readable specification is `schemas/projects.openapi.json`, schema `ProjectRoles`. HTTP is handled by `adapters/http/projects.py`, policy by `ProjectsService`, and SQL by `ProjectsRepository` within one Unit of Work. The API path and repository operations use the durable project ID. K07a/V26 stores roles in `translator_user_project_roles.project_id` with an FK to `projects.id`, removes the former `project_folder`, and preserves account/role assignments. Related grants retain their IDs, timestamps, and authors. There is no additional folder-based read/write path.

## Consumer migration

Removed without aliases or redirects:

- GET/POST `/editor/<folder>/api/user_roles/<user_id>`;
- POST `/admin/users/<user_id>/roles`.

The former addresses return 404. Integrations obtain IDs from `GET /api/v1/projects?limit=100&offset=0`, traverse subsequent pages, then use the GET/PUT described above. Do not include a folder in the PUT body. The original API rollout retained the tables; K07a/V26 later changed persisted role/grant relationships to project IDs without changing their meaning.

The host panel loads the paginated v1 project list, skips drafts, and uses IDs as selector values, role keys, and write identifiers. A changed name/folder in the loaded list cannot move the selection to another project. Users and roles come from paginated `GET /api/v1/users`; see [Accounts](ACCOUNTS.md). M02b removed `/admin/access/*`; the separate membership panel also uses v1 ([Project members](PROJECT_MEMBERS.md)).

The panel prevents concurrent local writes for the same account. After PUT completes, including errors, it reloads the current account/role list; a failed read displays a message instead of stale data. A late acknowledgement is not applied to the cache because another administrator may already have committed a later change. Refresh invalidates older GETs while retaining the selected project and, where appropriate, focus. There is no automatic PUT retry or change subscription: state can change again after a successful GET. Offset-paginated project lists are not snapshots during concurrent changes.

## Evidence and limits

`test_project_roles_http.py` covers local/team profiles, validation, ACL, CSRF, missing users/projects, inactivity, transaction rollback forced by a database trigger, and absence of old routes. SQL exceptions propagate in test mode; a normal server returns 500 without a partial write. `test_projects_http.py` validates the new response against OpenAPI.

`test_admin_workflows_ui.cjs` covers account creation, role changes, reload, actual member access and revocation, write errors, a paginated 101-project list, and late reads. Pagination uses browser fixture responses; the real write test reaches the actual database.

R02/F14.2: `test_account_concurrency.py` exercises actual transactions by two administrators in local/team profiles, opposing replace/clear and grant/revoke operations, and permission rechecks before writes. `test_admin_workflows_ui.cjs` uses independent accounts/sessions: it delays the first administrator's acknowledgement after commit, then the second replaces the roles. The panel shows current state with and without a refresh while waiting. A separate scenario rejects an old GET after changed roles and account activity have been read.

Physical phones, screen readers, and sustained multi-administrator load remain separate acceptance work. Results: [Progress](../implementation/PROGRESS.md).
