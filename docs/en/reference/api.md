# API and schema reference

[Manual index](../README.md) · [Architecture](../development/architecture.md)

Use the canonical project, document and entry IDs returned by the host.
Most application routes start with `/api/v1`. Health checks use `/healthz`,
the MCP transport uses `/mcp`, and OAuth has its own discovery and token
routes. Check each operation's method, required credentials and request body.

**Try one edit.** Start with [Moon Archive](../features/import-json.md#create-moon-archive). [Read the IDs and send a change](#edit-one-dialogue), then [verify the saved entry](#verify-the-saved-entry). If the write fails, check [409](#resolve-a-409-conflict) or [423](#handle-a-423-lock) before retrying.

## Find a contract

The links open source downloads in the full manual. The same files live in
`schemas/` in the source checkout. The [browser SDK](../development/browser-sdk.md)
covers the installed JavaScript clients. The [Python SDK](../development/sdk-reference.md)
covers the public extension types. MCP advertises its own tool schemas.

### Setup and server

| Area | Contract |
| --- | --- |
| First installation | [installation-setup-v1.openapi.json](../../../schemas/installation-setup-v1.openapi.json) |
| Dashboard and localization | [dashboard.openapi.json](../../../schemas/dashboard.openapi.json), [localization.openapi.json](../../../schemas/localization.openapi.json) |
| Global settings and spelling | [global-settings.openapi.json](../../../schemas/global-settings.openapi.json), [spelling-settings.openapi.json](../../../schemas/spelling-settings.openapi.json) |
| Appearance import and export | [appearance-transfer.openapi.json](../../../schemas/appearance-transfer.openapi.json) |
| Plugin settings and actions, translation suggestions and AI gender checks | [frontend.openapi.json](../../../schemas/frontend.openapi.json) |
| Health, process control and support | [diagnostics.openapi.json](../../../schemas/diagnostics.openapi.json), [process-operations.openapi.json](../../../schemas/process-operations.openapi.json), [support-diagnostics.openapi.json](../../../schemas/support-diagnostics.openapi.json) |

### Accounts and access

| Area | Contract |
| --- | --- |
| Accounts and sessions | [accounts.openapi.json](../../../schemas/accounts.openapi.json), [sessions.openapi.json](../../../schemas/sessions.openapi.json), [self-account.openapi.json](../../../schemas/self-account.openapi.json) |
| Module ceilings | [module-access.openapi.json](../../../schemas/module-access.openapi.json) |
| Guest permissions, links and entry | [guest-access.openapi.json](../../../schemas/guest-access.openapi.json), [guest-link.openapi.json](../../../schemas/guest-link.openapi.json), [guest-entry.openapi.json](../../../schemas/guest-entry.openapi.json) |
| MCP connections | [mcp-connections.openapi.json](../../../schemas/mcp-connections.openapi.json) |

### Project setup and files

| Area | Contract |
| --- | --- |
| Projects, membership and settings | [projects.openapi.json](../../../schemas/projects.openapi.json), [project-configuration.openapi.json](../../../schemas/project-configuration.openapi.json), [project-features.openapi.json](../../../schemas/project-features.openapi.json) |
| Project details and covers | [project-info.openapi.json](../../../schemas/project-info.openapi.json), [project-covers.openapi.json](../../../schemas/project-covers.openapi.json) |
| Imports, catalog and groups | [document-imports.openapi.json](../../../schemas/document-imports.openapi.json), [file-catalog.openapi.json](../../../schemas/file-catalog.openapi.json), [file-groups.openapi.json](../../../schemas/file-groups.openapi.json) |
| Recipes and previews | [recipes.openapi.json](../../../schemas/recipes.openapi.json), [recipe-sources.openapi.json](../../../schemas/recipe-sources.openapi.json), [recipe-previews.openapi.json](../../../schemas/recipe-previews.openapi.json) |
| Workflow and statistics | [file-workflow.openapi.json](../../../schemas/file-workflow.openapi.json), [statistics.openapi.json](../../../schemas/statistics.openapi.json) |
| Exports and portable packages | [project-exports.openapi.json](../../../schemas/project-exports.openapi.json), [project-packages.openapi.json](../../../schemas/project-packages.openapi.json) |

### Editing and collaboration

| Area | Contract |
| --- | --- |
| Entry and batch edits | [entry-edits.openapi.json](../../../schemas/entry-edits.openapi.json), [batch-edits.openapi.json](../../../schemas/batch-edits.openapi.json) |
| Dialogue lists, tags and comments | [dialogue-queries.openapi.json](../../../schemas/dialogue-queries.openapi.json), [dialogue-tags.openapi.json](../../../schemas/dialogue-tags.openapi.json), [dialogue-discussion.openapi.json](../../../schemas/dialogue-discussion.openapi.json) |
| Review | [review-documents.openapi.json](../../../schemas/review-documents.openapi.json), [review-discussion.openapi.json](../../../schemas/review-discussion.openapi.json), [review-edits.openapi.json](../../../schemas/review-edits.openapi.json) |
| Speakers and character portraits | [speakers.openapi.json](../../../schemas/speakers.openapi.json), [speaker-discovery.openapi.json](../../../schemas/speaker-discovery.openapi.json), [character-portraits.openapi.json](../../../schemas/character-portraits.openapi.json) |
| Glossary and attachments | [glossary.openapi.json](../../../schemas/glossary.openapi.json), [attachments.openapi.json](../../../schemas/attachments.openapi.json) |
| Tasks, chat and notifications | [tasks.openapi.json](../../../schemas/tasks.openapi.json), [chat.openapi.json](../../../schemas/chat.openapi.json), [notifications.openapi.json](../../../schemas/notifications.openapi.json) |

### AI and jobs

| Area | Contract |
| --- | --- |
| Jobs and queue controls | [jobs.openapi.json](../../../schemas/jobs.openapi.json) |
| Translation previews and diagnostics | [translation-previews.openapi.json](../../../schemas/translation-previews.openapi.json), [translation-diagnostics.openapi.json](../../../schemas/translation-diagnostics.openapi.json) |
| Private project assistant and verified navigation | [ai-assistant.openapi.json](../../../schemas/ai-assistant.openapi.json) |
| AI teams | [ai-team.openapi.json](../../../schemas/ai-team.openapi.json) |
| Madman automation | [project-automation.openapi.json](../../../schemas/project-automation.openapi.json) |

### Graphics, video and native tools

| Area | Contract |
| --- | --- |
| Graphics and native previews | [project-graphics.openapi.json](../../../schemas/project-graphics.openapi.json) |
| Local graphics editor and AI edits | [local-graphic-editor.openapi.json](../../../schemas/local-graphic-editor.openapi.json), [graphic-image-edits.openapi.json](../../../schemas/graphic-image-edits.openapi.json) |
| Subtitle tracks and media | [video-subtitles.openapi.json](../../../schemas/video-subtitles.openapi.json) |
| Game discovery, launch and application | [game-library.openapi.json](../../../schemas/game-library.openapi.json), [game-launch.openapi.json](../../../schemas/game-launch.openapi.json) |
| Native assets and patches | [game-assets.openapi.json](../../../schemas/game-assets.openapi.json), [game-patches.openapi.json](../../../schemas/game-patches.openapi.json) |
| Device pairing, launch and overlay windows | [device-connections.openapi.json](../../../schemas/device-connections.openapi.json), [overlay-windows.openapi.json](../../../schemas/overlay-windows.openapi.json) |
| Hook and native device APIs | [hook-lookup.openapi.json](../../../schemas/hook-lookup.openapi.json), [native-reads.openapi.json](../../../schemas/native-reads.openapi.json), [native-edits.openapi.json](../../../schemas/native-edits.openapi.json) |

### Other contracts

| Area | Contract |
| --- | --- |
| Plugin manifest and recipes | [plugin-v2.schema.json](../../../schemas/plugin-v2.schema.json), [format-recipe.schema.json](../../../schemas/format-recipe.schema.json) |
| Native profile, bundle and catalog | [game-profile-v1.schema.json](../../../schemas/game-profile-v1.schema.json), [game-profile-bundle.schema.json](../../../schemas/game-profile-bundle.schema.json), [game-profile-catalog.schema.json](../../../schemas/game-profile-catalog.schema.json) |
| Presence events | [presence.events.schema.json](../../../schemas/presence.events.schema.json) |
| Theme mounts and interface locales | [theme-dom-v2.json](../../../schemas/theme-dom-v2.json), [locale-v1.schema.json](../../../schemas/locale-v1.schema.json) |

## Edit one dialogue

Use an authenticated same-origin browser session with edit access. Send its current CSRF token from the page's `meta[name="csrf-token"]` in the `X-CSRF-Token` header. Keep the cookie and token private. The [session contract](../../../schemas/sessions.openapi.json) describes sign-in and token rotation.

1. Call `GET /api/v1/projects`. Find your project in `items` and copy its `id`.
2. Call `GET /api/v1/projects/{project_id}/files`. Find the file in `files` by `file_key` and copy its `document_id`.
3. Call `GET /api/v1/projects/{project_id}/documents/{document_id}/entries`. Locate the entry in `dialogues` and read its numeric `id`, current `revision` and `is_locked`. Follow pagination if necessary. The source key `01` in the practice file is a `unit_id`, separate from this numeric ID.
4. [Send the change](#send-the-change) using the IDs from the same entry.

### Send the change

Send one [updateEntry](../../../schemas/entry-edits.openapi.json) request. Substitute the three IDs, the actual revision and a fresh operation ID for this edit. The example changes only the translation.

```http
PATCH /api/v1/projects/{project_id}/documents/{document_id}/entries/{entry_id} HTTP/1.1
Content-Type: application/json
X-CSRF-Token: <current token>

{
  "changes": {"target_text": "Did you see that light?"},
  "expected_revision": 1,
  "operation_id": "37d0453e-aad6-4b6a-9c3e-68365019dfd4"
}
```

**200 OK** returns a receipt with `success`, `operation_id` and the saved record in `entries[0]`. Keep its new revision. If the connection drops before you receive the receipt, retry the same request with exactly the same body and operation ID. A replay returns the original receipt. Fetch the entry again if you need its latest state.

### Verify the saved entry

Call `GET /api/v1/projects/{project_id}/documents/{document_id}/entries` again. Find the numeric entry ID from the receipt, following pagination if needed. For the first Moon Archive line, expect `unit_id` `01` and `target_text` `Did you see that light?`. Compare its revision with `entries[0].revision` in the receipt. A newer revision means another edit may already have landed. Review that edit before changing the line again.

### Resolve a 409 conflict

**409 Conflict** can mean that someone saved a newer revision. Keep a copy of your draft. Compare it with `current.target_text`, check `current.revision`, then submit the merged text with that revision and a new operation ID. A reused ID with a different request can also cause a 409. Verify the first request before creating a new edit.

### Handle a 423 lock

**423 Locked** means the entry cannot be edited while locked. Keep the draft, ask an administrator to unlock it, then read the current revision again.

## Recognize a game and start an import

Use the [native asset schema](../../../schemas/game-assets.openapi.json) for files selected by the browser and the [library schema](../../../schemas/game-library.openapi.json) for an installation detected by the local host. Both paths verify source identities before import. Their activation requests take different identifiers.

### Browser-selected folder

1. Read the profile catalog. Request bundled candidates with `POST /api/v1/game-assets/profiles/candidates`, supplying 1–256 unique `profile_ids`. This step returns matching data without activating plugins. Compare relative filenames and SHA-256 values locally.
2. If several confirmed profiles match a folder, use `POST /api/v1/game-assets/profiles/resolve` with `groups` of confirmed IDs, one group per root. Each group has at least two IDs. Keep within 256 groups, 4,096 IDs total and a 1 MiB request body. No game files or local paths belong in this request.
3. For an eligible confirmed bundled edition needing activation, send only `profile_id` and `profile_version` to `POST /api/v1/game-assets/profiles/activate`. An administrator's explicit disable setting prevents this automatic path. Activation and import are separate operations.
4. Start the upload with `POST /api/v1/game-assets/imports` using the schema's manifest. Follow the returned operation ID. Upload the required parts with the documented `PUT` route and submit the seal request when complete. Inspect the operation or subscribe to its events for progress and the final result.

### Host-detected library entry

Use the library capabilities, scan and detection endpoints. For a confirmed selection requiring activation, `POST /api/v1/local-game-library/activate` accepts only `selection_id`, a 32-character lowercase hexadecimal ID. The server verifies ownership and source identities. Use the library import contract for the verified selection. A local path or a list of plugin IDs is invalid here.

### Cancel and reconcile

Send an empty JSON object to the import or project export cancellation route for the original operation. Keep its identity while following status. The `cancelling` state means a worker may still be active. Wait for `cancelled` before assuming work stopped. A late import cancellation can return `409 publication_started`. Inspect the existing operation instead of starting another import. Cancellation preserves existing project drafts.

## Work with native graphics and media

For a supported imported image, start at
`/api/v1/projects/{project_id}/graphics/{graphic_id}/native-preview`.
All five operations require graphics edit access.

1. GET with `?draft={version_id}` returns the frame key and any matching
   pending job. If `job` is null, POST a `drafts` object mapping 1–16
   frame keys to current PNG draft version IDs. Include the current frame.
2. GET `/{job}` relative to that path to read the confirmation digest,
   frame list and any existing result. Compare each `/{job}/{frame}?image=requested`
   with `/{job}/{frame}?image=preview` before accepting.
3. POST `/{job}/accept` with `confirm: true`, the unchanged `confirmation`
   and a stable 32-character `operation_id`. Read `versions` and
   `reused_approvals` from the receipt. New versions still require normal
   review. Pending jobs expire after 24 hours.

For video media, HEAD returns headers and GET supports one byte range.
For a local overlay, POST to the project's `local-devices/native-prepare`
to prepare it hidden and `local-devices/native-launch` to show it. Both
require a direct local browser session and an installed UI `language`.

## Trace a translation run

| Workflow | Start with | Inspect the result |
| --- | --- | --- |
| [File job](../../../schemas/jobs.openapi.json) | Project file status and the job or queue controls | Job, batch and attempt IDs identify the submitted work. A history read makes no model request. |
| [AI team](../../../schemas/ai-team.openapi.json) | Project `ai-team/config` and `ai-team/runs` | Read the run's frozen selection, decisions, attempt summaries and the exact attempt exchange when needed. |
| [Graphics automation](../../../schemas/ai-team.openapi.json) | Project `ai-team/graphics/config` and `ai-team/graphics/runs` | Use the shared run history and the graphic-specific detail for an item. Check for skipped work before assuming publication. |
| [Madman](../../../schemas/project-automation.openapi.json) | Project `automation/config` and `automation/preflight` | Review blockers before authorizing a run. Read steps, reservations, outcomes and remaining limits for the same run. |
| [Project assistant](../../../schemas/ai-assistant.openapi.json) | The signed-in account's assistant configuration and project conversation | A proposed change needs its own user decision. Paid image generation and applying the result have separate approvals. |

A real team run can save accepted decisions automatically. A task linked to a proposal records follow-up work. The [example run preview](../features/ai-teams.md#try-the-preview-without-spending-tokens) reads saved project samples and constructs its example states in the browser. Example run identifiers are never valid targets for paid starts, control requests or task creation.

## Integrate through the actual contract

- Authenticate using the supported session/OAuth/device flow for that channel.
- Browser writes require same-origin/CSRF protection as defined by the host.
- Include the exact expected revision and operation ID when the endpoint
  requires them. Reuse an ID only for the identical command after an uncertain
  acknowledgement.
- Observe pagination, size and scope limits. List responses need not contain
  the full project.
- Handle conflict, revoked access, unavailable and uncertain outcomes explicitly.
  A failed response is not always proof that no commit occurred.
- Use declared current endpoints and service operations; do not write the database directly.

Use `uv run --locked python tools/check_http_surface.py` from a prepared
checkout to compare documented method/path pairs with registered handlers.
The audit creates a disposable installation. Test payloads, permissions and
error handling separately. See the [source map](source-map.md).
