# Guest and download-access administration

M04g,2026-09-25. [OpenAPI](../../schemas/guest-access.openapi.json),
[ADR0020](../adr/0020-guest-access.md). [Guest login](GUEST_ACCESS.md),
[downloads](PROJECT_EXPORTS.md) are separate contracts.

## Contract

GET/PATCH `/api/v1/projects/{project_id}/guest-access` requires current active
administrator session. Membership/project/guest grants do not authorize reading
this configuration. PATCH needs shared CSRF/origin. No query parameters.
Bootstrap/Projects API supplies ID; no parallel folder-based entry points.

Account cookies/password setting require HTTPS or direct loopback; plain LAN
HTTP rejected. [Sessions transport/migration](SESSIONS.md#browser-transport).

GET returns success, project_id, allow_guest_edit, download_allow_user,
download_allow_guest, has_password, revision. Boolean defaults: false/true/false.
No plaintext/hash/other metadata exposed. Revision fingerprints flags, password
hash, project ID, policy generation/private link state, not entire project;
description/plugin changes do not cause access-policy conflicts.

PATCH requires all 3 flags/read revision. Optional password:15–1024 Unicode
characters, no case/symbol requirements, spaces retained:

- Omitted leaves current password.
- Exact empty string removes hash without disabling guests.
- Nonempty sets password/enables allow_guest_edit even if requested flag false.
- Same password/target flags safely retries, current snapshot without new salt
  or another session invalidation.

Null, numbers, arrays, string booleans, unknown fields rejected. No server automatic
retry/conflict overwrite. Preserve password while enabling guest download:

```js
const url = `/api/v1/projects/${projectId}/guest-access`;
const policy = await scriptNekoApi.request(url);
const saved = await scriptNekoApi.request(url, {
  method: 'PATCH', json: {
    revision: policy.revision,
    allow_guest_edit: policy.allow_guest_edit,
    download_allow_user: policy.download_allow_user,
    download_allow_guest: true
  }
});
```

400 validation;401 no administrator session;403 inactive/wrong role/CSRF;
404 missing/retired project;409 changed policy;503 DB. Service error fields:
success: false, code, error; shared CSRF may omit code. Conflict needs explicit
new snapshot/user decision, no hash disclosed in errors.

## Transaction and retry

GuestAccess uses ProjectsUnitOfWork/project repository, no separate settings
table/copy. Injected Werkzeug hashing/comparison runs outside SQLite transaction.
First authorize/read snapshot; before transactional write, recheck activity/role,
project/revision. Changes during expensive work yield409 without writes.

Flags/password replacement/removal publish one project patch/commit; post-SQL
exception rolls all back, retaining unrelated current metadata. Hash/enabled flag
cannot publish partially. This milestone needed no DDL (then SQLiteV7).

Idempotency concerns **desired state**, not durable operation identity. Already
matching password/flags succeeds even with old revision, without proving who set
them. Different state requires revision match; old request never overwrites newer.
Actual password/allow_guest_edit changes rotate policy generation/revoke existing
link in same commit; disable-enable cannot revive earlier generation(ABA).
Download-only changes retain grants/link. Identical state no-ops without repeat revocation.

Unlike old POST, same password does not force re-login: needed for safe retry
without plaintext/weak password digest in receipts. Change password to rotate.
Disabling blocks later requests; reenabling cannot restore old grants.
[Guest-link lifecycle](GUEST_LINKS.md).

## Panel

Opening settings invokes one loadGuestAccessState. Checkboxes/Set/Clear disabled
until read and throughout save. Password remains editable/read retains draft.
New open rejects earlier replies; old-open write completion refreshes newer panel
without erasing its password. Host #guest-access-status/status role shows errors/
retry/reload. Uncertain retry sends exact stored body; conflict directs to read,
then deliberate new action/revision. Success clears password only if still equal
to sent text. Draft lives in tab memory/DOM, not localStorage/SQLite/logs; reload
loses unsent password. Existing click-handler names/DOM1 unchanged.

## Migration and evidence

Removed6 guest_edit/guest_password/download_access GET/POST editor routes and
3 TemplateManager setters after caller migration, no aliases. New administration
uses GuestAccess/v1 or explicit-actor service, not arbitrary metadata patches.
Existing project policies/exporter read same stored fields; SDK/Cloudflare
unchanged. Chat/uploads/statistics are separate. Fixtures use new service/API,
not production aliases retained for tests.

Since M04ac, public unlocking is GuestEntry POST project guest-session and rechecks
this policy after challenge/password verification. [GUEST_ENTRY](GUEST_ENTRY.md).
Evidence: test_guest_policy.py local/team, guest/catalog/export/group/avatar/role
regressions and actual mobile delayed-response test_guest_policy_ui.cjs.
[E11 results](E11_RESULTS.md). Physical devices, long load/full administrator-
operation audit are outside this acceptance.
