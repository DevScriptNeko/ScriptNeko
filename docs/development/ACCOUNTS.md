# Account administration — M02a

AccountsService uses a SQLite repository and HTTPv1 adapter. Application factory
injects Unit of Work/password hashing; service imports neither Flask, SQLite,
global runtime nor old DB helpers. Existing account/login hashes remain compatible.
K07a/V26 moves membership/role relationships to durable project IDs without
changing accounts or passwords.

## Administrator API

| Method/path | Result |
|---|---|
|GET `/api/v1/users?limit=100&offset=0`|items, total, limit, offset; stable ID order|
|GET `/api/v1/users/{user_id}`|Public account description|
|POST `/api/v1/users`|Create;201/Location of new resource|
|PUT `/api/v1/users/{user_id}/password`|Replace password;`{"success":true}`|
|PUT `/api/v1/users/{user_id}/activation`|Set active state; account description|

All operations, including reads, require an active administrator. Shared HTTP
checks session/origin and mutation CSRF; service rechecks authorization inside
transaction. Guest401, member403, missing account404, invalid400, conflict409.
Duplicate-name errors expose no SQL.

POST: username, password, optional role(default translator). Trimmed username
3–100 characters, password15–1024 without trimming. Account roles admin/translator;
project editor/proofreader roles belong to Projects API. Existing DB uniqueness
comparison remains; no case/Unicode-normalization migration.

Password updates require string password; activation requires boolean active.
Missing/null/wrong/unsupported fields rejected. Admin cannot deactivate self409,
but may explicitly activate self. No account-deletion UI/API.

Password changes invalidate old session stamp on next request, including an
administrator changing their own password; sign in again. Deactivation blocks
login/subsequent old-session requests, not an already authorized response.
M04ai.2 revokes registry sessions; reactivation never restores old cookies.
[Session lifecycle](SESSIONS.md).

Public account fields only: id, username, role, boolean is_active, created_at,
projects list of 32-character lowercase hexadecimal project IDs, and project_roles keyed by those IDs.
projects means explicit membership. Roles retained after membership revocation
remain visible but grant no access alone. No folders/legacy aliases. Clients join
IDs to Projects API to display names/folders. Repository fetches no passwords,
hashes or creator data. Relations exclude retired projects. Page/relations share
one transaction; successive pages are not one snapshot. Limit1–100, offset 0–2147483647.

Machine contract: schemas/accounts.openapi.json1.1.0. Connection/DB failures are
not masked as empty accounts/roles. Transaction exceptions roll back, propagate
in tests and become ordinary server500.

## Removed entry points and clients

Removed without aliases: GET /admin/users; POST /admin/users/create;
POST /admin/users/{uid}/password; POST /admin/users/{uid}/toggle.

Both loadUserList/management modal and Global Settings Users tab read v1 pages.
Create/password/activation use shared HTTP client. Create blocks duplicate submit,
retains fields on error, no automatic POST retry; after lost response inspect the
list first. Same-account password/activation actions serialize locally. List
generations reject older responses.

Create disables fields while saving to preserve focus. After success/failure,
focus returns to submit origin only if user remains on that surface. Refreshed
lists restore actions by account ID despite Activate/Deactivate label changes.
Global project selector uses IDs/role keys, names as labels and retains a selected
still-existing project. Role writes restore checkbox by account/role ID even
if list changed while awaiting response. Late writes never steal another field's
focus or alter reopened modals. holdAccountFocus temporarily focuses stable
tabindex=-1 container. Controls identify data-account-id/data-account-action;
restore checks current focus/visibility. UI state only, no new data/API. Project
selector accessible name includes account.

M02b moves access management to [Projects membership](PROJECT_MEMBERS.md), removing
/admin/access/*. M04ai.1 moves own account/password to [SelfAccount](SELF_ACCOUNT.md),
removing /me,/me/password. M04ai.2 moves login/logout/session registry to
[Sessions](SESSIONS.md). First-admin bootstrap stays in composition root.

## Verification and concurrency

test_accounts_http.py covers real local/team passwords/sessions, validation,
duplicates, pagination, secret omission, CSRF/ACL, missing account, self-deactivation,
failed-reset rollback, OpenAPI/routing. test_admin_workflows_ui.cjs covers both
forms, retry/duplicates, literal names, activation/password,101-account list,
project-role integration. Baseline:[E11](E11_RESULTS.md).

R02/F14.1: both dashboard-global/translator-modal entry points,3 engines,390/1280 px
keyboard, retry, activation/roles, project/focus restore, Escape to actual opener.
Late role acknowledgements after refresh preserve focus or respect move to new-
account form. Dependent pagination/late GET/password reset repeated.
[Exact scope/results](../implementation/PROGRESS.md).

R02/F14.2: test_account_concurrency.py uses2 admins, independent sessions and actual
overlapping local/team HTTP, barriers before transaction/during SQLite write.
Covers opposing activation, last committed password, inactive reset, mutual admin
deactivation and actor-role/activity revocation between HTTP check/transaction.
Reactivation never restores old session; role/membership conflicts also recheck
target activity. BEGIN IMMEDIATE serializes writes: last commit controls state,
response describes its own operation, not permanence against later admins.
Mutual deactivation cannot disable both because second rechecks actor. Global
role change uses fixture; public API cannot edit an existing account's global role.

After any role save, including error/uncertain outcome, panel rereads current list
rather than applying stale ACK. GET generation rejects pre-refresh reads; project/
focus rules remain. No other-admin subscription; later edits appear on next read.
No activation/password CAS or account-create operation IDs. Physical devices/
large installations remain separate acceptance. [F14.2 results](../implementation/PROGRESS.md).
