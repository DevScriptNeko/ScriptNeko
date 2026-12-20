# Suggestion for the current dialogue

M04w, 25 September 2026. [OpenAPI](../../schemas/frontend.openapi.json).

## API and authorization

`POST /api/v1/projects/{project_id}/translation-suggestions` accepts:

```json
{"source":"Hello", "speaker":"RIN", "provider":"phrasebook"}
```

`source`: 1–10,000 valid Unicode characters, not whitespace-only. Optional `provider`: up to 128 characters; empty chooses project then global selection. Missing/disabled selection is an error, never silent model fallback. Query, folder, entry ID, operation_id and extra fields are unsupported. Source belongs in body, not URL. This endpoint does not save translations.

Optional `speaker` is the source-file speaker name (up to 1,000 characters). Empty means narrator; omitted means unknown speaker. Editor sends current speaker. Shared resolver adds linked-character and approved plot context, as for file translation.

Adapter derives account ID from session. `DialogueTranslation` requires an active administrator even without HTTP; members/guests cannot initiate this costly request. HTTP requires CSRF/permitted origin. Authorization/project snapshot share one read transaction.

HTTP 200 returns `success: true`, `project_id`, `provider`, `source_locale`, `target_locale`, `configuration_revision`, `request_id`, `translated` (nonempty, at most 100,000 Unicode characters). request_id identifies a new provider attempt and reaches the plugin as batch_id; it is neither a receipt nor request deduplication. HTTP `X-Request-ID` is separate transport correlation.

Errors: 400 invalid payload/unavailable provider selection; 401 no active account; 403 authorization/CSRF/origin; 404 project; 409 configuration changed during call; 503 context/DB/provider failure. Raw plugin exceptions/responses never enter HTTP errors. Responses have `Cache-Control: no-store`. Host body limit remains 64 MiB.

## Flow and module boundaries

1. Service validates input and reads administrator snapshot through `ProjectConfiguration.read(..., admin=True)`.
2. `Provider` selects active plugin from copied installation settings.
3. `domain.translation.build_request` creates public TranslationRequest from prompt/languages/shared glossary/characters. Source is one `editor_line` unit; `id::context::text` protocol remains.
4. `TranslationProvider` uses injected plugin manager, translation.before/after events and shared response parser.
5. After call, service rechecks account/role/project/provider activity/configuration revision. Revocation/project changes block returning output. Global provider settings belong to the attempt snapshot; project revision is not a whole-installation revision.

No SQLite transaction spans external requests. Service imports no Flask/DB/runtime/root translator. Port explicitly exposes settings/choose/check/translate; factory composes production adapter. Plugin SDK remains unchanged: `surface='editor'`, current actor_id, language pair, attempt 0, unique batch_id.

`domain.translation` exclusively owns prompt/context/response rules. Parser rejects missing expected unit, empty result and duplicate expected ID, while still ignoring unrelated lines. Existing translation jobs use the same adapter/parser; no editor-specific second parser exists.

## Retry, cancellation and draft

One command causes at most one host `generate` call. No automatic retry, receipt or queue exists for this interaction. Explicit resubmission is a new potentially billable attempt, even after conflict/lost response. Durable-job retry policy is separate. Plugins can implement their own communication.

Provider receives positive finite configured timeout capped at 120 seconds without rewriting saved settings. Web client also has 120-second timeout/AbortSignal. Browser cancellation prevents applying late output but cannot guarantee stopping plugin/external work or reversing charges. Host does not enforce arbitrary plugin timeouts by killing threads.

`dialogue-suggestions.js` blocks repeated clicks while pending, rejects another dialogue's response and renders textarea values as text. Suggestion does not overwrite draft. Explicit Apply invokes ordinary onTargetInput/autosave/conditional EditService. Readonly still blocks Apply; endpoint writes neither Entry nor TM.

R02/F37.1: generate/waiting labels follow current UI language even after language/dialogue changes during a request. If disabling the active button moved focus to body, completion of the current attempt restores it to the visible button, never steals another field/hidden-tab focus. Applying suggestion focuses translation field for immediate editing.

## Migration and acceptance

Former `/editor/{folder}/api/ai_translate` was removed without alias. Client uses stable project ID; source replaces text. Refresh tabs after host upgrade. Unused root prompt/context helpers were removed; real consumers use domain module.

M05c.1 removed root translation_service/translator, including standalone CSV fallback. Queue/preview/suggestions directly use canonical builder/dispatch. Each instance has its own context/plugin manager; [JOBS](JOBS.md). No DB migration/SDK/DOM change.

`test_dialogue_translation.py` covers actual local/team HTTP/SQLite, permission/context/pair/notes projection, plugin choice/disable, conflict, absence of retry/writes, safe errors, limits/schema. `test_dialogue_translation_ui.cjs` calls offline Phrasebook and covers draft/double submit/lost response/timeout/literal content in mobile/desktop light/dark. R02/F37.1 has five scenarios per Chromium/Firefox/WebKit, including 390/1280 keyboard Enter/Space, focus after success/error/apply, draft preservation, language changes while pending and reset after dialogue change. Late suggestions do not steal translation focus. Desktop engines with mobile viewports are not physical-phone/screen-reader acceptance. `test_frontend_ui` retains late-dialogue-response protection. Tests make no paid calls. [Results](../implementation/PROGRESS.md).
