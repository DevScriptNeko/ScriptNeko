# Projects — Current author contract

Public HTTP: [OpenAPI](../../schemas/projects.openapi.json).
Relations: [PROJECT_ID_RELATIONS](PROJECT_ID_RELATIONS.md).
Results: [PROGRESS](../implementation/PROGRESS.md).

## Identity and services

`projects.id` is the sole selector for an existing project. `folder` and
`storage_key` describe storage. A folder equal to another project's ID affects
neither reads, permissions nor writes. There is no `by_folder` or ID/folder fallback.

The service receives an actor ID and reads current permissions in its own
unit of work. It imports neither Flask, SQLite nor sessions. Factory injects UOW,
recoverable storage creation, retirement and cache invalidation.

```python
service = runtime.projects
page = service.list(actor_id, limit=50, offset=0)
project = service.create(actor_id, {
    'folder': 'Example', 'name': 'Example', 'templates': [], 'status': 'draft',
})
service.get(actor_id, project['id'])
service.set_status(actor_id, project['id'], 'active')
service.assign(actor_id, project['id'], member_id, roles=['editor'])
service.assign(actor_id, project['id'], member_id, remove=True)
service.retire(actor_id, project['id'], delete_folder=False)
```

The list has `items,total,limit,offset`, `folder,id` ordering, limit 1–100 and offset
0–2147483647. Successive pages do not form a browsing-session snapshot. Administrators
see active catalog entries; others see only assigned projects. Draft means the configuration
stage. An unrelated or retired project returns 404. Creation, status changes and
membership changes require an administrator.

Create requires a safe, unique folder and a 1–200 character name; it is not
an upsert. A tombstone reserves the folder even after files are deleted. Retirement
preserves historical IDs and revokes membership/roles. Directory deletion occurs only after
SQLite commit is confirmed. [Retirement](PROJECT_LIST_AND_RETIREMENT.md).

Ordinary create prepares an empty directory in private staging, writes a durable
V1 intent with project ID and directory identities, publishes storage and commits
the catalog in SQLite. `ProjectCreations` spans the transaction and later reconciliation.
A fresh read after writer closure also protects a commit whose acknowledgement
was lost. Rollback removes only its own unchanged empty directory; it does not use
recursive deletion. Unrelated/changed files require manual reconciliation,
while staging without durable evidence is retained without reserving the project name.

Create has no operation_id or automatic adoption of an existing project.
After 503, inspect the project catalog before retrying. A committed
project remains visible with the same ID; repeated create yields 409.
Metadata and recipe names must be valid Unicode; 400 precedes mutation.

## Adapters and browser

`ProjectsRepository.get(id)` reads only by ID. `at_location(folder)` is
a separate exact resolver for HTML pages and new-import collisions. Pages
`/editor/<folder>/` and `/translator/<folder>/` pass IDs to downstream services.
A use case does not select its lookup mode through a flag.

`ProjectCatalog.get(id)` is a detached private host projection. Do not
publish it as an API response or pass it to a plugin. Plugins use the
public SDK. `ProjectRecipes` receives an ID or authoritative snapshot with an ID;
it does not find a project from a file path.

Dashboard buttons retain IDs from the rendered snapshot. Settings,
status, retirement and export do not rediscover an owner by name.
Write locks are keyed by ID. File preview receives its label separately from
`{project_id, file_key}`; retry retains the target. Configuration confirms the read
ID, writes with a revision and retains the form on error.
[Configuration](PROJECT_CONFIGURATION.md).

Guest/download access uses GuestAccess, chat uses ProjectFeatures, information uses
ProjectInfo, and statistics use ProjectStatistics. Each service checks current
permissions. ZIP and finalization use ProjectImports:
[import and publication](PROJECT_IMPORTS.md).

`ProjectError.code`: invalid→400, unauthenticated→401, forbidden→403,
not_found→404, conflict→409, too_large→413, unavailable→503. HTTP uses a session,
same-origin and `X-CSRF-Token` for writes. An error does not become success.

## Migrations and upgrade

At this migration checkpoint, the schema is **V31**. V1–V31 and `legacy_schema.py` are a frozen migration
chain, not a parallel runtime API. Append the next migration at the end
of the registry. The function uses the existing connection; it performs neither commit,
rollback, executescript, networking, a second database nor game-file writes. DDL, data
and ledger succeed or roll back together. Do not guess relations or delete
historical tables merely because no current writers remain.

Acceptance covers the previous-version database, IDs/content, FK/integrity, process
interruption before commit, retry and backup restoration. Seeds in
`tests/fixture_data.py` are only for temporary data, outside runtime/SDK.

Upgrading an existing installation: stop the host, verify a backup,
run preflight and upgrade into a **new directory**. Procedure:
[OPERATIONS](../OPERATIONS.md), [preflight](PROJECT_ID_RELATIONS.md). Check
projects, dialogue, history, accounts and export before switching installations.
Rollback requires the entire backup and compatible code in a separate directory. Older code
must not run on a newer database. Do not manually change the ledger, adoption hashes
or preserved `projects.json`.
