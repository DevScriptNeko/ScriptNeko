# Appearance themes — API 4

**Global Settings → Appearance** stores the global `UI_TEMPLATE` selection. Neko is the default. Light/dark mode is the independent `gtr_theme` preference. Refresh open pages after switching themes. Revision checks and durable acknowledgements protect the selection; conflicts preserve the draft and a lost response can be retried explicitly. HTTP clients: [appearance settings contract](development/APPEARANCE_SETTINGS.md).

## Responsibilities

- `appearance/<id>/` is a flat package: page/popup/form HTML, one `theme.css`, browser `overlay-editor.css`, images, fonts, `template.json` and `README.md`. Do not add nested `static/templates` trees or copies of shared JavaScript.
- Application `static/` owns controllers, libraries, plugin SDK, localization, settings, mobile behavior and accessibility.
- Application `templates/runtime/` owns shared controllers requiring Jinja data; their scripts render at the include location.
- `templates/plugin_assets.html` and `appearance_assets.html` bootstrap the host.
- Backend, plugins and native-overlay controllers remain outside appearance packages. Native CSS has its own [manifest/contract](NATIVE_OVERLAY_THEMES.md).

Neko includes no copies of host libraries/controllers. Event attributes may call shared functions, whose implementations belong to the host. Plugin styles in Neko define presentation, not behavior.

`index.html` and `translator.html` share `global-settings-workspace.html`; format editing uses `recipe-editor.html`; project creation uses `project-wizard.html`. All partials must appear in `template.json` and satisfy the shared DOM contract.

Wizard `np-source-locale`/`np-target-locale` and project `v3-config-source`/`v3-config-target` remain labeled native `select` elements. The host mounts searchable language pickers through `static/translation-language-picker.js`, loaded once by `appearance_assets.html` before wizard/configuration controllers. The theme styles `.sn-language-*`; catalog and behavior remain host-owned. See [languages](development/LANGUAGES.md).

Settings styles (`sn-settings-*`) belong to `theme.css`; plugin manifests still generate plugin forms. The current DOM contract requires semantic wizard-step buttons and panel sections, not alternate tags from an earlier UI. Format editing has structure, field and preview panes plus a common command footer. Wizard routes depend on work mode and conditional character mapping; the visible step number is not a panel identifier. See [form contracts](v3/FORMAT_EDITOR_AND_PROJECT_WIZARD.md).

## Optional reference proportions

The host loads `appearance-layout.js`. A theme may set positive CSS-pixel attributes on `<html>`: `data-appearance-reference-width`, `data-appearance-reference-height`, `data-appearance-compact-breakpoint`. The host sets `--appearance-scale` to the smaller viewport/reference ratio; at the compact breakpoint it returns 1. Without configuration it changes nothing and adds no observers.

Apply the value to dimensions, for example `--unit: calc(1px * var(--appearance-scale,1))`. Do not scale the DOM using `zoom`/`transform`; popups retain native viewport coordinates. Neko uses 1440×941 with breakpoint 1024 and larger compact touch targets. Editor controllers still own text-size preferences.

## Creating a theme, including with AI

1. Copy `appearance/neko` to `appearance/<id>`. Change manifest `id`/`name`, retaining `api_version:4`. ID starts with a lowercase ASCII letter, then lowercase letters, digits, `_` or `-`, at most 64 characters; it must match the folder.
2. Declare package-relative `templates` and `assets`. Required pages: `index.html`, `translator.html`, `editor.html`, `editor_stats.html`, `editor_access.html`, `login.html`, `my_projects.html`. Declare local partials too. The host checks existence and containment.
3. Change presentation while retaining controller IDs/form contracts, authorization, CAPTCHA fields, plugin SDK and data formats. Shared logic belongs to the host or a plugin.
4. Use `appearance_url('theme.css')` for `/appearance/assets/<id>/theme.css`, optional `v='2'` for versioning, and `url_for('static', filename='script.js')` for `/static/script.js`. Do not append another question mark or a `ui` parameter.
5. Local include: `include 'plugins.html'`. Host include: `include '@host/plugin_assets.html'` or `include '@host/runtime/editor_4.html'`. Preserve Neko's shared-script order and required DOM availability. HTML is not automatically inherited; `include 'neko/editor.html'` is an explicit dependency. In `editor_access.html`, `editor-access.js` must be the first blocking head script before theme/challenge/host assets. It removes the link fragment before other scripts and initializes on DOMContentLoaded. Retain `access-status` with `role=status`.
6. Support `[data-theme="dark"]`, `--surface`/`--text`/`--primary` and mobile. Verify 320/390/1280 px, dialogs, sign-in, guests, saving and integrations.
7. Restart after changing the manifest; select and save the package.

## Loading and security

The package ID participates in the Jinja cache key. One request uses one package; assets include the package ID so an older page retains its own CSS. `/static` always means shared application assets.

Registry, HTML loader and configuration belong to each application instance. Two instances may use different packages with the same ID without sharing contents/Jinja cache. Package selection is fixed only for one request; the next rereads `UI_TEMPLATE`. This changes neither API 4 nor DOM2.

Public `/appearance/assets` serves only declared assets/CSS, not manifests or HTML sources. Escaping paths and resource-directory symlinks are rejected. Unknown selections are rejected on save; invalid active packages fall back to required Neko.

Install trusted themes only: Jinja/HTML/CSS can affect data access and network requests. This is not a sandbox. Preserve licenses and avoid introducing external dependencies. Check current font declarations and provenance when distributing a modified theme; older Neko revisions referenced Google Fonts.

Only web API 4 is supported. API 1/2 manifests receive a migration diagnostic. The host neither moves nor deletes their files. If the configured package is unavailable, it displays Neko while retaining `UI_TEMPLATE`; fixing the package and restarting restores the selection. Settings expose `selected` separately from `configured`.

## Migrating web API 1/2 packages

Work on your own package copy in a test instance:

1. For an API 1 overlay, use complete [Plum](../examples/themes/plum/README.md), declare explicit Neko page includes, keep your palette and declare assets. Changing only the version number is insufficient.
2. For API 2, move presentation files from `templates/` and `static/` into the package root after checking filename collisions. Do not copy shared JavaScript/controllers.
3. Set `api_version:4`; complete `templates`/`assets`; fix includes and relative CSS/font/image references. Use `appearance_url` for presentation and `url_for('static', ...)` for host runtime. `/appearance/assets/<id>/static/` has no compatibility alias.
4. Declare and verify `dom_contract:2`, run the validators below and test actual pages, dialogs, saves and roles at 320/390/1280 px before replacing the package and restarting.

Native CSS API and Format API are independently versioned at 1. Checks: `python tests/test_appearance.py`, `python tests/test_plugin_app.py`, `python tests/mobile_preview.py --validate`.

## One Neko stylesheet

Each full page loads `theme.css` exactly once, before `appearance_assets.html`. Manifest `css` may append other sheets after the base; do not list `theme.css` twice. Neko does not use local CSS imports or view-level `<style>` blocks. Dynamic state/value styles remain in HTML/host code. Font loading follows the actual current package, not historical external-font assumptions.

Document PiP and separate browser windows load the active package's `overlay-editor.css` through `appearance_url`; declare it in `assets`. Scope rules to `html.overlay-editor`, since the separate-window mode coexists with `theme.css`. The overlay controller loads the sheet when opening that surface; the main editor does not preload an unused overlay stylesheet.

The overlay sheet must style `.edit-conflict-dialog`: comparison opens in the document that submitted the save. Do not hide it with `standalone-overlay-mode` rules. PiP has no `theme.css`, so buttons, focus, long-text wrapping and short-window scrolling must work from `overlay-editor.css` alone. Neko uses overlay tokens. `#ov-settings` expands and scrolls; `#ov-gear` exposes `aria-expanded`/`aria-controls`. Escape closes settings and restores focus, unless an active conflict dialog takes precedence.

CSS owns overlay colors/layout. The controller sets only `--ov-text-alpha` (0–1 after window-alpha compensation) and `--ov-font-size` (px). The stylesheet supplies `--ov-*-rgb` text colors and `--ov-bg-*` backgrounds; JavaScript does not overwrite them. Windows Tk/GDI instead uses `native-overlay.json`/`native-overlay.css`, selected in native settings. Browser overlay CSS does not apply there.

Neko's HTML markers are:

- `neko-base`: shared pages except `my_projects`.
- `neko-workspace`: dashboard, translator, editor and statistics.
- `neko-tools`: dashboard, translator and editor with plugin UI.

Per-page rules use `data-neko-page` with the filename minus `.html`. Preserve markers when changing Neko; an independent theme may replace them only together with its CSS.

`:where()` scopes without specificity growth. `neko-*`, `data-neko-page` and `data-theme` belong to `html`; descendant buttons use `:where(.neko-workspace) .btn`, not `:where(.neko-workspace).btn`. Root tokens/dark mode use `:where(.neko-workspace):root` and `:where(.neko-workspace)[data-theme="dark"]`. Reset/scrollbar rules cover both root and descendants, requiring both forms.

Add rules to the stylesheet's documented functional sections rather than accumulating correction layers at its end. Preserve media/supports conditions, order, specificity and page scope while grouping declarations. Dynamic task/statistics/plugin elements may be absent from initial DOM; that does not make their selectors unused. Do not remove `!important` wholesale: some rules override controller state styles. `#tgt-ta` and `#tgt-backdrop` require identical typography, padding and scrollbar width so highlights align with text.

For CSS cleanup compare computed styles and screenshots for the same states: seven pages, 320/390/1280 px, light/dark, dialogs, focus and dynamic panels. Reordering sections requires cascade verification. No bundler/build step is needed: both stylesheets are served directly. API 4 publishes declared CSS/images/fonts; Jinja processes HTML rather than serving it as an asset. Manifest/docs are not assets; controller implementations do not belong in themes.

Since E01, `@host/appearance_assets.html` provides CSRF metadata and the host fetch/form bridge. Keep it before controllers, including sign-in and guest pages. Custom transports and programmatic `form.submit()` must pass the token themselves; never bypass backend protection.

## DOM contract 2 and author example

The editor uses theme API 4/DOM2, `@host/runtime/editor_4.html` and actions such as `ScriptNekoEditor.actions.nextDialogue()`. The frozen `editor_actions` list is in [DOM schema](../schemas/theme-dom-v2.json); argument signatures are in `docs/editor-theme-api.d.ts`. `openFile(fileKey)` selects a catalog file; `navigateToEntry(fileKey, entryId)` uses canonical entry identity and retains an active queue containing it. `openTask(taskId)` opens a task. Refresh actions reread through existing owners. Suspended/disposed pages do no work. Selection/store instances are private. Runtime loads `editor-mobile.js` once and owns its lifecycle. Old globals/private editor state are not public contracts; presentation may remain unchanged.

Attempt history and installation diagnostics have separate log tabs. Retain `logs-modal`, `modal-filename`, `translation-logs`, `error-logs`, `openLogsModal`, `closeLogsModal`, `switchLogsTab`. History is `translation`; diagnostics is `errors`; optional `data-log-tab` permits reordering. Remove custom buttons calling old `clearAllLogs`: the host creates scoped confirmed/retryable clearing inside `error-logs`. Do not copy old request/response formatters. History uses semantic `details/summary` and retains `.log-item.open`.

Enable independently versioned DOM2 with `"dom_contract":2` in `template.json`. The schema defines identifiers/control types per page/partial, field names/types, aria-controls, shared-script/include order and stable slots. This is controller compatibility, not access to private state. Plugins use the public SDK.

`data-ui-slot` supports `projects`, `global-settings`, `theme-settings`, `project-tools`, `file-tree`, `dialogue-navigation`, `translation-input`, `tasks`, `project-settings`. Required control IDs remain mandatory. Do not replace textareas with ordinary divs or drop aria-controls when restyling.

### Editor files and filters

Retain `select#editor-file-status` with `all`, `untranslated`, `translated`, `edited`, `approved`; `span#editor-file-total`; and `button#editor-file-filter-toggle` controlling `adv-filter-panel`. The files controller owns change handling, counts and translated labels; do not add a second handler. Public action: `ScriptNekoEditor.actions.setFileStatusFilter(status)`. The previous pills/`setPillFilter` are removed.

Each `.file-item` retains its ID, `data-file-key`, full-key `aria-label` and host selection/operations. `.fl-file-label` is a single ellipsized line, `.fl-entry-count` is the dialogue count; progress lives in `title`/`aria-description`. Assignment, presence and attachments share the row. Mobile touch targets remain at least 44 px. Desktop density is fixed/compact; `changeFileListSize` and `editor_file_size` are removed.

`adv-filter-panel` uses native checkboxes styled as switches: `editor-file-mine`, `af-unapproved`, `af-comments`, `af-charlimit`, `af-attachments`, `af-being-edited`; select `af-editedby-user`; buttons `af-apply`/`af-reset`. Controls are drafts until `applyAdvFilters`. Save/event refreshes use applied snapshots rather than current form drafts. Applied state survives closing/navigation/suspend/resume. Supporting counts use bounded `limit=1` reads and `total`, not full result downloads or polling.

The host creates `.fl-menu-btn` as a button with file name and `aria-expanded`. Availability must not depend on hover. Keep visible focus and mobile touch size. The host generates trigger IDs for focus restoration; they need no template declaration. Retain `#assign-dropdown` as the mount point.

### Notes

Notes remain plain text in `textarea#sticky-ta`. The panel contains `.sticky-editor`, with no separate header or persistent saved-message. Keep its label, `sticky-text-hint`, character count `sticky-count` and toolbar order: Clear, `sticky-maximize-btn`, `sticky-close`. The footer contains Done and `sticky-ft`, hidden after healthy saves but visible for pending/error/conflict/recovery. `sticky-notes-panel` has a translated aria-label.

`button#sticky-clear` confirms and uses the existing notes store; `button#sticky-done` saves/closes through its owner. The normal view sits on the right and expanded view is centered; the background stays sharp. Account/project separation, local persistence, cross-tab conflicts and `#key` references remain functional requirements.

### Recipe editing and workspace panels

Optional `#template-editor-alert` may sit outside step sections with `role=status`, `aria-live=polite`. Neko supplies it on index/translator. Messages are text; `.alert-info`/`.alert-error` use theme colors; empty regions occupy no space. Older themes without this optional region use browser alerts.

DOM2 requires `div#recipe-tabular-settings` inside `#recipe-source-pane`, before `#file-structure-tree`, on both home and translator. The host mounts CSV delimiter (`recipe-delimiter-preset`, `recipe-delimiter`), header (`recipe-has_header`) and encoding (`recipe-csv-encoding`) settings there. XLSX/XLS/ODS instead mount sheet/header/data-start settings. Do not duplicate dynamic controls in theme HTML or `#template-recipe-form`: the right pane maps columns, source options stay beside raw data. Other formats hide this container.

The host creates `#recipe-source-grid`, source pagination and `[data-recipe-sheet]` from actual samples. Provide independent table scrolling, readable headers and 44 px touch controls. At 1280×720/1366×768, four primary mappings and five preview rows should fit with the command footer. Raw-row scrolling must not move that footer. Mobile retains source/mapping switching and the entire table in its own scrolling area.

Provide light/dark palette tokens `--primary`, `--primary-soft`, `--primary-line`, `--surface`, `--bg`, `--bg-soft`, `--text`, `--text-soft`, `--muted`, `--border`, `--border-str`, `--ring`. `data-theme` belongs to HTML. The validator does not compute cascade or contrast.

V3 has one project configuration screen under editor Settings. `@host/runtime/project-configuration.html` hosts it; `static/project-configuration.js` owns lifecycle/drafts. Dashboard links capture project ID rather than duplicating its form. Glossary has a separate tab/API. New-project forms share parser selection and canonical configuration reads. Do not add another project controller or restore removed `project-glossary.js`.

`data-v3-panel` elements are workspace pages controlled by navigation, not modal dialogs: do not apply aria-modal, body-scroll locks or focus traps. Actual dialogs retain `.modal-overlay > .modal-box`, visibility and host-owned focus/Escape/Tab handling. Preserve `#tgt-ta`/`#tgt-backdrop` text geometry. Data, roles, authorization, dynamic state classes and events remain functional contracts described in FRONTEND; visual classes/layout may change. Static validation cannot catch every JS class dependency; actual UI verification is required.

Linked tasks use `details#entry-tasks` with summary, `span#entry-tasks-count`, `div#entry-tasks-panel`, `div#entry-tasks-status`, `div#entry-tasks-list`, `nav#entry-tasks-pages`. The host reads the real count and bounded page via `/tasks?entry_id=…&limit=5`; clicking opens the task. Do not substitute a global list or theme-owned state. `TasksController.selectEntry(context)` receives current context and clears it before file changes.

The host renders attachment thumbnails as `.attach-thumb-open` buttons with images, accessible names and attachment-ID-based identity. Match button/thumbnail size and keep visible focus. `#entry-attach-thumb` remains an img; the host gives it button role, Tab and Enter/Space support. Do not substitute a wrapper with its ID. Gallery count announces position; previous/next have translated names. Required DOM IDs remain unchanged.

```text
python tools/check_themes.py --require-contract
python tools/check_themes.py --root examples/themes --require-contract
python tools/check_native_overlay_themes.py --root examples/themes
```

Invalid packages declaring a contract are skipped with diagnostics; an invalid active package falls back to Neko. API 4 without `dom_contract` works without static DOM checks; `--require-contract` requires the declaration for every web package. Declaring it means preserving behavior for all roles, empty/error data and narrow screens, not merely satisfying a validator.

[Plum](../examples/themes/plum/README.md) is a complete small web/native example. Explicit `include 'neko/editor.html'` and base CSS import inherit presentation without duplicating host libraries, creating a declared Neko dependency. Standalone HTML is possible. Dynamic include names cannot be resolved by static contract checking. Native inheritance covers its parser tokens, not HTML/web CSS.

Author acceptance covers full pages/errors; 320/390/1280 px light/dark; Tab/Shift+Tab/Escape/focus restoration; modal resizing; long text/zoom; target/backdrop; save/conflict/drafts; settings/tasks and affected dialogs. Do not hide content/actions with `overflow-x:hidden`. Check contrast/screen-reader behavior. Automated tests are neither accessibility certification nor physical phone/on-screen-keyboard acceptance.

### Optional review discussion

Neko index/translator include `review-modal.html`, which includes `review-discussion.html`; both are manifest-declared. Inheriting pages receive them through Neko. Standalone themes may include `{% include 'neko/review-discussion.html' %}` or provide: `#review-comment-form` (form), `#review-comment-input` (textarea), `#review-comment-submit` (submit), `#review-comment-status` (role=status), `#review-comments`, `#review-history`, `#review-extras-context`, `#review-discussion-refresh` (button). If the form exists, all panel controls are required. The panel as a whole is optional and absence is handled.

The theme owns styles; existing `static/script.js` owns behavior; shared script order is unchanged. Neko uses details/history and light/dark tokens. Desktop gives table and discussion separate scroll areas. At width≤640 px or height≤500 px the dialog has one main scroll and sticky header.

Retain `review-modal`, `review-filename`, `btn-save-review`, `review-content-body` and public handlers. The filename is limited to two visible lines with keyboard-accessible scrolling while its full text stays in DOM. Narrow layouts place Save in its own row and stack entry cells. Host-generated `review-entry-row`, cell `data-label` and key-containing textarea names preserve context. Keep table/rowgroup/row/cell semantics when using CSS grid; column headers remain accessible. Independent themes may retain the old table structure without copying host scripts.

### Removed handlers and current ownership

Current packages use API 4/DOM2. Translator still loads `@host/runtime/translator_3.html`; do not copy `translator-view.js` or override `renderProjects`/`filterProjectFiles`; the host chooses the adapter.

V3 shares `workspace-sidebar.html` and `workspace-account.html`, both manifest-declared. Put `@host/appearance_assets.html` in head so sidebar state restores before body paint and the presenter loads before settings composition. Collapsed state sets `html.v3-sidebar-collapsed`; CSS uses this ancestor instead of late initial collapse. Home `project-search` is type=search. Home has no bottom queue/active-jobs panel. Translator retains its visible `ts-*` summary without hidden `overall-pct`, `total-files`, `active-tasks-container`. Both pages load `workspace-i18n.js` after `i18n.js`. Task detail title is `h2#tasks-detail-title`. Follow the actual schema; do not restore dead controls to satisfy an obsolete layout.

Project modules use manifest-declared `translation-workspace.html`, `glossary-workspace.html`, `tasks-workspace.html`. Host controllers own tables, saves and filters; `gls-notes` remains a multiline textarea. Toolbar/pagination anchors are current DOM2, not hidden compatibility widgets. [UI acceptance](v3/UI_REFINEMENT_ACCEPTANCE.md).

Removed unused handlers: `toggleAiBox`, `toggleSection`, `switchReviewExtrasTab`, `addGlossaryTerm`, `openTemplateEditorFromWizard`, `importWizardGlossary`, `_procWizGlos`. Use `switchV2Tab('ai')`, `openTemplateEditor`/`openTemplateEditorWithServerFiles` and current glossary forms. Project CSV import uses `importGlossaryCsv`. Wizard manual glossary/character import remains. Do not restore obsolete review-extras tabs; current discussion uses `review-discussion.html`. Local expandable elements may use local DOM events. Optional `loadGlossary`/`deleteGlossaryTerm` remain. Plugin SDK does not depend on removed names.

`.file-menu-item`, `.btn-gear`, `.active-task-card` are buttons retaining their classes. Select by class rather than div. Menus expose aria-controls/expanded and Escape. Container overflow/z-index must not clip menu items; Neko relaxes overflow only while a menu is open. File keys live in dataset/callbacks rather than onclick. Card IDs use collision-free encoding; never derive them from a transformed display name. Removed internal `generateMenuHtml` is not an API. Obsolete `.review-extras-panel/tabs/tab/pane` and `.ai-box*` styles were removed; shared inline-glossary/tree-chevron styles remain.

Removed unused helpers also include `api`, `api_admin`, `taskContextChipHtml`. Project callers use `projectApi` with bootstrap ID; plugins use SDK. Host listeners bind task cards, pagination, categories, statuses and references without inline code. Keep their classes/elements and `data-task-category`; do not copy dynamic controls into themes. Existing static actions such as `openTasks`/`submitNewTask` remain. Host `script.js` owns shared `escapeHtml`. Historical M06 notes mentioned API 3; the current package requirement is API 4/DOM2.

## Optional account button

The host loads `static/self-account.js` through `@host/appearance_assets.html`. Authenticated views may include `<button type="button" data-account-open data-i18n="account.title">Change password</button>`. In the editor guard it with Jinja `is_logged_in`; it does not change a project's guest password. Backend still requires a full account session.

Optional `data-account-return-focus` supplies a CSS selector if the invoking menu button disappears. Neko supplies mobile/desktop Menu targets. The controller creates `dialog#self-account-dialog.self-account-dialog`, `#self-account-form`, labeled fields, fieldset/header/footer and aria-live status. Style the dialog/backdrop, fields, buttons and link; do not duplicate its form/controller. Preserve `[hidden]`, short-screen scrolling, visible focus and disabled states. This optional extension does not raise the API/DOM requirement. See [Self account](development/SELF_ACCOUNT.md).

## Project glossary

Glossary has its own tab/model/revision. The host includes its client and `glossary-csv.js` through `@host/appearance_assets.html`; `static/editor-glossary.js` owns the view. Retain contract slots/controls/status. Host-generated rows, pagination and forms render literal content. Themes style their classes without duplicating a model/controller. Preserve multiline edit fields. A DOM page is not the complete glossary.

Resource tab `#v2-tab-glossary` follows Attachments and remains available when empty. `#v2-pane-glossary` contains search `#inline-glossary-search`, list `#inline-glossary-list`, details `#inline-glossary-detail`, pagination `#inline-glossary-pagination`. Host search covers term/translation/notes with at most 50 entries per page. Retain loading/retry/hidden states and independent list/details scrolling. The view shares the main glossary snapshot. Matching a term or changing dialogue must not switch tabs. Focus mode preserves the resource bar/current pane.

Neko's compact mini-glossary places search/count in `.igls-toolbar`, list~30% and details~70%. An inactive term shows name/translation on one line; selection retains two lines. Details identify the term, with horizontal Translation/Notes and no repeated Term field. Mobile stacks details below list, notes below translation and keeps 44 px buttons. Resource height is 240–260 px desktop/380–400 px mobile; long content scrolls inside details.

The existing preference owner manages collapse. `#editor-files-collapse` controls `#editor-files-content`; `#editor-resources-collapse` controls `#editor-resources-content`. Buttons retain type=button, aria-controls, dynamic aria-expanded, labels/titles. Always retain a visible expansion action and `[hidden]` content, not DOM removal. `sn-files-collapsed`/`sn-resources-collapsed` belong to `#v3-editor-panel`. Mobile files use a drawer and ignore desktop collapse preference; resources collapse in both layouts.

CSV/JSON use current glossary API. Import replaces or appends; export covers the full collection; conflicts preserve save intent. Project configuration save must not overwrite glossary drafts. See [Glossary](development/GLOSSARY.md).

Link-only access may permit only editor and read-only glossary. Jinja `guest_link_only` and bootstrap `guestLinkOnly` describe that scope while retaining actual `is_logged_in`/`isLoggedIn` and account identity. Do not enforce permissions by changing user identity. Read-only rows have `data-read-only`; account for missing checkboxes/actions at all widths. Hide required controls appropriately rather than removing them. See [Guest links](development/GUEST_LINKS.md).

Global settings provide a personal `spellcheck` section to every authenticated
user, including project members. Keep the normal desktop tab/mobile selector and
the IDs `settings-spellcheck`, `spelling-form`, `spelling-enabled`,
`spelling-language`, `spelling-refresh`, `spelling-download`, `spelling-reload`,
`spelling-save`, `spelling-status`, `spelling-native-state`, and
`spelling-dictionaries`. The host's shared spelling controller owns behavior;
the theme owns layout and uses existing settings tokens for light/dark rendering.
Dictionary actions remain disabled when the current connection cannot operate on
the local Windows installation. Browser/editor controls use the same account
policy; themes must not create a separate spelling preference.
[Proofreading design and scope](development/PROOFREADING.md).

### Task details and conversation

The task list uses `tasks-summary` (`section`) inside
`tasks-summary-disclosure` (`details`) for global project metrics and keeps its
filters above that summary. The native disclosure preserves its collapsed state
per account/project through the host preference port; refreshes do not expand it.
Neko renders six data columns (title,
status, category, assignee, due date and progress); priority and labels belong
under the title. Selection and row actions occupy separate narrow columns.
At narrow widths the same records become cards with touch controls. List rows
own their group semantics and keyboard navigation; the generic mobile enhancer
must not replace those roles or bind a second Enter/Space handler.

The host owns inline status/category commands, visible-page selection, batch
read-state updates and the 10/20/50 page-size choice. Row actions use a native
nonmodal popover, themed with standard tokens and dismissed on navigation,
scroll and suspension. The theme must preserve hidden summary/selection
containers and must not turn missing or failed counts into fake zero metrics.
The list layout is independent of the open task and its discussion.

The host binds reply pagination to `tasks-comments-pagination` (`nav`), not to a
Neko CSS class. Place this control next to the discussion heading or elsewhere
in the task view. Keep `tasks-activity-date-panel` (`div`) inside
`tasks-activity-dates`, with the existing date fields and actions inside that
panel. Both IDs are checked by DOM 2 validation.

Reaction pickers, reactor nicknames, saved history changes and date filters use native nonmodal
popovers. Style their light/dark colors with the normal theme tokens; keep their
fixed positioning and let the host constrain them to the visible viewport.
These controls must remain usable when a theme scrolls panel contents. Reply
composition and task commands stay in the shared runtime. Neko uses one vertical
page scroll for the task, with natural-height posts, comments and sidebar cards.
Do not introduce fixed viewport heights or nested vertical scroll areas for the
conversation. Bounded API pages still limit the number of rendered replies.

Posts show one compact reaction control, using the current account's reaction,
the most popular reaction, or an outline thumbs-up when nobody has reacted.
The outline becomes a colored emoji after a reaction has been saved.
Hover or Arrow Down opens the picker; touch opens it on tap. The adjacent total
opens reactor names grouped by reaction, including bounded pagination. Apply
the picker's grid/flex display only to `:popover-open`, so the browser can keep
it hidden while closed. Both panels live in the top layer and the host owns
their keyboard, focus and dismissal behavior.

The shared post composer provides smile, attachment, GIF and mention controls.
Neko renders them as small unframed icons, retaining larger touch targets on
mobile. The mention control opens a native nonmodal popover with a searchable
list of project members. It inserts the canonical mention syntax at the caret;
the server resolves recipients and records notifications with the post command.
Keep its fixed positioning and `:popover-open` display, as for reaction pickers.
Reply navigation is hidden when the thread fits on one page; it has no range
counter or manual refresh control. Failed reads expose a textual retry action.

Task resources use `tasks-detail-tabs` (`div`, role `tablist`) and four
`tasks-detail-tab-{discussion,attachments,history,links}` buttons, each controlling
its matching `tasks-detail-panel-{name}` section. The host owns `hidden`,
`aria-selected`, roving tab stops and Arrow/Home/End navigation. Discussion opens
for a new task; refreshes of the same task preserve the chosen tab and reply draft.
History is loaded only when selected. Keep its filters, rows and pagination inside
`tasks-activity-content` (`div`) in the history panel. There is no second history
panel or collapse button. Leaving history dismisses its popovers and invalidates
pending reads.

Neko places the original post and the tabbed conversation in `v3-task-primary`.
The sidebar contains separate cards for task details (assignee, due date and
manual progress), checklist and technical metadata. Related dialogue uses
`tasks-detail-context-section` and `tasks-detail-context` in the post heading,
next to its title; narrow layouts wrap this link below the title. The host binds
these fields by ID, independently of their placement. The reply composer is
above the thread. Checklist completion is calculated separately from manual
task progress. Root files use `tasks-root-attachments` below the original post.
`tasks-root-attachments-heading` shows their count and
`tasks-root-attachments-download` (`a`) downloads these files as one ZIP; hide
the strip when the post has no attachments. Neko uses compact image/document
tiles with a filename, formatted size and an accessible download control. Its
preview buttons load image derivatives; GIF playback requires an explicit action.
The attachments panel uses `tasks-reply-attachments` for all grouped post files,
including a root-post group. The attachment count
comes from the bounded all-task attachment read, independently of comment paging.
Links expose real dialogue references.
The edit form uses `tasks-edit-media` (`div`) for the same file/GIF/emoji composer
as new tasks and replies. Metadata and new files are saved by one task command.

### Compact chat and image previews

`chat-widget` contains contacts and group forms; `chat-dock` (`div`) is the
required host container for independent conversation windows. Keep these
containers outside workspace tab panels. The host creates per-conversation
markup and owns messages, drafts, commands and read markers. Theme CSS supplies
the bottom dock, bounded windows, minimized switcher and mobile layout. These
surfaces are nonmodal and must not add a backdrop, blur or editor scroll lock.
Group management is placed in the relevant conversation header.

Both dialogue attachment galleries and task attachment previews share
`static/image-viewport.js`. Place the image inside `.sn-image-viewport` with an
adjacent `.sn-image-controls` container. The shared controller owns zoom, pan,
pinch, fit, keyboard controls and observer/listener cleanup; do not bind a second
gesture controller in a theme. Task previews use a native centered dialog;
Neko styles the same controls with its light/dark tokens and 44 px mobile targets.

### Global palette and decoration controls

The Appearance settings form also edits two independent color palettes and
public decorative raster slots. The host loads `appearance-customization.js`
once per page through `@host/appearance_assets.html`; a package must retain
that host include. The controller only overrides the allowlisted `--primary`,
`--bg`, `--surface`, `--sidebar`, `--text`, `--text-soft` and `--border` tokens,
plus their derived shared tokens. An empty palette restores package defaults.
Use these shared variables rather than hardcoded colors to support the GUI.

Neko uses `--sn-sidebar-image` on `.v3-landscape`, and `--sn-topbar-image` on
`.v3-topbar` when the root has `data-appearance-topbar="true"`. Other packages
may use these hooks in their own layouts. Uploaded images are resized,
metadata-free JPEGs for opaque pictures or RGBA PNGs when alpha is non-opaque,
in the installation data directory; they never overwrite
source files in `appearance/<id>`. Only cosmetic images enter this public
namespace. User colors cannot inject CSS, and image settings accept local IDs
rather than arbitrary URLs. The settings command includes palette/image
intent in the same conditional revision and atomic receipt as package choice.
See [the complete settings contract](development/APPEARANCE_SETTINGS.md) and
[public types](appearance-customization.d.ts).

Appearance-data ZIPs preserve the stored image bytes: JPEG-only exports use
version 1; presets containing PNG use version 2. Import accepts both versions
and checks image format, metadata and integrity. Previously flattened uploads
cannot recover transparency automatically: upload the original transparent
PNG/WebP again. White pixels already present in an opaque source are retained.

Package decoration is declared by the optional `default_images` manifest field:

```json
"default_images": {
  "light": { "sidebar": "sidebar.png", "topbar": "topbar.png" },
  "dark": { "sidebar": "sidebar.png", "topbar": "topbar.png" }
}
```

When present, both modes and both slots are required. Values are `null` or
filenames already declared in `assets` (PNG, JPEG or WEBP). Omitting the field
means no default decoration. The host resolves package asset URLs; shared code
does not know individual themes' filenames. Resetting a custom slot to `null`
immediately restores its current package default, including the topbar preview.
The root's `data-appearance-{sidebar,topbar}-source` distinguishes `default`
and `custom` decoration so themes can use different cropping when needed.
Neko aligns uploaded header images and their previews to the top edge while
keeping proportional cover scaling. This keeps hanging artwork visible when
the uploaded PNG has a transparent center; the original alpha is preserved.

Neko supplies `neko-sidebar-sakura.png` and `neko-topbar-sakura.png`, preserving alpha in
both light and dark modes. Their transparency reveals the mode's real surface;
these package assets are never passed through the user upload processor.
The host can serve a smaller lossless WebP representation to browsers that
explicitly accept it. The original PNG files stay in the package. The single
bundled `theme.css` can use gzip. Each representation has its own ETag and
the responses vary by the corresponding request header. The first request
can incur encoding work. Three in-memory cache slots cover these assets, and
unsupported clients continue to receive the original files. Custom packages
and user uploads keep their original delivery paths.

The Sakura topbar raster contains a shallow lower ornament. Neko renders its
two ends in separate pointer-inert pseudo-elements aligned to the header edges,
using uniform scaling rather than stretching the image across the header.
The center remains clear and the header retains its normal height. Desktop and
mobile use different ornament sizes; uploaded custom images keep their own crop.
A collapsed
sidebar retains the original brand link at the bottom of the rail and places
the expand control above navigation; it does not clone the logo or links.
