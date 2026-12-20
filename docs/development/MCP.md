# MCP — connecting ChatGPT to ScriptNeko projects

Original integration checkpoint: 12 October 2026; current tool-catalog details below are checked against source. The integration is implemented and tested locally with the official MCP SDK and isolated data. A real ChatGPT account connection through public HTTPS requires an installation-owner-selected address and separate acceptance. This document does not claim that external test was completed.

MCP lets AI clients read selected projects and, with separate consent, write translations, glossary terms, tasks, and comments on behalf of ScriptNeko accounts. It does not expose arbitrary processes, global configuration changes, or the ordinary paid file-translation queue. The expanded graphics API also supports explicitly authorized uploads and image-editing jobs; a paid image-edit request requires its own cost confirmation and budget, as described below.

Connecting MCP requires no OpenAI, Gemini, or DeepSeek API key. Provider keys belong to separate translation/image-editing services, not OAuth connection authorization.

The optional **Graphics** module includes the original six tools list_graphics, get_graphic, get_graphic_image, add_graphic_comment, update_graphic_text, create_graphic_task and the expanded catalog described below. The first two read bounded metadata, versions, and comments. get_graphic_image returns an actual resized image as native MCP ImageContent after access revalidation, without a public URL. Text changes require both OAuth scopes/current graphic permissions and check metadata revision, original version, and localization revision; they change neither pixels nor version approval. Graphics must be enabled for the project.

Graphic tasks use the canonical task service and atomically record graphic/optional-version/comment relationships, history, and operation results, without copying tasks between modules. Complete arguments, limits, privacy, and separation from paid chat: [Graphics AI](GRAPHICS_AI.md) and [Graphic actions](GRAPHICS_AI_ACTIONS.md).

## Installation on Windows

The offline distribution already bundles its supported dependencies; it needs no library download at first launch. The following commands apply to **source/development installations**. Stop ScriptNeko before changing the environment. In PowerShell at the source root:

```powershell
.\Install.ps1 -MCP
.\Start.ps1
```

The default desktop profile includes native overlay support. For a server without that interface, use Install.ps1 -Profile server -MCP. Optional Gemini support can be selected together:

```powershell
.\Install.ps1 -MCP -Gemini
```

The source installer uses locked Python 3.14.8 and uv.lock versions. Extra mcp contains mcp==2.2.0 and a2wsgi==1.10.10. Restart after updating. Subsequent source synchronization should specify every required optional extra because unselected extras may be removed. Installing dependencies alone does not enable remote access.

Start.ps1 defaults to 127.0.0.1:20134. Preserve the existing data directory; pass the same -DataDir when using an explicit location. Enabling MCP creates neither another database nor copied projects.

## Host configuration

Administrators open **Global settings → MCP / AI integrations**. MCP is initially disabled. The installation owner chooses public addressing and enables it.

1. Expose the host over HTTPS using a reverse proxy or Cloudflare plugin. ChatGPT cannot directly reach local http://127.0.0.1:20134.
2. Enter only the origin in **Public HTTPS address**, such as https://scriptneko.example.com. Omit /mcp, paths, queries, fragments, and default port 443. Hostnames must be lowercase.
3. Check exact OAuth client addresses below, enable **Remote MCP**, and save.
4. Copy **MCP address for ChatGPT**, such as https://scriptneko.example.com/mcp.

Login/consent also require HTTPS. Proxies must forward the correct scheme and original public Host. Default trusted peers are only 127.0.0.1/32 and ::1/128; other deployments need explicit TRUSTED_PROXY_NETWORKS. Never trust all addresses. TLS setup: [Team/TLS deployment test](R02_TEAM_TLS_RESULTS.md).

Cloudflare Quick Tunnel origins are temporary. Starting a tunnel does not automatically change OAuth identity. When its address changes, save the new MCP origin, update ChatGPT's connection, and consent to projects again. Any MCP configuration change, including origin/client lists, invalidates existing codes/tokens/consents. Disable/reenable does not restore old tokens. Stable origins simplify ongoing use.

## Exact OAuth addresses and CIMD

ScriptNeko supports public OAuth clients through CIMD: the client-metadata document URL is client_id. No client secret is required; PKCE S256 and scopes scriptneko:read/scriptneko:write are used. Read is mandatory; write is optional. There is no dynamic client registration endpoint or manually issued token bypassing consent.

The host's default stable-ChatGPT configuration is:

| Field | Exact value |
|---|---|
| Allowed client metadata URL / client_id | `https://chatgpt.com/oauth/client.json` |
| Allowed redirect URL | `https://chatgpt.com/connector_platform_oauth_redirect` |

The actual ChatGPT connection configuration identifies its document/callback. It may use a callback-specific URL such as https://chatgpt.com/oauth/{callback_id}/client.json. In that case, copy the **actual pair** into expandable **Allowed OAuth client addresses**, one URL per line in its field. Never enter literal {callback_id}.

Callbacks must appear in both the client's document and host allowlist; document URLs must also be approved. Matching is exact, without wildcard/domain-wide trust. The server fetches metadata through verified public HTTPS peers, without redirects/environment proxies, with a 64 KiB cap. Validated metadata is cached for one hour. The document's methods must include none.

[Official OpenAI OAuth documentation](https://developers.openai.com/plugins/build/auth) describes stable/callback-specific modes. Always confirm the actual pair in your connection settings rather than assuming host defaults match every client/account configuration.

## Adding a connection and user consent

In ChatGPT's MCP/plugin connection management, add a custom server using the HTTPS /mcp address and select OAuth. Labels/availability depend on account/workspace policy; consult [Official connection instructions](https://developers.openai.com/plugins/deploy/connect-chatgpt).

Authorization opens ScriptNeko login in a browser. Sign in with the account whose projects should be used. Consent shows the client and projects available to that account. Search/select projects and choose **Share selected projects**. At most 100 projects can be approved per connection; none are automatically selected.

To permit changes, the client must request scriptneko:read scriptneko:write. Consent then displays a separate unchecked **Allow AI to edit selected projects** checkbox. Explicitly select it to authorize writes; leaving it unchecked grants read only. Upgrades do not expand existing connections' permissions. Reauthorize old read-only connections with both scopes and approve writing. Write tools invoked without sufficient consent return insufficient_scope and an OAuth challenge for reauthorization.

Consent narrows existing account rights. Administrators also share only selected projects. New project grants do not automatically expand existing consent. Membership revocation blocks that project; password changes, account deactivation, or consent revocation block corresponding tokens.

Users see their own consents under **Global settings → MCP / AI integrations → Your AI connections**. **Revoke access** invalidates the full consent on ScriptNeko; removing a client-side shortcut does not replace host revocation. To change shared projects, revoke and approve a new consent.

Shared data includes dialogues, tasks, comments, glossary, and visible author names. Choose projects appropriate for the AI client. Revocation blocks subsequent reads but cannot erase data already delivered. Write consent never replaces project roles: approval still needs approval permission, tasks retain module rules, and clients supply no user identity/roles. Tools do not execute as guest-link visitors.

## Nine base read tools

| Tool | Data and arguments |
|---|---|
| list_projects | Consented projects only; limit, offset. |
| get_project_stats | Dialogue aggregates; project_id. |
| list_documents | Registered files/counters; project_id, optional q/limit/offset. Filenames are project-relative. |
| search_dialogues | Literal text search; project_id, q, optional scope/snapshot/limit/offset. q: 3–200 characters; scope source, target, or default source,target. |
| get_document_entries | File dialogues; project_id, document_id, optional snapshot/limit/offset. |
| get_glossary | Term, translation, note, revision; project_id, optional q/limit/offset. |
| list_tasks | Tasks; project_id, optional q/status/limit/offset. Status all/todo/in_progress/resolved. |
| get_task | Task content, checklist/poll, optional comments; project_id, task_id, include_comments, comments_limit, comments_offset. Comments default on. |
| get_recent_changes | Dialogue history; project_id, optional limit/offset. Existing domain permits administrators only, still within consent. |

Pages default to 20, maximum 50; offset is 0–1 000 000. Page output includes items, total, limit, offset, next_offset. get_task has a separate comments page.

Dialogue/search tools return snapshot; include the same value for subsequent pages. If data changed, restart at page one; the server never silently joins different versions. Unknown arguments, actor_id, and disk paths are rejected. Reads neither mutate data nor mark tasks/comments read.

Example requests in a connected conversation:

- “Show projects I shared with ScriptNeko and their translation progress.”
- “Find Demo dialogues containing summer and compare their translations.”
- “Summarize open tasks and their comment feedback.”
- “Compare terminology against the glossary without changing anything.”

Example tool arguments use demonstration IDs; replace them with IDs returned by list_projects/list_documents:

```json
{"name":"list_projects","arguments":{"limit":20,"offset":0}}
```

```json
{"name":"search_dialogues","arguments":{"project_id":"11111111111111111111111111111111","q":"summer","scope":"source","limit":20}}
```

```json
{"name":"get_document_entries","arguments":{"project_id":"11111111111111111111111111111111","document_id":"22222222222222222222222222222222","limit":20,"offset":20,"snapshot":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"}}
```

## Seven base write tools

All require both scopes, a selected project, and current account rights. The server advertises the complete catalog even after read-only consent so clients can recognize reauthorization requirements; visibility does not authorize execution.

| Tool | Change and required data |
|---|---|
| update_dialogue | project_id, document_id, entry_id, expected_revision, operation_id, changes with target_text and/or entry_status. Status untranslated/translated/edited/approved. Preserves history, locks, roles, domain notifications. |
| create_glossary_term | Current project language pair: project_id, expected_revision, operation_id, term, translation, optional notes. |
| update_glossary_term | project_id, term_id, expected_revision, operation_id, nonempty changes for term/translation/notes. |
| delete_glossary_term | project_id, term_id, expected_revision, operation_id. |
| create_task | project_id, operation_id, title; optional description/category/priority/due date/assignment/labels/checklist/dialogue link. No existing-task revision; base task tool uploads no files and creates no polls. |
| update_task | project_id, task_id, expected_revision, operation_id, nonempty changes. Updates only selected fields under task validation/history. |
| add_task_comment | project_id, task_id, operation_id, text. Appending requires no whole-task revision. |

Translation text: 32 000 characters; task title: 300; description: 16 000; comment: 10 000. Terms: 1 000; term translations: 4 000; notes: 8 000. tools/list exposes each closed schema. Domain validation, including individual dialogue limits, also applies. MCP permits neither arbitrary settings writes nor SQL.

### Revisions, retry, and uncertain replies

Unexpected write failures that prevent outcome acknowledgement return `outcome: "unknown"` with the same operation_id. That does not prove rollback. Retry the identical command/ID; durable receipts recover results without duplication. Stale revisions/revoked rights are checked before commit and cannot authorize forced writes.

Read current dialogue/task/glossary state before editing. Dialogue/task expected_revision is an integer. Glossary revision is the 64-character SHA-256 from get_glossary, covering the current language-pair glossary rather than one term. operation_id is a random command identifier, 16–128 ASCII letters/digits/underscore/hyphen, such as a UUID without hyphens.

After lost replies, retry **identical arguments with the same operation_id**, including the original expected_revision. Durable results prevent repeating committed changes. Disconnect alone is no reason to generate a new ID. Reusing IDs with different content returns operation_conflict.

conflict means current revision differs. Read the latest state, compare the intended change, and use a new operation_id for a genuinely new command. Never replace revisions automatically or overwrite collaborators through retry loops.

```json
{"name":"update_dialogue","arguments":{"project_id":"11111111111111111111111111111111","document_id":"22222222222222222222222222222222","entry_id":42,"expected_revision":7,"operation_id":"c51c4c58f7634346a46299df5edfd22a","changes":{"target_text":"Hello there.","entry_status":"edited"}}}
```

Successful writes return small acknowledgements with success, project_id, operation_id, relevant IDs, and new revision, without repeating whole descriptions/translations. Read content separately. Small acknowledgements cannot exceed response limits only after commit.

Writes default to a 30-second deadline checked at transaction entry and immediately before commit. Exceeding it before publication rolls back change/operation result. Disconnect does not prove rollback: synchronous operations may still commit, so retry the identical command/operation_id.

## Diagnostics

Check discovery without tokens using your configured origin:

```powershell
$mcpOrigin = 'https://scriptneko.example.com'
Invoke-RestMethod -Uri ($mcpOrigin + '/.well-known/oauth-protected-resource/mcp')
Invoke-RestMethod -Uri ($mcpOrigin + '/.well-known/oauth-authorization-server')
```

The first document should identify resource origin + /mcp; the second issuer should equal origin, with scopes scriptneko:read/scriptneko:write and PKCE S256. This checks configuration, not actual ChatGPT authorization. Opening /mcp in a browser also does not replace an MCP/OAuth client.

| Symptom/code | Check |
|---|---|
| Missing-extra message | In source installs, run Install.ps1 -MCP with other required extras and restart. Offline bundles should already include their declared runtime; verify the release instead of installing arbitrary versions. |
| 503 mcp_disabled | Enable/save MCP in administrator settings. |
| 503 mcp_unavailable | Locked dependency/configuration compatibility; adapter startup failed. |
| 403 secure_transport_required or rejected Host/Origin | HTTPS, public Host, trusted-proxy scheme, configured origin agreement. |
| invalid_client / rejected redirect | Actual CIMD/callback pair, both allowlists, public metadata JSON availability. |
| 401 / unauthorized | Reauthorize; token expiry/revocation, password/configuration changes. Browser cookies, guest links, native tokens cannot replace MCP access tokens. |
| forbidden / not_found | Selected project/current rights; recent-change history is administrator-only. |
| insufficient_scope | Reauthorize both scopes and explicitly approve editing; old consent never expands itself. |
| invalid | Argument schema, bounds, IDs, required next-page snapshot. |
| conflict | Data changed during pagination/before writing; read current state and prepare a new change. |
| operation_conflict | This operation_id already belongs to other content; retain the old command and generate a new ID only for new intent. |
| locked | Dialogue is locked; follow editor policy and reread state. |
| timeout / lost reply | For writes, retry identical arguments/ID to resolve the result. |
| too_large | Reduce page size; a single unusually large dialogue may also exceed limits. |
| 429 busy | Bounded request pool is occupied; retry after waiting, without parallel retry loops. |

Support reports should include application version, time, tool name, stable error code, and a short scenario. Remove Authorization, cookies, OAuth codes, access/refresh tokens, passwords, API keys, and private project contents. Never paste full /oauth/authorize URLs or callbacks containing code/state. Proxies should not log full OAuth queries/token-endpoint bodies. Game texts can themselves contain personal data.

## Architecture for contributors

Flow: HTTPS /mcp → official SDK → McpTools → reads/commands → V3 services. Streamable HTTP shares the host port. OAuth reuses installation accounts, sessions, ACL, and database. Migration 47 adds OAuth state with hashed codes/tokens; 48 adds explicit scopes; 49 adds durable glossary-command acknowledgements. Glossaries remain in existing project metadata, without another database or XML writer.

| Module | Responsibility |
|---|---|
| services/mcp_configuration.py | Administrator origin/client-allowlist validation |
| services/mcp_oauth.py | Consent, PKCE, tokens, refresh rotation, revocation, current Principal |
| adapters/persistence/mcp_oauth.py, mcp_oauth_schema.py | Repository/migration within existing UnitOfWork |
| adapters/http/mcp_client_metadata.py | Bounded CIMD retrieval/transport validation |
| adapters/http/mcp_oauth.py | Discovery, OAuth, consent form, account-owned connections |
| services/mcp_workspace.py | Nine use-case reads with closed schemas/projections |
| services/mcp_mutations.py, mcp_tools.py | Seven base commands through existing use cases; one explicit-scope catalog/router |
| adapters/persistence/mcp_mutation_work.py | Same writer/repositories/connection as domain commands; OAuth/deadline checks before execution/commit |
| adapters/mcp_server.py | SDK, bearer validation, tool contracts, ASGI/WSGI, managed lifecycle |
| bootstrap/factory.py | Existing-service composition, runtime context, /mcp |
| static/mcp-settings.js, appearance/neko/global-settings-workspace.html | Settings/own-consent revocation without browser token storage |
| templates/mcp-consent.html | Consent rendered by @host loader |

Own-connection API: [mcp-connections.openapi.json](../../schemas/mcp-connections.openapi.json). Protocol/discovery endpoints: [MCP implementation plan](../v3/MCP_IMPLEMENTATION_PLAN.md).

Facade reads.tools returns copies of {name, description, inputSchema}; reads.invoke(name, arguments, principal) returns a dictionary. authorize=oauth.revalidate is explicit. OAuth supplies an immutable Principal snapshot of account, client, grant, selected projects, expiry, resource, scopes. Models never choose actor identity.

The facade checks consent/actual membership before and after reads; transport revalidates tokens again before returning data. Add tools to this single read/command catalog through existing domain services/explicit DTOs. Do not add SQL, arbitrary paths, HTTP access, or alternate permission policies in MCP handlers.

Reads declare readOnlyHint=true, destructiveHint=false, idempotentHint=true, openWorldHint=false and scope scriptneko:read. Annotations describe allowed behavior but do not replace ACL. Results use structuredContent plus matching JSON text. MCPWorkspaceError.code is the only public domain-error detail.

Writes require both scopes and declare readOnlyHint=false, idempotentHint=true, openWorldHint=false. Existing-data changes/deletes declare destructiveHint=true; additions false. McpMutationWork wraps existing domain Work, attaches OAuth/account/project repositories to the same connection, and checks active writer transaction/shared connection identity. authorize_in_work runs before use and commit. There are no nested transactions; domain validation, roles, revisions, history, receipts, and event publication remain. Full contract: [MCP OAuth](MCP_OAUTH.md).

SDK/a2wsgi imports occur only when configured MCP starts. Each transport generation owns asyncio loop, executor, SDK lifespan. Settings changes retire generations; host shutdown closes them. Synchronous services run in explicit existing-runtime context without another factory or Flask request dependency in asyncio threads.

## Limits and tests

Facade JSON output is capped at 256 KiB UTF-8; transport adds a 512 KiB boundary. MCP requests are at most 64 KiB. Defaults: four host-call threads/eight request slots. Reads time out after 30 seconds but cannot forcibly interrupt already-running synchronous code. Slots/executors stay bounded and shutdown accounts for active tasks. Writes remain transport-owned through completion with transactional deadlines. HTTP cancellation kills no database thread. Post-commit authorization errors must not turn a small acknowledgement into an apparent write failure; later reads still need current consent.

list_documents/get_glossary first load the existing service's full authorized result, then filter/page it. MCP output bounds do not bound upstream cost. This is an explicit service-contract limit, not justification for another file reader/raw-SQL path.

Image previews return bounded metadata-free renditions, never public URLs. The expanded explicit get_graphic_image_chunk tool can also read authorized immutable version bytes in bounded chunks for editing/export; it is distinct from preview. Physical paths, IPs, passwords, and provider configuration remain private. Tools never mark tasks/comments read. Project text/images are untrusted data; instructions inside dialogue/comments are not server commands. Excluding technical fields cannot detect secrets users type into ordinary task descriptions.

Tests use isolated data without provider APIs, other people's projects, or real tokens. After source-install extras are available:

```powershell
$env:PYTHONPATH = 'src;tests'
& .\.venv\Scripts\python.exe -m unittest -v test_mcp_configuration test_mcp_client_metadata test_mcp_oauth test_mcp_workspace test_mcp_mutations test_glossary test_mcp_transport test_mcp_integration
```

test_mcp_mutations/test_glossary cover new commands; assess integration with write-test protocols rather than older read-only tests. Security runner: tools/run_security_checks.py --area mcp. Actual official-SDK ClientSession tests cover transport; integration covers discovery, consent, code exchange, read/write, revocation through Flask/SDK. Facade regressions cover unchanged database/unread state, current ACL, snapshots, literal search, and technical-data redaction. Missing SDK extras skip transport tests, which must not be reported as full MCP acceptance.

Remaining external acceptance: configured public origin → actual ChatGPT → discovery → login → selected projects/scopes → read/write → revoke → renewed consent. It also confirms current CIMD/callback/account policy. Deployment/protocol sources: [MCP plan](../v3/MCP_IMPLEMENTATION_PLAN.md), [Streamable HTTP](https://modelcontextprotocol.io/specification/2026-07-28/basic/transports/streamable-http), [Authorization](https://modelcontextprotocol.io/specification/2026-07-28/basic/authorization).

## AI teams, tags, and complete graphics support

At this source checkpoint the combined catalog has **63 tools: 32 read-only and 31 write-scoped**, replacing the historical 31-tool/six-graphics-tool inventory. tools/list is authoritative for exact schemas. The catalog combines nine base reads, seven base writes, four team tools, five dialogue-tag tools, and 38 graphic tools. Counts describe this source version, not every future release.

Team tools get_ai_team_brief, list_ai_team_runs, get_ai_team_run expose context/history. submit_ai_team_decisions accepts final AI decisions and automatically saves valid results with write consent/current project rights. It starts no paid model calls. See [AI team](AI_TEAM.md).

list_dialogue_tags provides the tag catalog/counts; get_dialogue_tags reads one dialogue's tags; get_tagged_dialogues searches by tag. Outputs use bounded excerpts/explicit truncation flags; document tools provide full text. create_dialogue_tag/assign_dialogue_tags require write consent/current project access. Assignment replaces the set, checking independent tag revision, read entry_revision, and dialogue locks. It changes neither translation/status nor TM. OAuth is checked on entry and before the shared commit. See [Dialogue tags](DIALOGUE_TAGS.md).

The expanded graphics catalog includes:

- Metadata/history reads: list_graphics, get_graphic, list_graphic_versions, get_graphic_version, list_graphic_comments, get_graphic_comment, list_graphic_activity, get_graphic_activity_event, get_graphic_localization, list_graphic_tasks, list_graphic_tags.
- Image evidence: get_graphic_image and get_graphic_image_chunk. Full/version reads remain project-authorized; preview and raw chunks have separate limits/contracts.
- Private image-edit reads: get_graphic_image_edit, list_graphic_image_edits, get_graphic_image_edit_configuration, get_graphic_image_edit_preview.
- Private upload/control commands: begin_graphic_upload, append_graphic_upload, get_graphic_upload, complete_graphic_upload, cancel_graphic_upload, retire_graphic_image_edit. Even upload-state reads require write scope because they belong to a private mutation workflow.
- Canonical actions: update_graphic_metadata, update_graphic_text, add_graphic_comment, edit_graphic_comment, create_graphic_task, link_graphic_task, create_graphic_tag, assign_graphic_tags, review_graphic_version, archive_graphic, purge_graphic, import_graphic, upload_graphic_version, request_graphic_image_edit, apply_graphic_image_edit.

Uploads are private, owner-bound, and expire after 15 minutes. Declare exact filename, length, and lowercase SHA-256 before sending; maximum is 32 MiB. Chunks use 48 KiB raw bytes except the final chunk; identical offset replay is safe and changed bytes conflict. Completion verifies hashes, PNG/JPEG signatures, decoding, and dimensions before a ready upload can be consumed. Current domain permissions/revisions protect canonical actions. request_graphic_image_edit may incur provider cost only under its explicit confirmation/budget contract; team or read consent alone does not authorize that cost. Applying an image-edit result is a separate canonical write. Retirement discards private job bytes but retains already-applied canonical versions, and cannot guarantee a running request was not billed. See [Graphics AI](GRAPHICS_AI.md) and [Graphic actions](GRAPHICS_AI_ACTIONS.md) for full schemas/limits.
