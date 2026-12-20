# Default plugin models — Acceptance on 04.10.2026

> **Historical checkpoint — reviewed 27 October 2026.** Dates, versions, counts and acceptance results below describe the original recorded scope. They are preserved as history and do not certify the current package, provider availability or every platform. Where an execution date was not recorded, this review date does not supply one. Use current implementation files and release-specific evidence for present behavior.


Review found retired Gemini and DeepSeek default models. The update
covers their plugins, without hardcoding names in the host, switching models
during a request or restoring aliases.

| Plugin | Default model for new configurations | Code version |
|---|---|---|
| Gemini | `gemini-3.8-flash` | 1.1.0 |
| DeepSeek | `deepseek-flash` | 1.1.0 |
| OpenAI | `gpt-5.6-terra`, unchanged | 1.0.0 |

Google shut down the previous `gemini-2.5-pro-preview-06-05` on 02.12.2025.
The new Flash default is a stable model available to new projects;
an administrator can select Pro or another model available to their account.
[Deprecations](https://ai.google.dev/gemini-api/docs/deprecations),
[model catalog](https://ai.google.dev/gemini-api/docs/models).

DeepSeek retired `deepseek-chat` and `deepseek-reasoner` on 24.07.2026.
`deepseek-flash` is the current name; temporary v4 aliases are not used.
[Announcement](https://api-docs.deepseek.com/news/news260424/),
[API updates](https://api-docs.deepseek.com/updates/).

OpenAI confirms `gpt-5.6-terra` as a valid Responses API model.
It was not changed merely because the name was suspected to be invalid.
[Model documentation](https://developers.openai.com/api/docs/models/gpt-5.6-terra).

## Configuration and update

DeepSeek has a `thinking_enabled` boolean, default false, edited through the ordinary
manifest form in Global Settings → Plugins. It always sends
explicit `thinking.type: disabled/enabled`. The provider enables thinking by default,
so omitting the field would change previous chat-translation behavior.
When enabled, unsupported temperature is omitted. Translation comes
from `content`, without appending `reasoning_content` to game text.
[Request contract](https://api-docs.deepseek.com/api/create-chat-completion/),
[thinking mode](https://api-docs.deepseek.com/guides/thinking_mode/).

Updating the manifest does not rewrite an explicitly saved model name.
The administrator selects it in settings before a new translation; an unavailable
model remains a provider error, without hidden changes to cost or
quality. Historical-configuration migration still preserves selected values.
This is not an old-API compatibility layer: the model is user data.

Plugin code requires a server restart. An already-created job's snapshot remains
immutable; a version/implementation change blocks dispatch as
`provider_changed` before networking and edits. We do not silently continue an old job
with new code. Review its state, cancel the previous job and
create a new translation with current settings. Already received results
and terminal history are not deleted.

## Evidence and boundaries

47 distinct scoped Python tests PASS: provider plugins 13 (including
two new scenarios), registry 13, administration 20 and one new jobs case
blocking a plugin upgrade before generate/write. Settings HTTP and permissions
were checked in local/team. All provider calls used stubs;
Gemini uses real google-genai types with a mocked Client.
Checks covered saved-model preservation, both DeepSeek-mode payloads,
rejection of noncanonical booleans before networking and omission of reasoning.

15 distinct UI PASS: 5 cases × Chromium/Firefox/WebKit, 390 px
viewport, new checkbox save/read/reload without overflow, a stale-form
conflict, lost ACK, identical retry and retention of other drafts.
The first version of the new test read a nonexistent `settings` DTO
instead of `values`: 12 existing PASS, 3 test errors. Only
that reference was corrected, then all 3 new cases passed; repeats are not added together.
Node: 3 dependent settings-command cases PASS.
Validator: 7 SDK API 2 plugins, setup/cleanup, zero errors.

Logs: `.artifacts/r02-providers-current.log`, `r02-provider-registry.log`,
`r02-provider-administration.log`, `r02-provider-upgrade.log`,
`r02-provider-client.log`, `r02-provider-ui.log`,
`r02-provider-ui-retry.log` and both corresponding UI JSON reports.
An incorrect unittest invocation using a package name instead of discover is retained in
`r02-provider-dependencies.log`; it was neither a test run nor an application failure.

There were no paid calls, real-account checks, translation-quality
evaluations or model-permission/limit checks for a specific account.
Reviewing documentation is not live-API acceptance. Neither private
configuration nor process 20133 changed. Each provider README describes the current
SDK API 2, configuration and limitations above.
