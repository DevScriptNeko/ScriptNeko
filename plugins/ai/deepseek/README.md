# DeepSeek — SDK API 2 provider plugin

This is a working provider implementation, not a template. `plugin.py` registers a callback through `setup(context)`, sends an API request and returns `TranslationResponse`. `plugin.json` describes settings so the host can generate its panel automatically.

Chat Completions transport, optional key rotation between attempts, and detection of truncation, filtering and resource exhaustion. It does not use the OpenAI SDK.

Version 1.3.1 uses the provider's [JSON Output mode](https://api-docs.deepseek.com/guides/json_mode/)
for project assistant calls. Ordinary file translation keeps its existing output
format. Host schema, revision, permission and approval checks still validate
every proposed change; JSON mode does not authorize a write. Saved settings and
credentials are unchanged.

## Installation and configuration

The offline product bundles this plugin's runtime dependencies. Configure its
key/model and activation in **Global Settings → Translation → AI providers**.
For a source installation only, install the matching environment/extras or
`python -m pip install -r plugins/ai/deepseek/requirements.txt`. Restart after code
or dependency changes. The host never installs packages automatically.
Saved model names remain configurable; availability depends on the provider
account and is not guaranteed by the shipped default.

| Setting | Type | Default |
| --- | --- | --- |
| `api_key` | secret_list | `[]` |
| `model` | string | `deepseek-flash` |
| `temperature` | number | `1.3` |
| `max_output_tokens` | integer | `0` |
| `rotate_keys` | boolean | `True` |
| `thinking_enabled` | boolean | `False` |

The shipped manifest defaults to `deepseek-flash`; this is a saved-configuration
default, not a live model-availability check. Updates neither replace existing
model settings nor redirect requests to another model automatically.

Thinking mode is sent explicitly as `thinking.type`: default
`disabled`, or `enabled` when switched on. In thinking mode the plugin omits
unsupported temperature; it reads translation only from
`content`, excluding `reasoning_content`.
[Mode specification](https://api-docs.deepseek.com/guides/thinking_mode/)
and [current models](https://api-docs.deepseek.com/quick_start/pricing/).

The plugin validates configured output limits from 0 to 393216. Zero omits the
saved limit; a positive host request cap still applies (for example in project
chat). Without a host cap, omission leaves the effective default to the provider.
A positive saved limit is reduced to any smaller host request cap. The provider
can enforce a smaller limit for the selected model; consult its
[Chat Completions contract](https://api-docs.deepseek.com/api/create-chat-completion/).

Plugin version 1.2.0 / settings version 1 preserves saved model, secrets and valid budgets. An old limit above 393216 stops migration/dispatch and is not lowered automatically. Disable the plugin, save valid `max_output_tokens` in the same settings panel, restart the server and enable it again. Invalid configuration remains for correction. Historical snapshots/results are not rewritten; old-version pending jobs require existing implementation-change reconciliation.

Settings come only from `PLUGINS[id].settings`. The one-time [configuration migration](../../../docs/development/CONFIGURATION_SCHEMA.md) moves/removes old keys. An empty secret field preserves the key; use the separate removal button to delete it.

## Responsibilities

The plugin owns HTTP authorization, model parameters, timeout, transport closure, response interpretation and safe errors. It stores no global session/request state. The host prepares prompt/glossary/context, verifies identifier completeness and manages retry/writes. The same callback serves translator and editor AI.

`PluginError.retryable` distinguishes transient failures from rejection/invalid configuration. Incomplete responses are not accepted as translations. Secrets and raw HTTP error content do not enter plugin messages.

## Data, disabling and tests

The plugin sends the provider the prompt/text supplied by the host, including attached project context. It is trusted Python code with process permissions, without a sandbox. Disabling blocks new calls; existing calls may finish. Removing its directory requires restart. Projects using a disabled/removed provider must select an available one; no silent substitution occurs.

Offline tests: `python tests/test_provider_plugins.py` and `python tests/test_plugins.py`. They use no production keys. Real-API tests require a separate deliberate run and may incur costs.

[Host contract and AI instructions](../../../docs/PLUGINS.md) · [Provider API documentation](https://api-docs.deepseek.com/api/create-chat-completion/)

## Translation models

Choose a suggested model in **Global Settings → Translation → AI providers**, or type a model ID available to your account. The list is local. Saving a model does not run a translation. Existing model choices and token limits are preserved.

[Provider catalog](https://api-docs.deepseek.com/quick_start/pricing/) checked on 2026-12-18. Suggested IDs include `deepseek-flash`, `deepseek-v4-pro`.
