# TranslationPreviews/v1 — Configuration draft preview

M05a, 29.09.2026. [OpenAPI](../../schemas/translation-previews.openapi.json).
Implementation: `services/translation_previews.py`, HTTP adapter, shared
Provider port and `adapters/translation_provider.py`. Registered by the Runtime
factory; the service imports neither Flask, global manager nor `process_batch`.

## Invocation

An administrator with a current session fetches GET
`/api/v1/projects/{project_id}/configuration`, then sends POST
`/api/v1/projects/{project_id}/translation-previews`. Both
local/team profiles require session and CSRF. No query parameters; JSON up to 4 MiB.

```javascript
const configuration = await api.request(`/api/v1/projects/${projectId}/configuration`);
const translation = await ScriptNekoTranslationPreview.preview(api, projectId, {
    request_id: api.operationId(),
    revision: configuration.revision,
    line: {id: '54.660', text: 'Hot outside', speaker: null, gender: 'N'},
    prompt: '', provider: '', source_locale: 'en', target_locale: 'de',
    prompt_mode: 'default'
});
result.textContent = translation;
```

`api` is a host ScriptNekoApi instance; `projectId` is a stable catalog
ID. An empty provider selects the saved project model, then the default
active provider. Model lists come from plugins. Success contains
`project_id`, `request_id`, `configuration_revision`, `source_id`,
`provider`, normalized locales and `translation`. `Cache-Control: no-store`.
The client matches the response to the submitted command and uses literal DOM.

Exactly the example fields are required, including `speaker` (text or null).
Sample ID: 1–1024 characters; text: 1–10000; speaker: up to 1000; prompt: up to one million;
provider/each locale: up to 128. Gender: M/F/N. Valid Unicode is required;
source, ID and custom prompt cannot be whitespace. Revision: 64
hex characters; request_id: 16–128 ASCII letters, digits, `_` or `-`.

## Context and effects

Prompt, mode and languages come from the form draft. `default` inherits
the default project prompt from global settings; `custom` requires own content.
The global technical instruction and host contract are always added separately.
Glossary for the selected pair and characters come from saved configuration.
Unsaved glossary/character-table edits do not enter preview.
Internal `preview_line` separates a format identifier from the model protocol.
The client maps unknown gender from a parser sample (for example, `unknown`) to N;
the API accepts only canonical M/F/N.

The host uses `build_request`, the shared response parser and
`translation.before`/`translation.after` callbacks, `surface=translator`,
`file_key={folder}/LIVE_TEST`, and the current administrator's `actor_id`.
It stores neither prompt, translation, TM, job nor attempt history. Trusted
plugins may have their own side effects under their contracts.
Global parameters are a snapshot taken when the call starts.

Session/role are rechecked before dispatch and before returning
the result. Saved configuration revision is checked before dispatch
and after the response; the selected language pair's context revision
and provider availability are also checked at the end. No SQLite transaction
is held during model communication. These checks narrow race windows;
they do not lock changes for the entire external call.

400: invalid data/provider; 401/403: session/permissions/CSRF; 404: project;
409: stale context; 413: size; 503: unavailable or unconfirmed
result. Raw provider exceptions do not reach clients. Changes to form,
sample, project or screen reactivation invalidate the previous UI result.

## Cost, retry and timeout

One accepted POST makes at most one provider-port call.
The host does not automatically retry, sets MAX_RETRIES=0 and limits provider timeout
to 120 s. The client waits up to 125 s. A plugin must honor timeout
and the single-call contract; the host cannot interrupt arbitrary trusted-plugin
code halfway through a callback.

**request_id provides correlation, not idempotence.** Repeating the same
POST can call and charge the model again. There is no durable receipt
or post-restart reconciliation. Timeout, lost response, revoked session
or context conflict does not prove absence of a charge. Leaving the view discards
the UI result; it does not cancel an already-started call. Another attempt
requires another user action. Use existing [Jobs](JOBS.md)
for durable file processing, not this preview.

## Migration and tests

`/project/test_translation` was removed without an alias. Use a project ID
in the URL instead of `folder`, and `provider` instead of `engine`; add revision/request_id.
V3 has one preview panel in Project settings, handled by
`static/project-configuration.js`. Dashboard/translator cards lead
to the same workspace. A custom theme includes
`@host/runtime/project-configuration.html`, loads host
`appearance_assets.html` with the preview client, and preserves the current settings
DOM contract and cost disclosure. The provider SDK
version is unchanged; no data migration. M05c audit/removal of superseded host
entry points is complete; current state is described in [M06_RESULTS](M06_RESULTS.md).

Tests: `test_translation_previews.py` (local/team, fake provider,
session/revision boundaries, errors, schema and cost), `test_project_languages.py`
(pair context), `test_translation_preview_client.cjs` (ACK validation),
`test_translation_previews_ui.cjs`, `test_project_settings_ui.cjs` and
`test_v3_configuration_ui.cjs` (project workspace, drafts, late responses,
mobile light/dark). Tests use no
paid APIs. Phone and real-network/provider acceptance remain
separate environmental checks.


## V3 panel keyboard and lifecycle

Project settings is a page opened from a project card or workspace tab.
Escape does not close this page. Sample controls have IDs `v3-preview-key`,
`v3-preview-sample`, `v3-preview-engine` and `v3-preview-translate`.
If an operation disables a focused button and the browser moves focus to body,
the controller restores focus after result/error only in the current page/sample
generation, to an existing enabled button. Deliberately selecting another field, tab
or project prevents an old response from stealing focus. Cost and explicit-retry
rules do not change.

Neko binds source/context to visible labels; provider selector
and optional key have visible translated labels. The result is
in readonly textarea `v3-preview-result`; separate `v3-preview-status` has
role=status and aria-live. A custom theme preserves these associations and the
`v3-config-preview` section.

Keyboard tests in test_translation_previews_ui.cjs cover actual navigation
into real V3 settings, Tab/Shift+Tab/Enter, sample selection,
failure and an explicit new call, result and focus behavior at 390/1280 px. Separate
scenarios hold responses until a field/tab changes. Screen-reader
and system phone-keyboard acceptance remains separate.
