# ScriptNeko plugins — API 2 / SDK 2.21

This contract is for ScriptNeko extension authors and AI agents, not Codex plugins or browser extensions. Start with the [public SDK](development/PLUGIN_SDK.md), [Workbench](../examples/plugins/workbench/README.md), [author walkthrough](development/AUTHOR_WALKTHROUGH.md) and [new game-plugin standard](development/NEW_GAME_PLUGIN_STANDARD.md). [Administration](development/PLUGIN_ADMINISTRATION.md) defines revisions, conflicts, retries and lifecycle; settings writes require `revision`, `operation_id`, `values`. [Host API v1](development/HOST_API_V1.md) explains HTTP migration. [Localization](development/PLUGIN_LOCALIZATION.md) covers settings labels and panels.

[Project enrichment](development/PROJECT_ENRICHMENT.md) provides previews and transactional catalog import. [VNDB Companion](../plugins/integrations/vndb/README.md) prepares game context, characters, images and glossary; it is not an AI provider.

## Native assets and historical implementations

[Game Asset API 1](development/GAME_ASSET_PLUGINS.md) defines archives, image codecs and recipes. Engine codecs and game-specific profiles are separate contracts. New plugins follow the [design standard](development/NEW_GAME_PLUGIN_STANDARD.md), independent implementation/provenance requirements and safe rebuild gates. A title or engine family alone does not establish support for another release.

The following are historical implementation records. Old plugin directories may have been archived/replaced; these references do not declare their code installed or approved for publication.

| Reference | Recorded scope and boundaries |
| --- | --- |
| [CatSystem2/ISLAND](v3/GAME_ASSETS_IMPLEMENTATION_PLAN.md) | INT, CST, HG3; declared recipe and verified native rebuild. |
| [AdvHD/WillPlus](v3/ADVHD_IMPLEMENTATION_PLAN.md) | ARC v2, WS2, PNG/PNAP; pinned If My Heart Had Wings files, scenario variant, encoding and image budgets. |
| [KiriKiri/KAGEX](v3/KIRIKIRI_IMPLEMENTATION_PLAN.md) | XP3, PSB3 SCN, PNG/JPEG, TLG5/6 and PIMG for the pinned Princess/Stray Cat Steam release; JPEG/publisher `.sig` restrictions remain explicit. |
| [Aokana/NekoNyan Unity](v3/AOKANA_IMPLEMENTATION_PLAN.md) | DAT, BS5, subtitles, selected text definitions, PNG/WebP for Steam 1.22 and patch order. This edition differs from BGI/Ethornell. |
| [Ren'Py 6](v3/RENPY_IMPLEMENTATION_PLAN.md) | RPA 2/3, native RPYC text and PNG/JPEG/WebP. Katawa Shoujo 6.16.5 separates English and an existing Polish pack. Pickle is inert data, never executed code/constructors. |
| [Ren'Py 7/8](v3/RENPY_MODERN_IMPLEMENTATION_PLAN.md) | Verified RPC2 in A Date with Death 8.2.1 and Our Life 7.3.5/8.3.7; both compiled slots and verified UI literals. |
| [Tyrano](development/TYRANO.md), [NScripter/Ponscripter](development/NSCRIPTER.md), [VN Maker](development/VNMAKER.md), [YU-RIS](development/YURIS.md) | Shared SDK with release-specific encoding/font boundaries; [implementation record](v3/NATIVE_ENGINE_IMPLEMENTATION_PLAN.md). |
| [Siglus](development/SIGLUS.md), [Artemis](development/ARTEMIS.md), [BGI](development/BGI.md), [LUCA](development/LUCA.md) | Separate versioned codecs/profiles, ordinary import and atomic export. Recipe determines version, active language slot and fonts; [second wave](v3/NATIVE_ENGINE_SECOND_WAVE_PLAN.md). |
| [minori/Haruoto](v3/MINORI_HARUOTO_IMPLEMENTATION_PLAN.md) | Older byte-negation PAZ, typed SC, PNG/L8 masks; English demo pins eight archives, not later encrypted PAZ. |
| [CVNS/Majipuri](v3/CVNS_MAJIPURI_IMPLEMENTATION_PLAN.md) | Trial CPZ1/PSS00/PNG/MSK0; appending translations updates proven references while preserving code addresses and other bytes. Wrapper roles bind structural facts and native text limits. |
| [Circus/true tears](v3/CIRCUS_TRUE_TEARS_IMPLEMENTATION_PLAN.md) | 38 MES, 353 CRXG, 473 paths; native controls/glyphs/names/buffers and checkpoint relocation; audio/index/fonts passthrough. |
| [SONORO/AideDemo](v3/SONORO_IMPLEMENTATION_PLAN.md) | Four scenes and closed grammar/UI domains in introduction demo r10; immutable language pair, 240 pairs/15 target slots; JA/EN voice references protected. Rebuild 2,474 native files/19 PNGs while preserving other languages/audio/fonts. |
| [Softpal/T-Script](v3/SOFTPAL_IMPLEMENTATION_PLAN.md) | 18 PAC Happy Summer trial; Sv20 read-text IDs, dependent PGD3 recalculation preserving unselected views, stable RGBA carrier, palette BMP/Gray8 TGA codecs. |
| [Silky/Azurite](v3/SILKY_AZURITE_IMPLEMENTATION_PLAN.md) | Shinsou Noise, Package API 2/seven ARC, explicit compression policy; MES/LIB identity/control/address preservation and CP932; AKB alpha/background/crop, technical masks readonly. |

SDK 2.12 added loose files/BMP and 4,096 sources; 2.13 atomic groups/strict JSON spans; 2.15 native RGB/RGBA16 PNG preserving untouched samples while editable views use RGBA8. SDK 2.21 allows 8,192 physical sources with unchanged 16 MiB metadata/16 GiB data limits. Profiles above 4,096 require `min_sdk: "2.21.0"`. Import, draft recovery, export and apply share this boundary. Patcher 1.4 permits 8,192 files total; custom extras remain limited to 4,096.

## Installation and management

**Settings → Plugins → Add plugins** accepts direct HTTPS JSON catalogs or local single-plugin ZIPs. Catalog preview does not download/execute all packages. Inspect the actual manifest, then explicitly **install disabled**; activation is separate. There is no automatic activation, ID overwrite, dependency installation or code hot reload. [Distribution](development/PLUGIN_DISTRIBUTION.md) defines private staging, limits, hashes and SSRF/path defenses.

For bundled source locations, see the [plugin directory map](en/development/plugin-sdk.md#find-a-bundled-plugin). Categories do not change plugin IDs or the root of a distributable ZIP.

Downloaded plugins live under the data directory's `plugins/`, separate from bundled plugins and `plugin_data/`. Both roots are discovered without ID replacement. Trusted manually maintained extensions may also use application `plugins/<id>/` while stopped. Restart after manifest/code changes; refresh pages after settings/activation changes. Review code: Python runs with server privileges, JavaScript with same-origin page privileges. This is a trusted extension model, not a sandbox. Install documented dependencies deliberately into the matching environment; the host does not run pip. Disabling blocks new calls; admitted calls may finish, then cleanup runs. Storage is namespaced with explicit settings/data migrations.

## Capabilities

| Capability | Integration |
| --- | --- |
| `translation` | Translator, editor AI, AI team, project chat and explicitly selected diagnostics. |
| `vision` | Validated images/per-model cost bounds; requires SDK 2.7 and translation. |
| `image_edit` | Pixel editing with separate models/limits and `register_image_editor`; SDK 2.8. |
| `hooks` | Pre-translation/pre-save validation and result observation. |
| `actions` | Custom operations through authorized host APIs. |
| `ui` | Dashboard/translator/editor panels, JS and CSS. |
| `auth_challenge` | CAPTCHA for account/guest-password sign-in. |
| `formats` | Named recipe/import/export parse/render adapter. |

Capabilities can be combined. Add providers/panels without replacing host internals. Propose a versioned extension for missing events; never replace private functions, routes or globals.

## Package structure

```text
plugins/my_provider/
  plugin.json
  plugin.py
  transport.py       # optional: from .transport import ...
  panel.js           # optional UI
  panel.css
  README.md
```

```json
{
  "id": "my_provider",
  "name": "My Provider",
  "version": "1.0.0",
  "api_version": 2,
  "entrypoint": "plugin.py",
  "enabled_by_default": false,
  "capabilities": ["translation"],
  "settings": {
    "api_key": {"type": "secret", "label": "API key", "default": ""},
    "model": {"type": "string", "label": "Model", "default": "model-id"}
  }
}
```

ID matches the directory: lowercase ASCII letter, then lowercase letters/digits/`_`/`-`, at most 64 characters. Paths are local/package-relative. Escaping paths, missing files or unsupported APIs exclude the plugin with diagnostics. Do not reuse IDs. `version` is the plugin release; `api_version` is the host contract. There is no inter-plugin dependency resolver. Optional `priority` orders default providers, lower first, only without an explicit saved preference.

## Python registration

The host imports a separate package and calls `setup(context)` once. Registration is transactional: setup failure removes partial hooks/actions/imports and runs registered cleanup. Loading is lazy on activation/use, not manifest inspection. Register cleanup before allocating resources. Do not start import-time threads/services/connections: the host cannot clean resources before receiving their callback.

```python
from scriptneko.sdk import TranslationResponse, PluginError

def generate(request, settings):
    # Implement actual API transport with request.timeout.
    # Protocol demonstration only; not real translation:
    text = "\n".join(line.split("::", 1)[0] + "::Example result"
                     for line in request.user.splitlines())
    return TranslationResponse(text=text, tokens=0)

def setup(context):
    context.register_provider(generate)
```

The fake only demonstrates line output. Real providers forward `request.system`/`request.user` unchanged; team/chat may require JSON. Do not rewrite their input/results into translation lines. `generate` is synchronous with no shared mutable request state. Batches run concurrently. Settings contain only this plugin's configuration/secrets, not full server config; treat them as read-only.

`TranslationRequest` is frozen:

| Field | Meaning |
| --- | --- |
| `system` | Host instructions: technical/project/final-format layers for translation, separate JSON contracts for review/chat. |
| `user` | Translation rows `id::SPEAKER_MALE/SPEAKER_FEMALE/NEUTRAL_CONTEXT::text`; review/context/chat use structured JSON. |
| `project_id` | Durable catalog ID, never folder/empty ID. Synthetic installation diagnostics use `None` without project services. |
| `file_key` | Relative file or marker `EDITOR_AI`, `LIVE_TEST`, `AI_TEAM`, `AI_ASSISTANT`, `SUPPORT_DIAGNOSTIC`. |
| `batch_id` | Batch/exchange/attempt ID, not write authority. |
| `surface` | `translator`, `editor`, `ai_team`, `ai_assistant`, `support_diagnostics`; descriptive, not a permission. |
| `timeout` | Network timeout in seconds. |
| `attempt` | Zero-based attempt, for example for key rotation. |
| `source_locale`, `target_locale` | Validated project or fixed synthetic-test pair; never silently replace it. |
| `actor_id` | Host-established initiator, possibly `None` without an account context. |
| `max_output_tokens` | Positive total-output host cap, or `None` if unset. AI chat always supplies it. |

Declare enforced caps with `context.register_provider(generate, output_token_limit=True)` and `min_sdk: "2.6.0"`. Forward the smaller positive saved/request cap; saved 0 or absence never disables the host cap. Include reasoning tokens. Disable internal transport retries: the host reserves/records every paid attempt. Undeclared providers can translate files but are excluded from AI chat; constrained calls stop before callback. Do not claim limits your transport cannot enforce.

Bundled transports map to OpenAI Responses `max_output_tokens`, DeepSeek Chat Completions `max_tokens`, Gemini GenerateContent `max_output_tokens`. The recorded documentation check was 12 October 2026; verify selected-model behavior when changing transports. References: [OpenAI](https://developers.openai.com/api/docs/guides/reasoning), [DeepSeek](https://api-docs.deepseek.com/api/create-chat-completion/), [Gemini](https://ai.google.dev/gemini-api/docs/generate-content/thinking#token-limits-and-max_output_tokens). Local budgets constrain app calls, not arbitrary trusted code or provider billing.

Return unchanged model text in `TranslationResponse(text, tokens=0)` and nonnegative integer usage when reported. Zero means unreported usage, not zero cost. The host selects parsing:

| Feature | Result |
| --- | --- |
| File/editor/preview/test translation, translator role, synthetic diagnostics | One nonempty `id::translation` per input ID. Missing/duplicate/foreign IDs reject the entire batch. |
| Team proofreading/context | Complete JSON array with `entry_id`, `target_text`, `rationale`, `issues`, `verdict`, matching frozen input IDs. |
| Project chat | Assistant-contract JSON with answer/optional proposals or bounded first read. Provider never executes model-returned commands. |

Keep tags, IDs and framing; accept no partial batch and add no independent model tools. Host validates before extracting editor suggestions. See [team](development/AI_TEAM.md), [assistant](development/AI_ASSISTANT.md), [diagnostics](development/SUPPORT_DIAGNOSTICS.md). Translation plugins share one registry. Roles define tasks/formats, not hardcoded models.

`PluginError` retains `retryable`, optional `code`/`uncertain`. Only classified `rate_limit`/`unavailable` automatically retry. `network`/`timeout` mean uncertain outcome and require a renewed-cost decision. Exclude keys, headers, raw requests and private responses from errors. Unexpected exceptions become generic failures; host logs omit their text.

Translator Job/Batch/Attempt uses durable backoff and retry limit 0–5. Interactive tests/editor calls use the same classification without file jobs. Never multiply attempts internally. 401/403 are configuration errors; 429/503 support classified retries; other 5xx need deliberate handling. Every call has a finite timeout. [Jobs](development/JOBS.md). Default JSON logs omit prompts/responses; administrators may explicitly inspect retained job results. Never log secrets. Gemini uses `google-genai`; HTTP providers use `requests`. Saved model names remain configurable, not availability guarantees.

## Settings and migration

Types: `string`, `secret`, `secret_list`, `boolean`, `integer`, `number`. Fields have `label`, `default`, optional numeric `min`/`max`. Manifests generate UI; secret lists use one key per line. Local configuration stores secrets without host encryption; the panel only returns whether set.

```json
{
  "PLUGINS": {
    "my_provider": {
      "enabled": true,
      "settings": {"model": "model-id", "api_key": "..."}
    }
  },
  "DEFAULT_TRANSLATION_PROVIDER": "my_provider"
}
```

Blank UI secrets mean retain. Explicit removal plus save writes empty. API omission preserves; empty string/list clears. Publication is atomic. Read only `PLUGINS[id].settings` with manifest defaults; `legacy_key` is forbidden. One-time migration moves historical root keys, preserves explicit empty values and removes old fields. Saved project provider IDs remain valid. Use `settings_version` and pure `context.migrate_settings`, never parallel root-config reads. [Schema/recovery](development/CONFIGURATION_SCHEMA.md). Missing/disabled project providers fail explicitly; never silently reroute data. Defaults do not rewrite explicit project selections; projects without the old engine field use the default.

## Backend hooks

```python
def validate(event, settings):
    if settings.get('block_empty') and not event['text'].strip():
        raise PluginError('Translation must not be empty.')

def setup(context):
    context.on('editor.before_save', validate)
```

| Event | Payload |
| --- | --- |
| `translation.before` | `project_id`, `file_key`, `surface`, `provider`, `batch`, `batch_id`. |
| `translation.after` | Same plus `translations` (ID→text). |
| `editor.before_save` | `project_id`, `entry_id`, `source`, `text`, `user_id`, `document_id`, `surface`, `changes`, `expected_revision`, `operation_id`. |
| `editor.after_save` | After commit: identity/content plus `changes`, `surface`, `operation_id`, `event_id`, `revision`, full `entry`. |

Callbacks receive payload/settings copies. Mutation cannot change host data. Before-hook PluginError or unexpected validation error blocks the operation; after-hook failure is recorded without rollback. Hooks are synchronous, ordered by plugin ID then registration.

All EditService writes (web/native/review/bulk/copy/AI/import) share hooks. Validators run inside SQLite: no host writes/external effects. After observers run outside the transaction and may receive repeated event IDs. The host persists outcomes per receiver in groups of up to 25 events; a crash before group persistence may repeat successful callbacks. Deduplicate your effects by `event_id`; callback return is not durable acknowledgement. Plugin failures do not block export/editor refresh. Validators must be fast/pure. There is no exactly-once guarantee or arbitrary-SQL interception; plugins must not write private tables. `translation.after` means a valid response, not committed disk output.

## Project actions

Declare capability `actions` and:

```json
"actions": [{"id": "inspect", "access": "project", "label": "Inspect"}]
```

Required `access`: project means signed-in member; admin means administrator with project validation. Unauthenticated guests cannot call actions; providing UI grants no permission.

```python
def inspect(context, payload, settings):
    # Validate user-controlled payload fields.
    return {'project_id': context.project_id, 'characters': len(payload.get('text', ''))}

def setup(context):
    context.register_action('inspect', inspect)
```

ActionContext contains `project_id` (or None globally), `user_id`, `is_admin`, `server_port`. Payload is a JSON object validated by the plugin. Results must be JSON-serializable without NaN/Infinity/Python objects. Routes:

- `POST /api/v1/projects/<project_id>/plugins/<plugin_id>/actions/<action_id>`.
- Global: `POST /api/v1/plugins/<plugin_id>/actions/<action_id>`.

Body: `{"payload":{...}}`; project comes from URL. Response: `{"success":true,"result":...}`. Old routes have no alias. Host checks login, activation, role and project access. Plugins must verify additional record IDs belong to context.project_id; never trust payload paths/IDs.

## JavaScript UI

```json
"ui": {
  "editor": {"js": ["panel.js"], "css": ["panel.css"]},
  "translator": {"js": ["panel.js"]},
  "dashboard": {"js": ["dashboard.js"]}
}
```

Requires ui. Only declared assets are public, never Python/manifests/config. Assets are public code like static: no secrets. Administration requires an admin session.

```javascript
ScriptNeko.register('my_provider', host => {
  const panel = host.mount('Tool name');
  const output = document.createElement('p');
  panel.append(output);
  host.on('editor:translation-input', ({text}) => {
    output.textContent = `Characters: ${text.length}`;
  });
});
```

`ScriptNeko.apiVersion === 2`; current `sdkVersion === "2.21.0"`. Register once. Surface is dashboard/translator/editor; dashboard projectId is null. mount returns panel body; on returns listener removal; action returns a promise for current-project action. Dashboard project actions require explicit selection/API call.

JS setup is synchronous and may return synchronous cleanup or use host.onDispose. Register timers/listeners/resources outside mounted panels too. Setup failure removes SDK panels/listeners and permits re-registration. dispose cleans the current page, not server settings. Cleanup is idempotent and isolates failures. Navigation cleans panels; bfcache retains them. Page close cannot guarantee persistence.

Listeners receive independent payload copies and may return promises; errors are isolated. Methods reject after disposal; pending fetch waiting is aborted. This **does not undo server actions** or guarantee cancellation. Provider metadata is read-only. [Type declarations](plugin-sdk.d.ts).

Events: editor:translation-input (text, projectId) after typing; editor:file-selected (name) after selection. scriptneko:ready means initialization; asynchronously loaded plugins should register rather than wait for an already-fired event. Input is not save acknowledgement. Use createElement/textContent, not user text interpolated into innerHTML. Scope CSS, verify 320 px/tablet/desktop, keyboard, long text, light/dark and focus. Do not replace globals/save handlers.

## Examples and author checks

Disabled-by-default `plugins/tools/example_quality/` contains manifest, panels, project action and optional tag validation. Complete example: Workbench above.

```text
python tests/test_plugins.py
python tests/test_provider_plugins.py
python tests/test_plugin_app.py
python tests/plugin_preview.py
```

Preview is loopback port 20135 with in-memory configuration and test account. Never expose fixtures publicly or use them as production entrypoints.

For new plugins: read SDK/examples; define ID/capabilities/inputs/permissions; implement in its own directory; default disabled; declare rather than hardcode secrets; preserve protocol/prompts/timeouts/thread safety; validate payload/project ownership; use UI SDK; document dependencies, configuration, limits, uninstall and transmitted data; test offline adverse/permission cases without production keys or real translation writes; check responsive UI. Never claim sandboxing or unsupported global hooks.

## Providers and configuration location

[DeepSeek](../plugins/ai/deepseek/README.md), [OpenAI](../plugins/ai/openai/README.md), [Gemini](../plugins/ai/gemini/README.md) own transport/response handling, manifests, README and requirements. Host context/ID verification is shared. Generated fields include temperature/output cap, optional DeepSeek key rotation, Gemini cap and OpenAI temperature transmission. Models differ in accepted parameters. required: true requires nonempty fields; number permits fractions, integer does not.

Translation-capable plugins appear in **Global Settings → Translation → AI providers**, beside default provider and prompt/parameter sections. Other integrations use Plugins; capability determines placement. Every plugin has one form/save owner. Tab changes retain drafts/pending commands. `/plugins/` redirects to `/#plugins`. Both categories inherit light/dark. [Settings organization](v3/GLOBAL_SETTINGS_ORGANIZATION.md).

## CAPTCHA, services and global actions

Cloudflare is split into [Turnstile](../plugins/integrations/cloudflare_turnstile/README.md) and [Quick Tunnel](../plugins/integrations/cloudflare_quick_tunnel/README.md). One-time migration retains credentials. Bundled defaults may enable them, but CAPTCHA without keys is inactive and a tunnel requires explicit start.

- auth_challenge permits context.register_challenge(render, verify). Render returns trusted widget HTML without secrets; verify must return exactly True. Every active verifier runs on account/guest-password login; load/callback errors block entry. Widget field is challenge_<plugin_id>; guest requests send challenge_tokens and emit scriptneko:challenge-reset after rejection.
- context.validate_settings(callback) receives merged settings/enabled before save; PluginError rejects the entire change. No network/side effects.
- context.on_shutdown(callback) registers one no-argument idempotent cleanup on disable/host stop/restart. Forced OS termination cannot guarantee it.
- scope global requires access admin, no project. Other actions default to project scope. ActionContext.server_port is the running port; global project_id is None. Actions may run concurrently; configuration has a per-plugin lock, cleanup waits for active calls, and plugins serialize their resources.
- Cards render global actions. Results may include message/status/error/url (HTTPS only). status_action names a declared readonly global action polled every two seconds while the tab is visible; it must not mutate.
- Manifest description is plain text.

Quick Tunnel may download pinned official cloudflared on first explicit start if missing under plugin_data/cloudflare_quick_tunnel; SHA-256 is checked even for cache. This is separate from ordinary startup/plugin package installation. See its README. Tests: test_cloudflare_plugins.py and test_plugin_app.py.

## Manifest validation and compatibility

[JSON Schema 2020-12](../schemas/plugin-v2.schema.json) is authoritative. Optional `$schema:../../schemas/plugin-v2.schema.json` supplies editor hints; host uses the same jsonschema contract without fetching manifest-provided URLs.

Reject unknown fields/typos, duplicate JSON properties/action IDs/capabilities/assets, invalid types/ranges, NaN/Infinity, missing files and undeclared UI/action capabilities. status_action must name a declared global action. Use x-... for nonexecuted custom metadata. Plugin version is major.minor.patch with optional prerelease/build. Boolean/integer/number require explicit defaults; missing secrets mean empty string/list. Defaults match type/range. Supply secrets through admin configuration, never manifests.

API 2 can add optional features without changing existing signatures/semantics. Incompatible changes require a new major API, migration guide and acceptance/rejection tests. Unsupported versions are rejected, not partially run. Stricter validation may exclude invalid manifests previously accepted accidentally; validate third-party packages before upgrading.

## Lifecycle and concurrency

- Python setup/callbacks are synchronous. Async/generators and ordinary functions returning coroutines are rejected.
- Managers use separate import namespaces. Use relative imports, not generated private host names.
- Providers/hooks may run concurrently; request state is local, shared state protected, settings copied.
- Settings/start/setup use the plugin lock. Validators are pure and do not call other plugins. Merge uses latest config; global lock only covers short publication so other plugin changes survive.
- Disable rejects new calls, including those with stale config. Admitted calls finish before cleanup. No forced thread kill/rollback. Re-enable waits; cleanup is bounded/idempotent.
- Ordinary disable retains imports. Re-enable does not repeat setup; use on_start or lazy service startup, and allow reuse after cleanup. Code changes require restart.
- Cleanup failure neither blocks other cleanup nor re-enables the plugin. Config commits with warnings; another disable save retries cleanup. Initialization failure requires restart.
- After failures isolate observers; before failures block writes. No exactly-once or global SQL validation guarantee.

Private manager.records, PluginContext.provider/hooks/actions are not APIs. Public surfaces are SDK registration/host services, request/response/action objects and browser SDK. Removed plugin_api imports become scriptneko.sdk; manifests require API 2. [Migration](development/PLUGIN_SDK.md#author-migration-from-api-10). Capabilities describe integration, not sandbox permissions. Services assume one process.

Panels/settings/actions/assets bind to each application's manager. Removed plugin_manager.manager was private. Supplied SDK context remains the only plugin entry; no manifest bump is needed for internal manager ownership. Multiple processes require service/config coordination; never run independent production managers for one tunnel.

## HTTP and diagnostics

POST needs application/json, top-level object, matching Origin when present and no cross-site Sec-Fetch-Site. text/plain/urlencoded bodies are rejected. Session/role authorization remains mandatory; Origin/Fetch Metadata do not replace it.

Errors from matched plugin endpoints `/api/v1/...` return `{"success":false,"error":"..."}` with 400/401/403/404/415/500. SDK checks Content-Type, avoiding JSON parsing of login HTML. Deferred/failed cleanup can return success with warnings because config committed. Never retry a mutation after network failure without idempotency.

PluginError is public: no keys/headers/raw provider bodies. Unexpected exceptions get safe messages. Host logs identify plugin/type/file/line/function, not exception text, locals or potentially secret-bearing code lines.

## Maintainer tools

PluginContext.data_dir is optional Path (None in standalone tools), installation/plugin-scoped and separate from code. Initialization creates versioned `state.sqlite3`. Use host.storage for JSON; data_dir remains for special resources such as cloudflared. Writes are not sandboxed. Do not import app.py/manager internals. [Bootstrap](development/BOOTSTRAP.md).

Browser mutations require session CSRF. SDK uses an explicit same-origin client; request-security.js initializes it without replacing fetch. Custom clients pass X-CSRF-Token from meta csrf-token. Never disable protection in tests. Project actions need membership/admin, not guest unlock. [Access policy](development/ACCESS_POLICY.md).

```text
python -m pip install -r requirements.txt
python tools/check_plugins.py
python tools/check_plugins.py --root /path/to/plugin-collection
python tools/check_plugins.py --load
python -m unittest discover -s tests -p "test*plugin*.py" -v
node --test tests/test_plugin_sdk.cjs
```

Default checking imports no entrypoints, executes no setup, accesses no database/provider API. --load explicitly executes trusted setup/cleanup/migrations in temporary data/config, not providers/actions/on_start/verifiers. Exit 0 means success, 1 means manifest/setup/cleanup failure. Pin dependency versions consistently across requirements, manifest dependencies and host lock.

Instances import under different temporary names. Never persist those names in cache/serialized data. Plugin Numba kernels should use `@njit(cache=False)`; disk cache can retain an earlier generated module name and fail after restart with ModuleNotFoundError. In-memory compilation/cache still work per instance. Test generated-data read/write in two fresh processes with distinct module names and shared cache without the previous module.

Before release test valid/adverse payloads, permission denial, disabled calls, setup failure, concurrency, cleanup errors, secret redaction, malformed responses, UI disposal and mobile/dark/focus. Host API changes require regression tests plus guide/SDK-declaration updates.
