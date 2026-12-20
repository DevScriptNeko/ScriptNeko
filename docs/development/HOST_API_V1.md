# Host APIv1 and SDK 2.0 — H03/H03a

This is the H03/H03a migration checkpoint from 1 October 2026. Its SDK 2.0
label and route totals describe that checkpoint; the current host SDK is
2.21.0. Current extension contracts are documented in [PLUGIN_SDK](PLUGIN_SDK.md).

Milestone2026-10-01: all 7 remaining old host API operations removed. No redirects,
aliases or folder-based project action payloads. At that date the app registered
142 Flask rules/164 method-path operations: **151v1**,9 pages,3 asset entries and
`/healthz`, excluding automatic HEAD/OPTIONS. The extra operation separates
global/project plugin actions.

## Migration map

| Removed operation | Current operation |
|---|---|
| GET `/plugins/api/settings` | GET `/api/v1/settings/plugins` |
| POST `/plugins/api/settings/<pid>` | POST `/api/v1/settings/plugins/<pid>` |
| POST `/plugins/api/default` | POST `/api/v1/settings/translation-provider` |
| GET `/plugins/api/catalog` | GET `/api/v1/translation-providers` |
| POST `/plugins/api/actions/<pid>/<action>` global scope | POST `/api/v1/plugins/<pid>/actions/<action>` |
| POST `/plugins/api/actions/<pid>/<action>` project scope | POST `/api/v1/projects/<project_id>/plugins/<pid>/actions/<action>` |
| GET/POST `/appearance/api/settings` | GET/POST `/api/v1/settings/appearance` |

Settings retain H01/H02 revisions, atomic last receipt, current authorization and
deliberate retries. Details:[plugins](PLUGIN_ADMINISTRATION.md),
[appearance](APPEARANCE_SETTINGS.md). Custom HTTP consumers must use these URLs
and [OpenAPI contracts](../../schemas/frontend.openapi.json); open tabs must load
updated JS. `/plugins/` still navigates to settings. HTML/asset URLs are current
entry points, not old-API aliases.

## Actions and project scope

Both action routes require exactly `{"payload": {...}}`, without query parameters.
Outer project, project_id, user_id, is_admin fields are rejected. URL project ID
is32 lowercase hex characters; folders are not recognized. URL scope must match
the manifest; global actions cannot use project URLs or vice versa. Project
actions require an existing project and membership/admin role; editor guests
cannot run plugin actions. Plugin validates payload contents; they never grant
host permissions or select host project scope.

Service-layer `PluginActions` uses registry port and credential/project unit of
work. It first checks session, ACL and action role. Adapter admits registry
operation (load/startup, active-call counting, cancellation). After startup the
service **rechecks** session/role/ACL before invoking callback. Unused prior
manager.invoke_action path was removed.

Arbitrary plugin code runs outside DB transactions. No lock spans the whole
callback, and effects cannot be rolled back generically. Revoking access during
an admitted callback does not kill trusted Python; public host services still
check current authorization for their own operations. Plugins own external
effects/idempotency. Actions have no automatic retry/general host receipt.
Startup is trusted lifecycle outside transactions, not atomic configuration publication.

HTTP body limit 2 MiB; normalized UTF-8 JSON1 MiB; finite numbers only. Session, CSRF
and same origin required; result must be JSON. Success:`{"success": true, "result": ...}`.
Contract/scope400, access401/403, missing action/project404, size413, type415.
`PluginError` retains HTTP400 and code, current, uncertain. Unexpected callback/
serialization failure returns500/uncertain: true without potentially secret
exception text. Never retry it automatically.

## SDK and consumers

At this milestone Python/JS reported **SDK 2.0.0/plugin API 2**. Project identity
is `project_id` in TranslationRequest, ActionContext, Invocation and Python hooks;
`projectId` in ScriptNeko, host and JS events. Global context: None/null. No project
field or folder fallback. Page bootstrap includes only repository-resolved IDs.
Manifest selects action scope; host services reauthorize ID-based access each time.

Bundled plugins, examples and TypeScript use API 2; host rejects API 1 before
entry-point import. Authors need [SDK migration](PLUGIN_SDK.md#author-migration-from-api-10).
SQLiteV20 rewrites saved requests/outbox once, preserving statuses/receipts; it
does not move installation files/directories.

## Evidence and remaining scope

check_http_surface.py has no HOST_API exceptions. A new non-v1 host operation
fails even if present in OpenAPI; pages/assets/health have separate closed lists.
test_host_api_v1.py covers removed routes, URL-only identity, scope, limits, current
ACL, revocation during startup, no ActionContext aliases and both page bootstraps
in local/team. SDK tests verify exact URLs/no folder in JSON. Workbench browser
tests execute an actual project action; Cloudflare tests do not open real tunnels.

[PROGRESS](../implementation/PROGRESS.md) records tests, including an old-client
JSON remnant found/fixed by tests. H04 remained open when this migration report
was written; its later [results](H04_RESULTS.md) are separate. This migration
alone does not accept every R02 device or public release. Current SDK versions
are documented in [PLUGIN_SDK](PLUGIN_SDK.md).
