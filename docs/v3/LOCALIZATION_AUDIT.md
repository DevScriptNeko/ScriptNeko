# V3 source localization audit

Reviewed on 2026-10-06. This audit separates application labels from project
content, wire diagnostics and developer messages. It does **not** certify that
every error returned by the API is translated.

This is a dated inventory and remediation record. File lists, source locations,
plugin counts and test totals describe that checkpoint; they are not an
exhaustive inventory of the current tree. Run the commands below into a new
artifact directory to inspect current sources rather than replacing the retained
historical JSON evidence without a separate review.

## Reproduce the inventory

From the V3 repository root, with the development dependencies installed:

```powershell
.venv/Scripts/python.exe tools/i18n_audit.py `
  --output .artifacts/localization-audit/current.json `
  --inventory-output docs/v3/LOCALIZATION_AUDIT_FILES.json `
  --findings-output docs/v3/LOCALIZATION_AUDIT_FINDINGS.json
```

`LOCALIZATION_AUDIT_FILES.json` lists **every non-ignored repository file** with
its byte count, SHA-256, scope, extraction status and per-file classification
counts. Its `counts` contain the exact totals for that source snapshot. The
complete literal corpus is the reproducible local `current.json`; the smaller
`LOCALIZATION_AUDIT_FINDINGS.json` preserves UI/error candidates with source
locations and diagnostic counts for every affected file.

The inventory uses `git ls-files -c -o --exclude-standard`, including new source
files. Ignored installation data, user projects, accounts, secrets, virtual
environments, dependencies and generated screenshots are outside the source
audit. Generated audit JSON outputs are excluded to avoid hashing themselves.
All other source, documentation, test, tooling and asset files remain in the
manifest. A source-manifest allowlist does not limit this scan.

Runtime Python is parsed with `ast`, JavaScript with Acorn, HTML/SVG with a
markup parser, JSON recursively and CSS for `content` literals. Application and
plugin code is never executed. Development-only documentation/tests/tools are
inventoried as such; their fixture prose is not treated as application UI.
Images and binary assets are inventoried, rather than OCR-translated. Parse
errors fail the command and remain visible in the manifest.

## Manual review and completed changes

| Area | Reviewed consumers and resulting behavior |
| --- | --- |
| Host labels | Language data lives in `locales/<language>.json`; host pages, settings, project views, editor controls, import/review dialogs and mobile labels use semantic keys. A partial installed language falls back to English for each missing key. |
| Tasks | Both decorative check icons are removed. The author post shares the reply frame. Explicit sidebar navigation returns to the task list; true detail links and browser Back retain their destination. Local task failures have named keys; transport/API error prose remains a separate category. |
| Editor metadata | Translation/source counters keep current interpolation values in DOM bindings. Language changes update entry metadata and status without replacing the translation draft or its selection. Actual usernames, including a user named `Guest`, stay data. |
| Mobile | The separate hardcoded EN/PL dictionary and independent language-storage lookup are removed. Mobile labels use the same catalog and language-change event as desktop. |
| Memory/AI/comments/activity | Suggestion metadata, own status/error labels, history captions, notifications, presence and anonymous labels use host keys. Source text, translations, user names and posts stay project data. |
| Media/download | Dynamic attachment/avatar controls use safe DOM text and attributes. Relabeling an avatar upload control retains its file input. An in-flight ZIP read restores the current language after settling. |
| Review | Loading/empty/retry/conflict controls use semantic keys. Language changes refresh titles, labels and metadata without rebuilding textareas, dropping edits or repeating reads. |
| Bundled plugins | Seven manifests keep English metadata as source fallback. Their `locales/en.json` and `pl.json` provide namespaced metadata/settings/actions. Browser panels use `host.t()` and update their labels without losing panel state. Example Workbench uses the same contract. |
| Native overlay | Widget labels, settings, status, conflict choices and local visible transport-failure states use `Localizations.text()`. Browser/native launch passes a required installed `language` through the canonical device API. Native window identity, theme IDs, geometry and save identities stay technical values. |
| CSS/markup | Literal captions in CSS and conditional template text were reviewed alongside ordinary attributes. A template binding, proper product name, numeric separator or decorative glyph is not an untranslated action label. |

All bundled plugin metadata can be localized even while the plugin is disabled.
PluginError diagnostic prose that was Polish is now English; this is diagnostic
normalization, **not** a translated plugin error protocol. Theme names, provider
names and recipe names are authored/proper names. The example Phrasebook's
Polish translations are its actual output data.

Translations enter the DOM through `textContent`/`setAttribute`, or an escaped
template position. Existing emphasis-only bindings follow the host's limited
markup contract. A translated string is never used as an identity, command
choice, URL or authorization rule.

## Remaining localization boundary

The committed findings JSON intentionally keeps constructor/error literals
visible. It is a candidate inventory, not a list of equally severe defects:
missing-DOM-control exceptions, invalid programmer arguments and SDK lifecycle
guards normally reach developer diagnostics. Request failures and command
outcomes can reach UI consumers and need a structured localization contract.

The following browser files still contain English transport/command diagnostic
prose that can be presented by their consumers. Their exact literals and line
numbers are in `LOCALIZATION_AUDIT_FINDINGS.json`:

| Boundary | Files |
| --- | --- |
| HTTP/network/result validation | `static/api-client.js`, `static/dialogue-query-client.js`, `static/translation-preview-client.js` |
| Editing and durable acknowledgement | `static/entry-edit-client.js`, `static/edit-receipts.js`, `static/edit-drafts.js`, `static/batch-edit-client.js` |
| Draft storage/recovery | `static/scoped-draft-store.js`, `static/comment-read-store.js` |
| Collaboration/window sessions | `static/chat-command-client.js`, `static/presence-client.js`, `static/overlay-window-client.js` |
| Glossary configuration | `static/glossary-client.js` |
| Project configuration and CSV validation | `static/project-configuration.js`; diagnostic English is separate from the already localized configuration panel |
| Restart/process confirmation | `static/process-client.js` |

Backend/SDK/plugin exception prose is inventoried as `api_diagnostic`.
`diagnostic_files` supplies the full per-file index; the full literal report
supplies each source location and message. This includes authorization,
validation, imports, durable writes, provider/network failures and native
transport validation. Raw server error details are not automatically translated
by matching their English sentence. Native CLI usage/recovery text and server
launcher help remain operator English (`cli_help`/`cli_diagnostic`). Technical
native validation exceptions remain separate from localized widget labels.

The next coherent change is an explicit error-message contract: keep machine
`code`, acknowledgement/uncertainty state and diagnostic detail stable, add a
semantic `message_key` and typed `values`, and resolve presentation through the
host catalogs. Pure browser command clients need the same distinction. Define
and test the schema and consumers together, including unknown keys, missing
translations, safely displayed values and exact retries. Do not introduce
sentence matching, generated hash keys, duplicate per-module language maps or
language-dependent command identities. This audit does not silently change
these wire boundaries.

Project prompts, sources/targets, import content, recipe descriptions, user
posts, SQL/schema identifiers, paths, colors, keyboard tokens, window titles,
font families, logs and third-party vendor constants are deliberate separate
categories. The raw `review` bucket includes such context-sensitive constants;
manual review traced its frontend candidates to these consumers and found no
additional unlabeled widget copy beyond the fixes above.

## Focused validation

- Three audit tests verify a complete Git inventory, ignored-secret/generated
  output boundaries, AST extraction without execution, and the distinction
  between localized bindings, prose, protocol comparisons and icons.
- Native/device/preferences/commands: 34 focused Python tests pass, including
  required launch language validation and canonical identity/receipt behavior.
- Plugin SDK/settings and Hook lifecycle: 19 focused Node tests pass.
- Configuration command ownership and CSV parsing: 22 focused Node tests pass.
- Tasks: six Chromium cases pass for menu-to-list, deep links, Back/refresh,
  late detail reads, retained form intent and mismatched acknowledgement retry.
- `test_localization_modules_ui.cjs`: three Chromium cases pass with a partial
  community catalog, literal malicious-looking label text, English fallback,
  draft/caret preservation, current-language ZIP completion and review labels.
- Strict frontend type checking passes after the module/port changes.

The UI checks use a fresh isolated fixture server and local mocked catalogs;
they do not mutate the user's projects or invoke paid translation providers.
Broader release acceptance remains the enclosing V3 stage's responsibility.

See [LOCALIZATION.md](LOCALIZATION.md) for community language packs,
[PLUGIN_LOCALIZATION.md](../development/PLUGIN_LOCALIZATION.md) for plugin
catalogs and [NATIVE_CLIENT.md](../development/NATIVE_CLIENT.md) for the launch
contract. The native window adopts a selected UI language on launch; reopening
after changing the browser language intentionally starts the new projection.
