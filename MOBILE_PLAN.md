# Mobile editor implementation plan

**Historical implementation record, 8 September 2026.** Measurements, removed
controls and production URLs below describe that checkpoint only. Current
contracts are in [Appearance API 4 / DOM2](docs/APPEARANCE.md), the
[frontend guide](docs/development/FRONTEND.md) and the
[current editor handbook](docs/en/features/dialogue-editor.md). File-density
controls and old unversioned endpoints have since been removed. This record
does not authorize restarting a running installation or certify a newer build.

Scope: `/editor/<project>/`, including the linked statistics page. Keep the existing API,
permissions, autosave, desktop workflow and project data intact.

## Inventory and acceptance criteria

- [x] Shell: 320–1024 px, portrait/landscape, safe areas, readable fields, no page-wide horizontal overflow.
- [x] Navigation: project link, files drawer, current file, previous/next, search and result queue.
- [x] Files: all status filters, advanced filters, groups, info, assignments, rescan, density controls.
- [x] Translation: source, speaker, tags, limit/counters, save state, locking, pipeline and advance.
- [x] Six detail modules: glossary, TM, AI, comments, history, attachments; font/tag/focus/task controls.
- [x] Project tools: downloads, glossary CRUD/pagination, tasks list/search/filter/new/detail/comments.
- [x] Settings: access, avatars, groups, bulk replace preview, copy source, project info.
- [x] Collaboration: notifications, account menu, presence menu, chat and group forms.
- [x] Other overlays: sticky notes, lock reason, tag warning, gallery, image annotation and text tool.
- [x] Integration: hook settings and platform-specific overlay controls remain accessible with existing platform limits.
- [x] Statistics: cards, charts, filters, long names and touch targets.
- [x] Interaction: close buttons/backdrop/Escape, focus return and containment, background scroll lock,
  software keyboard viewport, rotation/desktop resize, touch alternatives for hover.

## Sequence

1. Inventory template, shared styles, dynamic markup and interaction handlers.
2. Add an editor-scoped responsive stylesheet and a small progressive-enhancement controller.
3. Connect semantic mobile navigation to existing modules; adapt all popup/form layouts.
4. Check syntax/template rendering; exercise the live UI across representative widths and modules.
5. Record actual verification and remaining platform/environment limits below.

## Verification

The checklist above records implementation coverage. Actual validation performed:

- Real templates and JS served by `tests/mobile_preview.py`, with synthetic in-memory data
  and no connection to the production database or paid/external services.
- Widths 320, 375, 390, 600, 768, 844, 1024 and 1280; landscape 844×390;
  reduced available height 320×320 for chat and notes. No document horizontal overflow.
- Admin and guest templates render with unique IDs and required mobile controls.
  Guest file selection/menu tested; admin settings and assignments remain absent for guests.
- Opened all six detail panes, all five admin settings tabs, task list/new/detail,
  notifications, chat list/new-group/conversation, notes, lock dialog, Hook settings,
  file filters/assignment, gallery and image annotation/text input.
- Search pagination 20 → 40 records, search queue of 45 records, activity pagination
  30 → 60 records; activity closes the project-tools drawer.
- Translation save survives reload, including an immediate reload before the debounce
  timeout. Small save requests use keepalive; duplicate pending flushes are suppressed.
- Gallery navigation 1/2 → 2/2. Focus mode has touch previous/next controls.
- Modal focus return, Escape, background containment and mobile-to-desktop reset tested.
- Light/dark layout inspected. Mobile text minimum 16px, translation/backdrop equal heights.
- `node --check` passes for mobile JS and rendered admin, guest, statistics and live Island
  inline scripts. Final test browser console has no JavaScript errors.

## Live deployment (2026-09-08)

The server was running the workspace's `app.py` and cached the old
template. Restarted through its existing authenticated `/admin/restart` endpoint after
verifying the public tunnel was stopped. After restart:

- `/editor/Island/` returns HTTP 200 with the mobile navigation and lifecycle-save code.
- Both mobile assets return HTTP 200 and exactly match workspace contents.
- `/editor/Island/api/files` succeeds and lists 272 project files.
- `/editor/Island/stats` returns HTTP 200.

## Validation limits

Responsive tests ran in the provided browser, not on physical iOS/Android hardware.
Reduced-height tests do not reproduce every native keyboard/browser behavior. External
AI, real chat messages, production content mutations and Windows/game integrations were
not invoked. Their existing backend handlers and permission checks are preserved;
Windows overlays and launchers still require a compatible desktop environment.

To repeat UI checks, run `python tests/mobile_preview.py` with Jinja2 installed and open
`http://127.0.0.1:20134/editor/MobileTest/` (append `?guest=1` for the guest view).
Use `--validate` for template generation and ID checks without starting the preview server.

## Compact mobile controls follow-up (2026-09-08)

- Expanded Options uses separate aligned rows for search, Hook/overlay, pipeline and navigation.
- Speaker avatar/name and attachment thumbnail move beneath the translation on mobile;
  character limit and count share the compact 32px control row. Long names truncate.
- Project tools use a two-column grid with localized action labels. Presence avatars sit
  in the drawer heading. Original desktop DOM positions return above 1024px.
- Inspected 320px and 390px mobile layouts, Polish Menu with presence at 320px,
  account submenu, tablet columns at 768px and desktop restoration at 1280px.
  No horizontal document overflow or browser JavaScript errors in these checks.
- Mobile JS and rendered admin/guest inline scripts pass `node --check`.
  Production CSS/JS endpoints return HTTP 200 and exactly match local files.
- Preview accepts `?lang=pl` or `?lang=en` and supplies synthetic presence for repeat checks.

## Compact file drawer follow-up (2026-09-08)

- Mobile size/rescan controls share the drawer heading; removed the duplicate Files row.
- All five status choices and advanced-filter toggle fit a single 44px-high row.
  Heading plus status section measure approximately 110px, excluding optional project info.
- Inspected Polish layouts at 375px and 320px, opened advanced filters, changed list size,
  selected an empty status and restored All. No document horizontal overflow or JS errors.
- At 1280px the three action buttons return to the original desktop toolbar.
- `node --check` passes; production mobile CSS/JS return 200 and match workspace files.

## Mobile tasks follow-up (2026-09-08)

- Task list, creation and detail views use the available modal height and a compact header.
- Search/new action share a row; status filters form an aligned grid above the category select.
- Centered compact status/category controls replace stretched pills; metadata wraps and
  category editing remains available. Reply field and Send share a row.
- New-task fields and paired footer actions align; footer remains reachable while scrolling.
- Inspected Polish list/new/detail at 375px and 320px, including expanded category editor.
  At 320x360, reply input/Send and new-task actions remain within the viewport after focus.
  No horizontal overflow or browser JS errors. No tasks or comments were submitted.
- Production CSS returns HTTP 200 and exactly matches the final workspace stylesheet.

## Translation highlight alignment fix (2026-09-08)

- Reproduced mismatched textarea/backdrop widths (319 vs 330px), letter spacing
  (normal vs -0.07px) and tag padding (1px on each side). A repeated tagged sample
  had scroll heights 660 vs 609px, placing the caret on different visual lines.
- Unified text metrics, removed layout padding from translation highlight spans and
  reserved identical scrollbar gutters. Older browsers fall back to scroll gutters.
  Textarea is block-level; both axes of backdrop scrolling synchronize on scroll/resize.
- Verified equal client dimensions, scroll heights and scroll offsets at 375, 320 and
  1280px, with repeated tags, Polish characters, long words and trailing/blank lines.
  Font enlargement to 17px and highlighting disabled also preserve matching metrics.
- Mobile JS passes syntax check; no browser JS errors. Production CSS/JS match local files.
  All typing/save checks used the isolated in-memory fixture, not production translations.
