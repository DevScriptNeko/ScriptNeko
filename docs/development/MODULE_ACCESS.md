# Account and project module access

The module controls narrow the existing project ACL. They never create project
membership, action roles, guest authority, an AI approval or a paid-model budget.

The effective permission is the intersection of:

1. The existing current account, project membership or explicit guest authority.
2. The module enabled for the project.
3. The module allowed for the account (administrators bypass this account ceiling).
4. The existing action role, resource ownership, AI approval and budget checks.

Administrators can always manage module settings. A project module disabled by an
administrator is disabled for feature use by administrators as well. Disabling a
module retains its content and previous action roles, so enabling it restores the
same work without recreating grants.

The registered module keys are `dialogues`, `tasks`, `translation`, `characters`,
`glossary`, `statistics`, `graphics`, `chat`, `ai_chat` and `notes`. The `notes`
control also hides the existing browser-local personal notes UI; it does not move
those private notes to server storage.

## Storage and compatibility

Schema migration 64 creates `account_module_access`, `project_module_access` and
`module_access_operations`. Absent account policies allow the existing features.
Absent project policies keep existing defaults. Invalid stored policy data fails
closed.

The existing project metadata fields `allow_graphics` and `allow_chat` remain the
only project switches for graphics and chat. The new project policy stores only
the other eight switches. Saving the global project module editor updates these
two existing fields in the same transaction, while edits through the existing
project feature settings are immediately reflected by the new module editor.

The AI chat module checkbox is an upper bound. A nonadministrator still requires
the existing per-project `allow_ai_chat` approval and its token/call limits. Enabling
the module checkbox alone cannot approve the account for paid AI chat.

These module policies are installation-local authority, like account credentials
and local user grants. **Do not copy these tables into project packages, game
patches, plugin packages or recipes.** Importing project content must not import
or create account module grants. Plugin actions and AI tools use the current host
policy for their owning account and project; they cannot grant themselves access.

## API and optimistic updates

Administrator-only endpoints:

- `GET/PATCH /api/v1/settings/module-access/accounts/<user_id>`
- `GET/PATCH /api/v1/settings/module-access/projects/<project_id>`

A read returns `success`, `kind`, `subject_id`, `revision` and a complete `modules`
boolean map. A PATCH supplies exactly `operation_id` (32 lowercase hex characters),
`revision` (the last opaque integer revision) and that complete boolean map.
Revisions fit exactly within JavaScript's 52-bit integer range and include both
the durable policy generation and the effective legacy chat/graphics switches.

Updates are atomic and retain operation receipts. Retries recheck the current
administrator and a current live subject before replaying a receipt. A changed
revision produces `conflict` and the current settings; a reused operation ID for
different content produces `operation_conflict`.

## Use in services and live delivery

`domain.module_access` exposes `effective_modules`, `module_allowed` and
`require_module` over a caller-owned SQLite connection. These helpers deliberately
do **not** authorize project membership; the owning service keeps that check in
the same unit of work. HTTP checks, view visibility and model tool declarations
alone are insufficient: canonical service reads/writes, job execution, SSE and
socket delivery must also check the current ceiling.

Notification queries filter module targets before counts and pagination. Their
cursor scope includes the effective module map, so a settings change invalidates
an old cursor instead of disclosing a now-hidden page. Existing notification and
message rows remain untouched. Presence snapshots remove dialogue selections
from recipients without dialogue access and show AI participants only for the
accessible resource module and translation module.

After a successful settings commit, the host emits a data-free invalidation:

- Project: `modules.v1.changed` with `kind`, `subject_id` and `project_id` to
  currently authorized subscribers of that project.
- Account: `modules.v1.changed` with `kind`, `subject_id` and the current account
  `subscription_id`, only to that account's subscribed sockets.

Clients refetch their effective capabilities. The event is an invalidation hint,
never a grant and never a substitute for current server-side authorization.
