# Project links in V3

V3 has one HTML renderer and one current resource API. Human-readable HTML
locations use a project folder; application commands use the stable project ID.
The `project_id` query field binds a generated HTML link to its original owner.
It is not another API, an authorization token, or a compatibility alias.

## Location and identity

An editor link has this shape:

```text
/editor/Island/?project_id=<project-id>
```

`Island` identifies the storage location. `<project-id>` is the actual project's
immutable ID. A folder that happens to look like an ID remains a folder in this
route. Resource requests instead use `/api/v1/projects/<project-id>/...` and the
canonical document/entry IDs required by each command.

Generated links must include both values from the same captured project
snapshot. Encode the folder as one path component and encode query values with
the URL utilities for the current runtime. Preserve existing file, entry, task,
and overlay selectors when adding `project_id`; do not concatenate unescaped
user input or rediscover an owner from its folder immediately before a write.

The same identity binding applies to these HTML entry points:

| Page | Path |
| --- | --- |
| Editor and project workspace | `/editor/<folder>/` |
| Password entry for guests | `/editor/<folder>/access` |
| Standalone project statistics | `/editor/<folder>/stats` |

Project cards, task and entry notifications, native/web overlay destinations,
and generated public editor links carry the captured ID. A public address
changes the server origin; it does not change the project identity or permissions.

## Resolution, access, and failure

`project_page_context.page_project()` resolves the project before page-specific
access checks and caches the result for that request. When `project_id` is
present, the identified active project must exist at the exact requested folder.
An unknown, retired, or mismatched ID receives `404` without an editor or guest
bootstrap. Duplicate, empty, or overlong ID query fields receive `400`. There is
no retry that silently switches to the current owner of the folder.

A manually entered folder URL without `project_id` resolves the active project
at that location. Its editor, statistics, and password/login redirects capture
that ID before leaving the page. Saved application links should always contain
the ID rather than depend on a fresh location lookup.

An ID does not grant access. Membership, project roles, public statistics,
guest policy and the current password stamp remain authoritative. A password
grant belongs to the project ID; granting access to one project never unlocks
a replacement. Retiring a project keeps its identity and historical records and
currently reserves its folder/storage key, even if project files are removed.
The identity guard also protects captured links during deliberate storage
relocation, imports, or future administrative migration of a location.

A project-read database failure produces a bounded `503` response without
database paths or a replacement bootstrap. It must not be interpreted as an
unknown project and redirected to another owner.

## Login and guest entry

The shared `editor_destination()` helper carries only `project_id` and the
known editor selectors `file`, `entry`, `task`, `overlay`, and
`standalone_overlay`. A password challenge preserves these values through the
access page, its account sign-in link, and successful guest entry. Statistics
login returns to `/stats`; editor login returns to `/` within that project.
Unrelated query fields are not copied into these return destinations.

The captured ID remains in `next` during account sign-in. If the project is
retired or moved while the user signs in, following the return destination fails
instead of opening an unrelated project. Login still validates that `next` is a
local path. The V3 tab hash is owned by client-side workspace navigation and does
not reach the server in HTTP requests.

## Guidance for contributors

- Read the project ID from the public page bootstrap or canonical API result.
  Keep the folder for display and HTML location only.
- Use the current `/api/v1` contract, IDs, revisions and operation receipts for
  changes. Do not introduce a folder-based command adapter or a fallback ID.
- Build navigation with captured identity and normal URL encoding. Preserve the
  current tab/hash in client navigation without replacing it with a stale URL.
- Treat `404` as an unavailable captured project and `503` as an unavailable
  read; neither result permits choosing a different project.
- Keep access policy checks in the existing services. Page identity binding is
  an additional ownership check, not a replacement for authorization.

## Focused regression coverage

`tests/test_project_page_identity.py` exercises real Flask routes and disposable
SQLite applications: current policy and locale, ID-shaped folders, malformed
selectors, captured editor/statistics login returns, password entry, retired
links, current notification URLs and database-read failure. Its replacement
setup explicitly relocates a retired fixture and then uses canonical project
creation; ordinary retirement does not release a folder for reuse.

Run the focused file with:

```powershell
.venv/Scripts/python.exe -X utf8 -m unittest discover -s tests -p test_project_page_identity.py -v
```

Guest-entry, guest-access, access-policy and notification suites verify the
underlying access policies separately. Test evidence and counts belong in the
acceptance record; this document describes the contract, not a test result.
