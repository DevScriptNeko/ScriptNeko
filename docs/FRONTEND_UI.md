# Shared interface components

Host controllers own data and operation lifecycles. Themes own HTML, CSS and layout. A theme must declare its HTML partials in `template.json`; `tools/check_themes.py --require-contract` also checks includes, DOM identifiers and host dependencies.

## Confirmations

The common host bootstrap loads `ScriptNekoDialogs`. It does not replace global `window.confirm`. The call returns a promise:

```js
const accepted = await ScriptNekoDialogs.confirm(t('your.actionConfirm'), {
    tone: 'danger',
    title: t('your.actionTitle'),
    confirmLabel: t('your.delete')
});
if (!accepted || !lifetime.current() || snapshot !== currentSnapshot) return;
await executeCapturedCommand();
```

After confirmation, recheck the active scope, form version and command identity. Time spent in the dialog does not authorize a changed operation. Cancel, Escape and leaving the page resolve `confirm` to `false`. Concurrent confirmations are queued; closing restores focus to the invoking button.

`confirmWithOptions(message, {option:{label,help,checked:false}})` collects one explicit additional choice, such as removing project files. It returns `{confirmed,checked}`. Content uses `textContent`, never HTML. API types are in `docs/ui-dialogs.d.ts`.

## Presentation and verification

Neko has one production `theme.css`; separate overlay stylesheets serve the browser document and Windows renderer. `.artifacts/workspace-design-20261007` contains design evidence only. The application loads no styles, data or scripts from that directory.

Use theme tokens, locale catalog strings, semantic buttons and actual `disabled`/`hidden` states. Preserve public theme-contract identifiers. UI tests use `tests/edit_preview.py`, never the user's installation data. Verify changed modules at desktop, 390 px and 320 px in both themes, then check the integrated workspace. Confirmation tests use `tests/confirmation_ui_helpers.cjs` to press actual dialog buttons; they do not replace the production controller.

## Project wizard

The wizard persists named stages rather than positions: `start`, `files`, `formats`, `glossary`, optional `enrichment`, `characters`, `mapping`, `ai`, `prompt`, then `review`. `start` saves the name, language pair and work mode; it requires no files and starts no import. `files` provides the unified file/folder/ZIP/installed-game selector, profile detection, expert mode and import. Graphics-only import skips formats and proceeds to the glossary.

A version 10 draft can remain at `files` before project creation. An older `start` with an accepted import or prepared native source migrates to `files`, preserving immutable IDs and commands. The glossary is available in both modes. Manual character entry, provider configuration and prompts are available in AI mode. Mapping also appears in manual mode if characters were imported, for example from VNDB. Provider configuration and translation instructions have separate views.

Approved imported characters, glossary and story context live in the host controller's explicit `wizardContext`; never reconstruct them from hidden form fields. Character mapping updates the same canonical records. Portrait URLs are presentation only. Extension slots are `wizard.start`, `wizard.context` and `wizard.enrichment`.

VNDB Companion uses `wizard.enrichment`, after the glossary and before characters/mapping. Fetching metadata neither creates a project nor starts AI. Continuing applies selected data to the existing draft while preserving its custom glossary. After import, read data from canonical project configuration and retain its revision for the next save.

An administrator can create a regular account in the access stage. `POST /api/v1/users` creates the account immediately; selected project roles are assigned only on finalization. A confirmed creation permits selecting the new account. An uncertain response requires refreshing the list and explicitly selecting an account: its name is not proof that this form created it. The host does not automatically retry this command. The password exists only temporarily in the form, never in the draft, and is cleared after success, an uncertain response or leaving the step.

“Selected people” opens a nested native dialog with search, roles and account creation. The main form is `inert` and retains its scroll position. Apply, Escape or clicking the backdrop preserves the selection and restores focus.

“People with the link” stores only the access choice, 7/30/90-day expiry and optional startup of enabled Cloudflare Quick Tunnel. Finalization first closes open guest access and previous links while preserving download settings. A new link is created only after the project exists. Its token remains solely in the result dialog's memory and is discarded on close/navigation; never persist it in drafts, storage or logs. A lost acknowledgement requires explicit generation of a new link using the current revision. Tunnel retry retains the link and does not repeat project finalization. Transport must be HTTPS or loopback.

Separate glossary and character views edit `wizardContext` directly, preserving source identities, aliases and existing relationships. Continuing saves changed collections conditionally against their revision. Lists provide search and 20-item pages.

Character import shares `ScriptNekoCharacterCsv.parse`: UTF-8 CSV `name,gender,description`, optional header, `M/F/N` gender, comma or semicolon separator. This is the Characters module's export format. Import assigns new IDs and appends without changing existing characters. Description also includes speaking style.

Glossary import shares `ScriptNekoGlossaryCsv`: UTF-8, two columns without a header (term and translation), comma or semicolon separator, matching glossary exports. A duplicate term rejects the entire import and preserves existing entries. Both imports are atomic, limited to 4 MiB/10,000 entries and bound to the current wizard opening.

## AI translator

The translator workspace has no statistics tiles. Start/pause actions have a stable toolbar position. Logs default to a paginated project-wide feed; optional `file_key` narrows it to one file. Live events invalidate the relevant scope; the controller coalesces signals and reads current data. Periodic reconciliation adapts to connection state and active work. Hidden tabs suspend reads and abort requests; failures use retry backoff. Scope and data fingerprints prevent stale responses or unchanged-list repainting.
