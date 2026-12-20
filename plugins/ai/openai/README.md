# OpenAI — SDK API 2 provider plugin

This is a working provider implementation, not a template. `plugin.py` registers a callback through `setup(context)`, sends an API request and returns `TranslationResponse`. `plugin.json` describes settings so the host can generate its panel automatically.

Responses API transport with store=false, detecting refusals, incomplete responses and API errors. For GPT-6 the plugin leaves temperature unset so the provider can use its default reasoning effort. For other model IDs, disable send_temperature if the model rejects it.

For the project assistant only, version 1.3.1 requests Responses API JSON object
mode with `text.format.type=json_object`, following the
[official JSON mode documentation](https://developers.openai.com/api/docs/guides/structured-outputs).
Ordinary translation retains its line output format. The host still validates
the complete assistant protocol and rejects malformed or concatenated objects.

The shipped manifest defaults to `gpt-5.6-terra` for text and
`gpt-image-2.5-sunburst` for image edits. These are configurable application
defaults, not proof that a particular account can currently use those models.

## Installation and configuration

The offline product bundles this plugin's runtime dependencies. Configure its
key/model and activation in **Global Settings → Translation → AI providers**.
For a source installation only, install the matching environment/extras or
`python -m pip install -r plugins/ai/openai/requirements.txt`. Restart after code
or dependency changes. The host never installs packages automatically.
Saved model names remain configurable; availability depends on the provider
account and is not guaranteed by the shipped default.

| Setting | Type | Default |
| --- | --- | --- |
| `api_key` | secret | `` |
| `model` | string | `gpt-5.6-terra` |
| `image_model` | string | `gpt-image-2.5-sunburst` |
| `temperature` | number | `1.0` |
| `max_output_tokens` | integer | `0` |
| `send_temperature` | boolean | `True` |

A zero saved limit omits that setting; any positive host request cap still applies. With neither configured nor host cap, the provider chooses its effective default. A positive saved limit is reduced to a smaller host request cap. Actual permitted limits depend on the model. Settings come only from `PLUGINS[id].settings`. The one-time [configuration migration](../../../docs/development/CONFIGURATION_SCHEMA.md) moves/removes old keys. An empty secret field preserves the key; use the separate removal button to delete it.

## Responsibilities

The plugin owns HTTP authorization, model parameters, timeout, transport closure, response interpretation and safe errors. It stores no global session/request state. The host prepares prompt/glossary/context, verifies identifier completeness and manages retry/writes. The same callback serves translator and editor AI.

`PluginError.retryable` distinguishes transient failures from rejection/invalid configuration. Incomplete responses are not accepted as translations. Secrets and raw HTTP error content do not enter plugin messages.

## Data, disabling and tests

The plugin sends the provider the prompt/text supplied by the host, including attached project context. It is trusted Python code with process permissions, without a sandbox. Disabling blocks new calls; existing calls may finish. Removing its directory requires restart. Projects using a disabled/removed provider must select an available one; no silent substitution occurs.

Offline tests: `python tests/test_provider_plugins.py` and `python tests/test_plugins.py`. They use no production keys. Real-API tests require a separate deliberate run and may incur costs.

[Host contract and AI instructions](../../../docs/PLUGINS.md) · [Provider API documentation](https://platform.openai.com/docs/api-reference/responses)

## Translation models

Choose a suggested model in **Global Settings → Translation → AI providers**, or type a model ID available to your account. The list is local. Saving a model does not run a translation. Existing model choices and token limits are preserved.

[Provider catalog](https://developers.openai.com/api/docs/models) checked on 2026-12-18. Suggested IDs include `gpt-6.3-astra`, `gpt-6.2-sol`, `gpt-6.1-terra`, `gpt-6-luna`, `gpt-6.2-astra`, `gpt-6-astra`, `gpt-5.6-sol`, `gpt-5.6-terra`, `gpt-5.6-luna`.
