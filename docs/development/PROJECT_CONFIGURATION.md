# Project configuration and samples

M03d; glossary unified in M04v, 25 September 2026. [OpenAPI](../../schemas/project-configuration.openapi.json), [ADR 0013](../adr/0013-atomic-project-configuration.md), [Glossary](GLOSSARY.md).

K02a: recipe assignments use one `templates` model; list order is parser priority and the form preserves it. The old `template` field is rejected. See [Contract and V21 migration](PROJECT_RECIPE_ASSIGNMENTS.md).

## HTTP and permissions

`GET /api/v1/projects/{project_id}/configuration` returns `id`, `folder`, `templates`, `engine`, `source_locale`, `target_locale`, `prompt_mode`, `prompt`, `glossary`, `glossary_revision`, `characters`, `story_context`, `context_version`, `revision`, and `default_project_prompt`. Projects API supplies project lists/durable IDs. Former `current_templates`/`current_engine` fields are absent. Success is an object without `success`.

`PATCH` on the same resource accepts the loaded form's `revision` and any subset of the nine configuration fields from templates through story_context. It accepts no folder, ID, name, status, or arbitrary metadata. A 200 response matches GET with the current revision.

```js
const url = `/api/v1/projects/${encodeURIComponent(projectId)}/configuration`;
const opened = await scriptNekoApi.request(url);
// Retain opened.revision throughout this form-editing session.
const saved = await scriptNekoApi.request(url, {
    method: 'PATCH',
    json: {revision: opened.revision, prompt_mode: 'custom', prompt: draftPrompt}
});
```

Reads require an active account with project access; administrators see the catalog. Writes require a current administrator role, session, CSRF, and allowed origin. The service rechecks permission inside the unit of work; transport supplies actor identity, not a declared role. Guest editing exposes no administrative configuration form.

Errors: 400 invalid data; 401 no account; 403 permission/CSRF/origin; 404 missing/unavailable project; 409 revision/language conflict; 503 unavailable files/database or unsupported configuration format. Paths/exception text are not disclosed. The host-wide HTTP request limit, 64 MiB, also applies and may return 413 before the service.

Revision is SHA-256 of normalized configuration plus the project's monotonic `context_version`. Changing content and restoring identical content does not recreate an old revision. Global default prompt/membership are excluded; changes to other project metadata advance its clock. Revision includes `glossary_revision`, the full glossary hash including IDs/notes, although the form shows only term/trans. That field is read-only. Note-only edits also prevent a stale form from deleting the term. Revision checking/writing share one SQLite transaction. Stale writes that change current content return 409; identical retries whose fields already match return 200. This neither replays a historical response nor replaces an operation journal.

## Validation and languages

- Recipes: a nonempty list of existing unique names. `engine` is an active provider ID, or empty text to clear selection.
- Prompt: text up to 1 000 000 characters; custom mode requires nonempty content. `prompt_mode`: default inherits the global project default; custom uses its own prompt. Technical instructions/host contract are independent.
- Glossary: up to 10 000 objects with exactly `term` and `trans`, unique nonempty terms; the complete aggregate retaining IDs/notes is limited to 4 MiB UTF-8.
- Characters: one canonical `id`, `name`, `gender`, `desc`, `aliases`, `speakers`, `external_refs` model; IDs survive renaming. Gender M/F/N is a grammatical hint. An empty speaker may map the narrator. Limits/mapping: [Project enrichment](PROJECT_ENRICHMENT.md).
- `story_context`: approved story context up to 100 000 characters, separate from the project's display description.
- LanguagePair normalizes languages. Once dialogues are imported, changing the pair is blocked with 409. Before import, changing the pair preserves the previous glossary. Omitting glossary while changing languages loads the destination pair's glossary; explicit glossary writes it for the new pair, including an empty list.

## Data ownership and migration

`ProjectConfiguration` composes rules and one ProjectsUnitOfWork. `ProjectSamples` handles formats. Factory injection supplies dependencies; services import neither Flask nor SQLite.

Since V36, prompt, characters, and approved context use `_configuration` version 3 (`version`, `prompt`, `characters`, `story_context`). Glossaries belong exclusively to `_glossaries` version 2, without a second configuration copy. New projects receive empty aggregates; old ones undergo one-time bootstrap migration. See [Data priority, author archive, and issue report](CONTEXT_MIGRATION.md).

PATCH saves configuration/glossary with provider, recipes, languages, and preset in one transaction; commit failure rolls everything back. Unknown/damaged versions block reads/writes instead of falling back to files. This is not the plugin API; use public contracts.

Old files are neither deleted nor synchronized. ZIP import explicitly accepts context before publication; the panel can import CSV into a form and then save through the API. Later disk changes do not change active context. A new language pair begins with an empty glossary.

The translator loads one consistent SQLite snapshot per provider request, shared by prompt, languages, terminology, and characters. Since M04v, configuration/editor/review/translator-context glossaries have one owner. Adoption merges table/seed data, retains notes, and archives sources; see [Glossary](GLOSSARY.md). The term/trans projection preserves IDs/notes for unchanged terms. Changing a term's spelling in this form means removal/addition; use the glossary editor for identity-preserving renames.

Backups require a consistent database and data directory under OPERATIONS. A project folder alone no longer contains the complete current configuration. Downgrading to code that reads only old files cannot recover new changes; rollback requires a complete compatible code/data backup. Tests neither migrate private installations nor delete their files.

## Browser and sample

The settings panel retains its opening revision. Conflict leaves the form intact and offers explicit loading of newer data. The wizard persists revision with its draft; on conflict it asks before replacing fields with server state. It does not secretly GET a new revision immediately before saving. Lost responses require deliberate retry; writes are not automatically repeated.

`GET /api/v1/projects/{project_id}/sample` returns `id`, `gender`, `text`, `speaker`, `filename`. Optional `id`, 1–512 characters, selects a key in files; without it selection is random with bounded candidate count and preference for files without a done marker. An exact ID searches all candidate files. This reads originals through assigned recipes without model calls/writes. Unknown keys return 404; parser failures return 503 and are no longer silently skipped. Characters, including narrators, come from configuration. Large-document reads have no separate benchmark.

Removed without aliases: `/project/get_data`, `/project/save_data`, `/project/get_sample_line`, and `configure_legacy`. M05a also replaced translation testing with [TranslationPreviews/v1](TRANSLATION_PREVIEWS.md); preview uses this configuration revision and may read a glossary for an unsaved language pair. Queue/remaining-facade migrations completed in M05b/c; see [M06 results](M06_RESULTS.md). The public enrichment SDK is described in [Plugin SDK](PLUGIN_SDK.md).

## Evidence

`test_project_configuration.py` uses actual temporary databases/sessions in local/team: adoption, rollback, conflict/retry, languages, validation, object versions, samples, provider snapshots, ACL/CSRF/origin, and 404s for former routes. `test_project_settings_ui.cjs`, `test_v3_configuration_ui.cjs`, and `test_admin_workflows_ui.cjs` cover real V3 settings/wizard screens, conflicts, drafts, and acknowledgements. Results: [V3 acceptance](../v3/ACCEPTANCE.md); historical [E11 results](E11_RESULTS.md). Physical phones, every format, and paid providers require separate acceptance; tests make no paid calls.

## Keyboard support and V3 screen ownership

`static/project-configuration.js` presents full-page Project settings. Themes include `@host/runtime/project-configuration.html`. Successful saves keep the screen open, acknowledge the correct command, and preserve newer drafts. Escape does not close the page. The new-project wizard remains a separate real dialog with its own creation lifecycle.

Save/Reload may disable their buttons and leave focus on body. The controller restores focus only within the same page generation and to an existing enabled button. Deliberate movement to fields, another tab, or another project is preserved. It never focuses hidden/disabled controls. Read errors permit keyboard Reload retry. Explicit reload replaces drafts only after a successful read; conflict alone changes neither base revision nor resubmits writes.

Neko has named preset/provider selectors and a prompt field. Language/recipe controls retain associated labels. Keyboard tests in test_project_settings_ui.cjs cover entering V3, 390/1280 px, loading the default prompt, default/custom mode changes, Tab order, invalid-language rejection before requests, real 409 conflicts, 503 errors, saving, switching tabs, missing recipes, reload, and late responses. API state/write contents are checked on disposable fixtures. Draft/preset/CSV contracts: [V3 project configuration](../v3/PROJECT_CONFIGURATION.md).

V40 converts project metadata to `prompt_mode` and removes `prompt_preset`. Literal custom prompts remain unchanged. Previously neutral projects preserve neutral content instead of inheriting another game's prompt. Importing `prompt.txt` enables a custom prompt; new empty projects inherit default. Migration changes no historical or waiting provider requests.

## Team and roles in Neko

The team panel has a separate heading, add-account bar, and member cards. Cards separate identity, six project roles, AI-chat access, and actions. Layout follows available width: four areas on wide screens, two on laptops, one column on phones. Initial colors are stable by account ID; long names retain full text in title.

`GET /api/v1/projects/{project_id}/members` returns required `is_active:boolean` from current account state, including retained inactive memberships. It is not online presence. Administrators retain global access and receive no editable project-role controls.

**Save roles** and **Save AI-chat permission** are separate commands. Roles do not enable chat. Grants/shared AI limits retain revisions, intent journals, and identical retry after lost replies. Toggling a switch alone neither saves nor starts paid calls. Limits are initially collapsed; a shared hint panel expands role descriptions.

Design/operation tests: `tests/test_team_roles_design_ui.cjs`, configuration `tests/playwright.team-roles-design.config.cjs`. Matrix: 1920/1440/1280/390 px, PL/EN, both themes. Operations use actual disposable-fixture APIs, all roles, AI grants/limits, no write from toggles alone, and retry of unacknowledged commands. They use neither user data nor AI APIs.
