# GlobalSettings/v1 — installation settings and presets

Contract: [OpenAPI](../../schemas/global-settings.openapi.json), [ADR 0040](../adr/0040-conditional-global-settings.md). Owner: core/runtime. [Plugin SDK](PLUGIN_SDK.md) owns provider secrets; appearance has its own theme API.

## Public API

`GET /api/v1/settings/global` returns `values`, opaque `revision`, and `runtime`. `PATCH` accepts exactly `revision`, `operation_id`, and a nonempty partial `values` object. Both profiles require an active administrator/current session. PATCH requires CSRF and same origin. Responses use `Cache-Control: no-store`. Query parameters are unsupported.

| Field | Type / restriction |
|---|---|
| BATCH_SIZE | int 1–1000 |
| BATCH_DELAY | finite number 0–3600, seconds |
| MAX_RETRIES | int 0–20; zero is valid |
| TIMEOUT_SECONDS | int 1–3600 |
| max_parallel | int 1–32 |
| SERVER_PORT | int 1–65535 |
| technical_prompt | Unicode text, at most 100000 characters; empty is allowed |
| default_project_prompt | Unicode text, at most 100000 characters; empty is allowed |
| PROMPT_PRESETS | at most 100 objects with exactly id/name/prompt |
| MCP | validated complete integration configuration; see [MCP](MCP.md) |
| AI_CHAT_ENABLED | boolean; independent of MCP |
| AI_CHAT_DEFAULTS | exactly provider/model; see below |
| AI_CHAT_LIMITS | complete positive installation/account quota configuration; see [Assistant budgets](AI_ASSISTANT_ACCESS_AND_BUDGETS.md) |

Preset IDs: nonempty text up to 128 characters, unique within the list. Names: nonempty, at most 200 characters. Prompts: at most 100000 characters, possibly empty. IDs/content are not normalized. The resulting public object and patch must each fit 1 MiB canonical UTF-8 JSON; transport accepts at most 2 MiB. Booleans are not numbers. Unknown fields, NaN, and unpaired surrogates are rejected.

`AI_CHAT_DEFAULTS` contains public selection only, never credentials. `provider` is empty or a plugin ID matching `[a-z][a-z0-9_-]{0,63}`; `model` is at most 200 characters without control characters. A nonempty model requires a provider. An empty selection leaves the provider unselected. Actual availability/capability is checked by the assistant; selecting defaults does not execute a paid call. Installation quota validation requires the exact complete field set and prevents account defaults exceeding installation ceilings. Provider keys remain in provider settings.

Host-client example, without automatic retry:

```js
const base = await scriptNekoApi.request('/api/v1/settings/global');
const command = {
  revision: base.revision,
  operation_id: scriptNekoApi.operationId(),
  values: {MAX_RETRIES: 0}
};
const saved = await scriptNekoApi.request('/api/v1/settings/global', {
  method: 'PATCH', json: command
});
// Persist command before dispatch. After a lost ACK, retry THE SAME command.
// saved: success, operation_id, replayed, revision, values, runtime.
```

400 invalid contract; 401 session; 403 role/CSRF/origin; 409 stale revision or operation collision; 413 size; 503 unavailable/unreadable storage. Storage exceptions do not expose secrets. Never automatically retry 409 with a new revision: show the draft and offer explicit current-data loading. Transport failures/503 leave the outcome uncertain.

## Ownership and publication

`services/global_settings.py` validates commands, roles, and sessions. `SettingsStore` provides `read()` and `execute(actor_id, command)`; `adapters/global_settings_store.py` uses existing Config/RLock. Storage is internal; HTTP always passes through the service.

Revision covers public values and a random publication marker, preventing ABA even when the same values are accepted again. The last receipt contains actor, operation ID, command hash, and resulting revision. Receipt/data publish together in config.json: temporary file, flush/fsync, one os.replace, then in-memory replacement. There is no sidecar, second database write, or partially published receipt.

Identical retry of the last operation returns `replayed: true` without writing, including after restart. Reusing its identifier with another payload/actor returns 409. After a later settings change, old commands return 409 rather than undoing it. Only the last receipt is retained, not a full settings audit/history. Plugin/theme changes preserve receipts/revisions; public-field changes through Config.update are detected by content hash. Authors should use the service for public changes; direct Config.update is not a global-settings API.

PATCH locks SQLite BEGIN IMMEDIATE for current identity, then Config.RLock. Revocation/role changes and publication are ordered; the database remains unchanged. Do not call the service while holding Config's lock. Reads verify identity in a database snapshot. DataDirectoryLock protects one running installation; external config.json edits require restart. No event/outbox is emitted: consumers read settings while planning or in queue loops. This is not an atomic transaction with active jobs.

## Saved and effective values

This migration does not change existing engine ceilings. `runtime` shows process `server_port`, `restart_required` when saved/active ports differ, queue `max_parallel` capped at 16, `max_retries` at five, `batch_delay` at 300 seconds, `batch_timeout` at 300 seconds, and `dialogue_timeout` at 120 seconds. These project saved settings onto engine limits; they are not telemetry for already-started jobs. Retry/delay/batch/prompt/timeout settings freeze at planning; later saves do not recalculate active jobs. The queue reads concurrency live; changing its pool waits for current futures. `SERVER_PORT` needs restart; CLI/environment precedence may still override it. PATCH never restarts the process itself. Queue integration belongs to M05.

## Client and migration

Three core Neko forms share `static/global-settings.js`: General writes only `SERVER_PORT`; Translation → Parameters and instructions writes six AI fields; Translation → Presets writes only `PROMPT_PRESETS`. MCP and AI-chat settings have their own section controllers using the same service contract. Interface language is a separate browser preference, outside this API.

Each form has its own snapshot; reading the catalog in the wizard does not refresh the preset editor's revision. An acknowledged local save may update only a clean idle section with exactly the command's revision. Dirty sections retain their revision/CAS protection. New core writes are blocked while another section is writing or has an unacknowledged command because the server retains only the last receipt. Editing raw drafts remains available. Writes from other tabs/devices may conflict with 409. List values change only after a validated ACK matching command ID/content.

Before every PATCH, `scoped-draft-store.js` persists commands under `browser-scope.js` identity: exact installation plus host-provided account ID. Forms use distinct keys: `scriptneko:global-settings-general:v2:<JSON scope>`, `scriptneko:global-settings-translation:v1:<JSON scope>`, `scriptneko:global-settings-presets:v1:<JSON scope>`. Records are exactly `{version: 1, scope, records}` with `pending` and `draft`:

```json
{"pending":{"kind":"global-settings","section":"general","command":{"revision":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","operation_id":"settings-save-0001","values":{"SERVER_PORT":20136}},"editId":null},"draft":null}
```

`pending` may be null. Commands are frozen/complete for their form: general only `SERVER_PORT`; translation exactly `max_parallel/BATCH_SIZE/MAX_RETRIES/TIMEOUT_SECONDS/BATCH_DELAY/default_project_prompt`; presets only `PROMPT_PRESETS`. Validation covers section type, exact fields, numeric ranges, valid Unicode, text/UTF-8 bounds, unique preset IDs, and editId/list agreement.

`draft` separately stores raw general/translation texts or preset `{id, name, prompt, open}`. Newer text entered while waiting/retrying does not change the command and survives reload. After verified ACK, the journal clears only through successful storage; newer drafts remain. Further editing of a newly created preset retains its acknowledged ID so the next save edits rather than duplicates it.

Lost/malformed ACK and reload preserve revision, operation_id, and values. Retrying is explicit. Storage failures/concurrent record changes block transport; fresh reads do not overwrite those records. Known rejection, including conflict, also retains journal/new text until explicitly confirmed current-data loading. Corrupt, foreign, or unknown-format records block save/retry/reload replacement and remain untouched. Missing identity creates neither a shared guest nor undefined scope.

The form split has a one-time recovery path for `scriptneko:global-settings-general:v1:<JSON scope>` containing the former combined seven fields. Raw drafts move to their new owners. Unacknowledged commands remain unchanged and require explicit retry; other core writes stay blocked. The old journal clears only after verified ACK and durable retention of newer drafts, or explicit loading of current data while retaining recovered text. Unreadable data/storage failures block publication; operation evidence is not deleted. This is neither an API alias nor an alternative form: new operations use only the new split.

Historical unscoped `scriptneko-global-settings:<account>:<section>` keys are not read and remain unchanged. No automatic import/replay occurs. Manual recovery means copying text alone into current forms, without old revision/operation IDs. Forms without journals keep page-memory drafts through modal closing but not reload/navigation. Explicit reload cannot undo a write already accepted by the server. There is no cross-device realtime; CAS enforces freshness. Preset-list errors disable selection rather than pretending the list is empty or clearing project prompts.

Removed: `/get_config`, `/save_config`, and public_settings/validate_settings helpers, without aliases. Migrate custom clients and back up configuration before upgrading. No SQLite migration is required. Reading old configuration does not write it; the first successful PATCH adds GLOBAL_SETTINGS_STATE. Historical MYSQL_* and LOCK_TIMEOUT_SECONDS fields are unused by current runtime and outside this API; disk copies remain with other private fields. Invalid historical presets are not truncated: reads remain available, but writes require explicit collection repair. Corrupt receipts return 503 and require stopped-installation backup recovery. Downgrading to code that writes outside this contract loses revision/receipt guarantees.

Tests: `test_global_settings.py`, `test_global_settings_client.cjs`, `test_global_settings_ui.cjs`, and related security/plugin/self-account tests. Physical-phone, additional browser-engine, and power-loss acceptance remain separate. Module map/configuration boundaries: [V3 settings organization](../v3/GLOBAL_SETTINGS_ORGANIZATION.md).

## Two independent instruction layers

`technical_prompt` describes input/response format; `default_project_prompt` describes game, tone, and style. Project `prompt_mode=default` inherits the latter; `custom` uses literal project `prompt`. A preset only copies content into a custom-prompt draft; it is not an execution mode. The host always appends a noneditable contract for the actual language pair and validates the entire response. Invalid model output is rejected before saving.

Wizard/project-settings template lists always contain built-in **Default project prompt**, even with empty `PROMPT_PRESETS`. Its text comes from loaded `default_project_prompt`, not a separate hardcoded preset or an inserted user record. Loading copies it into the form. An empty default leaves the project inheriting. Read failures do not erase custom instructions. Controls distinguish `global:instructions` from `preset:<id>`, preventing unusual user IDs from replacing the default. These are UI values, not new API identifiers.

Config v3 migrates literal `system_message` once to `default_project_prompt`, removes that field, and adds technical instructions. The current API rejects the old field. Persisted job requests remain frozen.

### Language variables in instructions

Technical/project instructions may use exact tokens `[source_language]` and `[target_language]`. When constructing a new request, the host replaces them with the actual normalized language codes, such as `ja` / `de` or `zh-Hant` / `pt-BR`. Explicit preview language pairs override saved pairs; the same rule applies to preview prompt overrides.

Only those two tokens in resolved instructions are substituted. There are no expressions, Jinja, or alternate variable names. Dialogues, glossaries, character descriptions, and reference context stay literal. Saved prompts are unchanged; existing job-snapshot requests are not rendered again.
